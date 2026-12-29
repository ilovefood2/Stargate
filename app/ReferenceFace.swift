// Single-photo preprocessing. Upright pixels, no biometric identifiers or files on disk.
import Accelerate
import CoreImage
import CoreML
import Foundation
import ImageIO
import UniformTypeIdentifiers
import Vision

enum FaceError: Error { case input, output, crop }

func upright(_ path: String) throws -> CGImage {
    let url = URL(fileURLWithPath: path) as CFURL
    guard let src = CGImageSourceCreateWithURL(url, nil),
          let props = CGImageSourceCopyPropertiesAtIndex(src, 0, nil) as? [CFString: Any],
          let w = props[kCGImagePropertyPixelWidth] as? Int, let h = props[kCGImagePropertyPixelHeight] as? Int,
          w > 0, h > 0, w <= 100_000_000 / h else { throw FaceError.input }
    let options: [CFString: Any] = [kCGImageSourceCreateThumbnailFromImageAlways:true,
        kCGImageSourceCreateThumbnailWithTransform:true, kCGImageSourceThumbnailMaxPixelSize:min(4096,max(w,h))]
    guard let result = CGImageSourceCreateThumbnailAtIndex(src, 0, options as CFDictionary),
          min(result.width,result.height) >= 32 else { throw FaceError.input }
    return result
}

func detect(_ image: CGImage) -> [[String:Int]] {
    let request = VNDetectFaceRectanglesRequest()
    for device in MLComputeDevice.allComputeDevices {
        if case .cpu = device { request.setComputeDevice(device, for: .main) }
    }
    var boxes: [CGRect] = []
    if (try? VNImageRequestHandler(cgImage:image, options:[:]).perform([request])) != nil {
        boxes = (request.results ?? []).map(\.boundingBox)
    }
    if boxes.isEmpty, let fallback = CIDetector(ofType:CIDetectorTypeFace,
        context:CIContext(options:[.useSoftwareRenderer:true]),options:[CIDetectorAccuracy:CIDetectorAccuracyHigh]) {
        let norm = CGAffineTransform(scaleX:1/CGFloat(image.width),y:1/CGFloat(image.height))
        boxes = fallback.features(in:CIImage(cgImage:image)).map { $0.bounds.applying(norm) }
    }
    let w = CGFloat(image.width), h = CGFloat(image.height)
    return boxes.sorted { $0.width*$0.height > $1.width*$1.height }.prefix(12).map { box in
        // Vision's unit rect has its origin at bottom left. Leave room above the eyes for hair.
        let size = max(box.width*w,box.height*h)
        return ["x":Int((box.midX*w).rounded()),"y":Int(((1-box.midY)*h-size*0.12).rounded()),
                "side":Int((size*2.05).rounded()),"pixels":Int((box.width*w).rounded())]
    }
}

let space = CGColorSpace(name:CGColorSpace.sRGB)!
let format = CGBitmapInfo.byteOrder32Big.rawValue | CGImageAlphaInfo.noneSkipLast.rawValue
func raster(_ image: CGImage, _ w: Int, _ h: Int) throws -> CGContext {
    guard let ctx = CGContext(data:nil,width:w,height:h,bitsPerComponent:8,bytesPerRow:w*4,
                              space:space,bitmapInfo:format) else { throw FaceError.output }
    ctx.interpolationQuality = .high
    ctx.draw(image,in:CGRect(x:0,y:0,width:w,height:h))
    return ctx
}

func encoded(_ image: CGImage, png: Bool) throws -> String {
    let bytes = NSMutableData()
    let type: UTType = png ? .png : .jpeg
    guard let dest = CGImageDestinationCreateWithData(bytes,type.identifier as CFString,1,nil) else { throw FaceError.output }
    let props: [CFString:Any] = png ? [:] : [kCGImageDestinationLossyCompressionQuality:0.94]
    CGImageDestinationAddImage(dest,image,props as CFDictionary)
    guard CGImageDestinationFinalize(dest) else { throw FaceError.output }
    return (png ? "data:image/png;base64," : "data:image/jpeg;base64,")+bytes.base64EncodedString()
}

// Separable 5-tap approximation to a one-pixel Gaussian with replicated edges.
func blur(_ f: [Float], _ side: Int) -> [Float] {
    var out = f, row = f
    for y in 0..<side {
        let lo = y*side, hi = lo+side-1
        for i in lo...hi {
            let a = f[max(lo,i-2)] + f[min(hi,i+2)]
            let b = f[max(lo,i-1)] + f[min(hi,i+1)]
            row[i] = (a + 4*b + 6*f[i]) / 16
        }
    }
    for y in 0..<side {
        let lo = y*side, hi = lo+side-1
        let u = min(1,y)*side, v = min(1,side-1-y)*side
        let top = min(2,y)*side, bottom = min(2,side-1-y)*side
        for i in lo...hi {
            let a = row[i-top] + row[i+bottom]
            let b = row[i-u] + row[i+v]
            out[i] = (a + 4*b + 6*row[i]) / 16
        }
    }
    return out
}

// Damped Richardson-Lucy on luminance only. Limit ringing and noise amplification,
// especially on very small compressed references. No generative replacement.
func deblur(_ ctx: CGContext, level: Int) {
    guard level > 0, let memory = ctx.data else { return }
    let n = ctx.width, count = n*n
    let p = memory.assumingMemoryBound(to:UInt8.self)
    var observed = [Float](repeating:0,count:count)
    for i in 0..<count {
        let k = 4*i
        observed[i] = 4 + 0.2126*Float(p[k]) + 0.7152*Float(p[k+1]) + 0.0722*Float(p[k+2])
    }
    let cap = Float([0,12,22,32][level])
    func convolve(_ values: [Float]) -> [Float] {
        let base = blur(values,n)
        return level == 3 ? blur(base,n) : base
    }
    var estimate = observed
    for _ in 0..<[0,2,5,8][level] {
        var ratio = convolve(estimate)
        for i in 0..<count {
            let residual = observed[i]-ratio[i]
            let damping = abs(residual)/(abs(residual)+1.8)
            ratio[i] = 1+damping*residual/max(4,ratio[i])
        }
        let correction = convolve(ratio)
        for i in 0..<count {
            let y = estimate[i]*correction[i]
            estimate[i] = max(4,min(observed[i]+cap,max(observed[i]-cap,y)))
        }
    }
    for i in 0..<count {
        let change = Int((estimate[i]-observed[i]).rounded())
        for j in 4*i...4*i+2 { p[j] = UInt8(clamping:Int(p[j])+change) }
    }
}

func enlarged(_ ctx: CGContext) throws -> CGImage {
    let n = 768
    guard let out = CGContext(data:nil,width:n,height:n,bitsPerComponent:8,bytesPerRow:n*4,
                              space:space,bitmapInfo:format) else { throw FaceError.output }
    var src = vImage_Buffer(data:ctx.data,height:UInt(ctx.height),width:UInt(ctx.width),rowBytes:ctx.bytesPerRow)
    var dst = vImage_Buffer(data:out.data,height:UInt(n),width:UInt(n),rowBytes:out.bytesPerRow)
    guard vImageScale_ARGB8888(&src,&dst,nil,vImage_Flags(kvImageHighQualityResampling)) == kvImageNoError,
          let image = out.makeImage() else { throw FaceError.output }
    return image
}

func run() throws -> [String:Any] {
    let args = CommandLine.arguments
    guard args.count==2 || args.count==6 else { throw FaceError.input }
    let img = try upright(args[1])
    if args.count==2 {
        let scale = min(1.0,960.0/Double(max(img.width,img.height)))
        guard let small = try raster(img,max(1,Int(Double(img.width)*scale)),max(1,Int(Double(img.height)*scale))).makeImage()
        else { throw FaceError.output }
        return ["width":img.width,"height":img.height,"faces":detect(img),"source":try encoded(small,png:false)]
    }
    guard let x=Int(args[2]),let y=Int(args[3]),let side=Int(args[4]),let level=Int(args[5]),
          (0...3).contains(level),side>=32,side<=min(img.width,img.height),
          (0...img.width-side).contains(x),(0...img.height-side).contains(y),
          let region=img.cropping(to:CGRect(x:x,y:y,width:side,height:side)) else { throw FaceError.crop }
    let n=min(768,side)
    let ctx=try raster(region,n,n)
    let before=try encoded(enlarged(ctx),png:true)
    deblur(ctx,level:level)
    return ["before":before,"after":try encoded(enlarged(ctx),png:true)]
}

do {
    let data=try JSONSerialization.data(withJSONObject:run(),options:[.withoutEscapingSlashes])
    FileHandle.standardOutput.write(data)
} catch { exit(1) }

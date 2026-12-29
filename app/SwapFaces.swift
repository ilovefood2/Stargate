// Generate a feathered, grayscale mask on the normalized 24 fps guide.
// Does not identify faces or retain detections outside the job scratch folder.
import CoreML
import CoreImage
import CoreVideo
import Foundation
import Vision

enum Problem: Error { case arguments, read, create, noFaces }

func run() throws {
    let args = CommandLine.arguments
    guard args.count == 8, let width = Int(args[6]), let height = Int(args[7]),
          (128...2048).contains(width), (128...2048).contains(height), let scale = Double(args[3]), let rise = Double(args[4]),
          (1...2.5).contains(scale), (-0.2...0.2).contains(rise) else { throw Problem.arguments }
    let decoder = Process()
    decoder.executableURL = URL(fileURLWithPath:"/usr/bin/env")
    decoder.arguments = ["ffmpeg","-v","error","-nostdin","-i",args[1],"-an","-pix_fmt","bgra","-f","rawvideo","-"]
    let pipe = Pipe()
    decoder.standardOutput = pipe
    try decoder.run()
    defer {
        pipe.fileHandleForReading.closeFile()
        if decoder.isRunning { decoder.terminate() }
    }
    guard !FileManager.default.fileExists(atPath: args[2]),
          FileManager.default.createFile(atPath: args[2], contents: nil),
          let file = FileHandle(forWritingAtPath: args[2]) else { throw Problem.create }
    defer { try? file.close() }
    let req = VNDetectFaceRectanglesRequest()
    for device in MLComputeDevice.allComputeDevices {
        if case .cpu = device { req.setComputeDevice(device, for: .main) }
    }
    var fallback: CIDetector?
    var useLegacy = false
    var previous: [CGRect] = []
    var count = 0, matched = 0, gap = 0
    func reportGap() {
        if gap > 0 {
            print(String(format:"STAGE Vision · 未检出人脸 %.2f–%.2f s",Double(count-gap)/24,Double(count)/24))
        }
    }
    let frameBytes = width * height * 4
    while true {
        var bytes = pipe.fileHandleForReading.readData(ofLength: frameBytes)
        if bytes.isEmpty { break }
        guard bytes.count == frameBytes else { throw Problem.read }
        try autoreleasepool {
            let w = width / 4, h = height / 4
            var faces: [CGRect] = []
            if !useLegacy {
                do {
                    try bytes.withUnsafeMutableBytes { raw in
                        var frame: CVPixelBuffer?
                        let result = CVPixelBufferCreateWithBytes(nil, width, height, kCVPixelFormatType_32BGRA,
                            raw.baseAddress!, width * 4, nil, nil, nil, &frame)
                        guard result == kCVReturnSuccess, let frame else { throw Problem.read }
                        try VNImageRequestHandler(cvPixelBuffer: frame, options: [:]).perform([req])
                    }
                    faces = (req.results ?? []).map(\.boundingBox)
                } catch {
                    print("STAGE Vision 不可用，切换到 Core Image")
                    useLegacy = true
                    fallback = CIDetector(ofType: CIDetectorTypeFace,
                        context: CIContext(options: [.useSoftwareRenderer:true]),
                        options: [CIDetectorAccuracy: CIDetectorAccuracyLow])
                    if fallback == nil { throw error }
                }
            }
            if let fallback {
                let frame = CIImage(bitmapData: bytes, bytesPerRow: width * 4,
                        size: CGSize(width: width, height: height), format: .BGRA8,
                        colorSpace: CGColorSpaceCreateDeviceRGB())
                let norm = CGAffineTransform(scaleX: 1 / Double(width),y: 1 / Double(height))
                faces = fallback.features(in: frame).map { $0.bounds.applying(norm) }
            }
            faces.sort { $0.midX < $1.midX }
            if args[5] == "largest" { faces = Array(faces.sorted { $0.width > $1.width }.prefix(1)) }
            if args[5] == "left" { faces = Array(faces.prefix(1)) }
            if args[5] == "right" { faces = Array(faces.suffix(1)) }
            if faces.isEmpty {
                gap += 1
                if gap <= 2 { faces = previous }
            } else {
                reportGap()
                matched += 1
                gap = 0
                if faces.count == previous.count {
                    for i in faces.indices where faces[i].intersects(previous[i]) {
                        let a = faces[i], b = previous[i]
                        faces[i] = CGRect(x: a.minX * 0.75 + b.minX * 0.25, y: a.minY * 0.75 + b.minY * 0.25,
                                          width: a.width * 0.75 + b.width * 0.25, height: a.height * 0.75 + b.height * 0.25)
                    }
                }
            }
            var mask = [UInt8](repeating: 0, count: w * h)
            for f in faces {
                let x = f.midX * Double(w)
                let y = (1 - f.midY - rise * f.height) * Double(h)
                let rx = max(1, f.width * scale * Double(w) / 2)
                let ry = max(1, f.height * scale * Double(h) / 2)
                let y0 = max(0, Int(y - ry)), y1 = min(h, Int(ceil(y + ry)))
                let x0 = max(0, Int(x - rx)), x1 = min(w, Int(ceil(x + rx)))
                guard x1 > x0 && y1 > y0 else { continue }
                for row in y0..<y1 {
                    let dy = (Double(row) - y) / ry
                    for col in x0..<x1 {
                        let dx = (Double(col) - x) / rx
                        let weight = max(0, min(1, (1 - dx * dx - dy * dy) * 2.4))
                        let off = row * w + col
                        mask[off] = max(mask[off], UInt8(255 * weight * weight * (3 - 2 * weight)))
                    }
                }
            }
            try file.write(contentsOf: Data(mask))
            previous = faces
            count += 1
            if count % 24 == 0 { print("STAGE Vision · \(count) 帧 · 检出 \(matched) 帧"); fflush(stdout) }
        }
    }
    reportGap()
    decoder.waitUntilExit()
    guard decoder.terminationStatus == 0 else { throw Problem.read }
    print("STAGE Vision · 共 \(count) 帧 · 未检出 \(count - matched) 帧")
    guard matched > 0 else { throw Problem.noFaces }
}

do { try run() } catch Problem.noFaces {
    fputs("未识别到人脸，请换用自定蒙版或关闭人脸处理。\n", stderr)
    exit(1)
} catch {
    fputs("Apple Vision 面部检测失败 · \(error)\n", stderr)
    exit(1)
}

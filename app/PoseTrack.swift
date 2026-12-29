// Read reduced RGB frame pairs. Only anonymous joint coordinates go to the
// local aligner. Ambiguous people and unreliable observations become gaps.
import Foundation
import Vision
import CoreGraphics

private enum PoseError: Error { case arguments, frame, vision }
private let joints: [VNHumanBodyPoseObservation.JointName] = [
    .leftShoulder,.rightShoulder,.leftElbow,.rightElbow,.leftWrist,.rightWrist,
    .leftHip,.rightHip,.leftKnee,.rightKnee,.leftAnkle,.rightAnkle,.neck,.root,.nose
]

private func track(_ image: CGImage) throws -> [Int] {
    let request = VNDetectHumanBodyPoseRequest()
    try VNImageRequestHandler(cgImage: image).perform([request])
    var candidates: [(Double,[Int])] = []
    for body in request.results ?? [] {
        let points = try body.recognizedPoints(.all)
        var values: [Int] = []
        var weight = 0.0
        for key in joints {
            guard let point = points[key], point.confidence >= 0.16 else {
                values += [0,0,0]
                continue
            }
            // Use image height as the unit on both axes.
            let x = point.location.x * CGFloat(image.width) / CGFloat(image.height)
            values += [Int((x*10000).rounded()),Int(((1-point.location.y)*10000).rounded()),
                       Int((point.confidence*1000).rounded())]
            weight += Double(point.confidence)
        }
        guard let neck=points[.neck], let root=points[.root],
              neck.confidence >= 0.16, root.confidence >= 0.16 else {continue}
        let size = hypot(Double(values[36]-values[39]),Double(values[37]-values[40]))
        if size > 300 { candidates.append((weight*size,values)) }
    }
    candidates.sort {$0.0 > $1.0}
    guard let best=candidates.first,
          candidates.count==1 || candidates[1].0 < 0.65*best.0 else {return []}
    return best.1
}

private func run() throws {
    let args = CommandLine.arguments
    guard args.count==3,let w=Int(args[1]),let h=Int(args[2]),
          (32...640).contains(w),(32...640).contains(h) else {throw PoseError.arguments}
    let stride=2*w*3, size=stride*h
    let stream=FileHandle.standardInput
    let output=FileHandle.standardOutput
    let color=CGColorSpaceCreateDeviceRGB()
    var previous:[UInt8]=[]
    while true {
        var data=Data()
        while data.count < size {
            guard let block=try stream.read(upToCount:size-data.count), !block.isEmpty else {break}
            data.append(block)
        }
        if data.isEmpty {break}
        guard data.count==size else {throw PoseError.frame}
        try autoreleasepool {
            guard let provider=CGDataProvider(data:data as CFData),
                  let pair=CGImage(width:w*2,height:h,bitsPerComponent:8,bitsPerPixel:24,
                                   bytesPerRow:stride,space:color,bitmapInfo:CGBitmapInfo(rawValue:0),
                                   provider:provider,decode:nil,shouldInterpolate:false,intent:.defaultIntent)
            else {throw PoseError.frame}
            var poses=[[Int]]()
            var pixels=[UInt8]()
            for half in 0...1 {
                guard let image=pair.cropping(to:CGRect(x:w*half,y:0,width:w,height:h))
                else {throw PoseError.frame}
                poses.append(try track(image))
                // Hard cuts in either movie must not pull poses across scenes.
                for y in 0..<16 {
                    for x in 0..<16 {
                        pixels.append(data[((2*y+1)*h/32)*stride+(half*w+(2*x+1)*w/32)*3+1])
                    }
                }
            }
            let cut = previous.count == pixels.count && (0...1).contains { half in
                var delta=0
                for i in (half*256)..<((half+1)*256) {delta += abs(Int(previous[i])-Int(pixels[i]))}
                return delta > 256*54
            }
            previous=pixels
            let line=([cut ? "1":"0"]+poses.map{$0.map(String.init).joined(separator:",")}).joined(separator:"|")+"\n"
            try output.write(contentsOf:Data(line.utf8))
        }
    }
}

do {try run()}
catch {
    FileHandle.standardError.write(Data("Unable to analyze body motion with Vision\n".utf8))
    exit(1)
}

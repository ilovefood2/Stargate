// Geometry only. Vision reports joint locations, a face box and a person mask.
// Return normalized top-left coordinates, never face embeddings or image pixels.
import Foundation
import ImageIO
import Vision
import CoreVideo

enum CheckError: Error { case input, mask }

func silhouette(_ mask: CVPixelBuffer) throws -> [String: Any] {
    guard CVPixelBufferGetPixelFormatType(mask) == kCVPixelFormatType_OneComponent8,
          CVPixelBufferLockBaseAddress(mask, .readOnly) == kCVReturnSuccess else { throw CheckError.mask }
    defer { CVPixelBufferUnlockBaseAddress(mask, .readOnly) }
    guard let base = CVPixelBufferGetBaseAddress(mask) else { throw CheckError.mask }
    let w = CVPixelBufferGetWidth(mask), h = CVPixelBufferGetHeight(mask)
    let stride = CVPixelBufferGetBytesPerRow(mask)
    var top = h, bottom = -1, footLeft = w, footRight = -1
    // All foreground pixels, including small extremities ignored by the
    // row-density test. A crop must never conceal an original edge contact.
    var bodyLeft = w, bodyRight = -1, bodyTop = h, bodyBottom = -1
    var soles = [Double](repeating:0, count:32)
    for y in 0..<h {
        let bytes = base.advanced(by:y*stride).assumingMemoryBound(to:UInt8.self)
        var left = w, right = -1, count = 0
        for x in 0..<w where bytes[x] >= 128 {
            left = min(left,x)
            right = x
            count += 1
        }
        if count > 0 {
            bodyLeft = min(bodyLeft,left); bodyRight = max(bodyRight,right)
            bodyTop = min(bodyTop,y); bodyBottom = y
        }
        guard count >= max(2,w/80) else { continue }
        top = min(top,y)
        bottom = y
        if y > h*4/5 {
            footLeft = min(footLeft,left)
            footRight = max(footRight,right)
            for x in left...right where bytes[x] >= 128 {
                soles[x*soles.count/w] = Double(y+1)/Double(h)
            }
        }
    }
    return ["top": Double(top)/Double(h), "bottom": Double(bottom+1)/Double(h),
            "footLeft": Double(footLeft)/Double(w), "footRight": Double(footRight+1)/Double(w),
            "bodyLeft": Double(bodyLeft)/Double(w), "bodyRight": Double(bodyRight+1)/Double(w),
            "bodyTop": Double(bodyTop)/Double(h), "bodyBottom": Double(bodyBottom+1)/Double(h),
            "soles": soles]
}

// A large face alone can also be the top half of a two-picture collage.
func horizontalSplit(_ image: CGImage) throws -> Bool {
    let w = 128, h = image.height
    guard let context = CGContext(data:nil,width:w,height:h,bitsPerComponent:8,bytesPerRow:w,
        space:CGColorSpaceCreateDeviceGray(),bitmapInfo:CGImageAlphaInfo.none.rawValue),
        let raw = context.data else {throw CheckError.input}
    context.interpolationQuality = .high
    context.draw(image,in:CGRect(x:0,y:0,width:w,height:h))
    let p = raw.assumingMemoryBound(to:UInt8.self)
    for y in (h/5)..<(h*9/10) {
        var delta = 0, left = 0, right = 0
        for x in 0..<w {
            let i = y*w+x, value = abs(Int(p[i])-Int(p[i-w]))
            delta += value
            if x < w/6 {left += value}
            if x >= w-w/6 {right += value}
        }
        if delta > w*16 && min(left,right) > (w/6)*7 {return true}
    }
    return false
}

let jointKeys: [(String,VNHumanBodyPoseObservation.JointName)] = [
    ("ls",.leftShoulder),("rs",.rightShoulder),("lh",.leftHip),("rh",.rightHip),
    ("lk",.leftKnee),("rk",.rightKnee),("la",.leftAnkle),("ra",.rightAnkle),
    ("nose",.nose),("le",.leftEar),("re",.rightEar),("eyeL",.leftEye),("eyeR",.rightEye)]

func poseJoints(_ observations: [VNHumanBodyPoseObservation], x: Double = 0,
                width: Double = 1) throws -> [[String:[Double]]] {
    return try observations.map { body in
        let points = try body.recognizedPoints(.all)
        var joints: [String:[Double]] = [:]
        for (name,key) in jointKeys {
            guard let p = points[key], p.confidence > 0 else {continue}
            joints[name] = [x + Double(p.location.x)*width, Double(1-p.location.y), Double(p.confidence)].map {
                ($0*1000).rounded()/1000
            }
        }
        return joints
    }
}

// A full-height central inspection crop can reveal body landmarks when wide
// wings or a costume dominate Vision's input. This never changes the output
// pixels. Keep original face/segmentation evidence, require a separate person
// count, and return mapped observations for independent agreement in Python.
func backEvidence(_ image: CGImage, mask: [String:Any]) -> [String:Any] {
    let instances = VNGeneratePersonInstanceMaskRequest()
    do {
        try VNImageRequestHandler(cgImage:image).perform([instances])
        guard let obs = instances.results?.first else { return [:] }
        let count = obs.allInstances.count
        if count != 1 { return ["instances":count] }
        let w = image.width, h = image.height
        let left = mask["bodyLeft"] as? Double ?? 0, right = mask["bodyRight"] as? Double ?? 1
        let center = max(0.25,min(0.75,(left+right)/2))
        var alternatives: [[[String:[Double]]]] = []
        for fraction in [0.78,0.58] {
            let cw = max(64,Int(Double(w)*fraction))
            guard cw < w else {continue}
            let x = max(0,min(w-cw,Int((center*Double(w)-Double(cw)/2).rounded())))
            guard let cropped = image.cropping(to:CGRect(x:x,y:0,width:cw,height:h)) else { continue }
            let request = VNDetectHumanBodyPoseRequest()
            try VNImageRequestHandler(cgImage:cropped).perform([request])
            alternatives.append(try poseJoints(request.results ?? [],x:Double(x)/Double(w),width:Double(cw)/Double(w)))
        }
        return ["instances":count,"poseAlternates":alternatives]
    } catch { return [:] }
}

func check(_ path: String) throws -> [String:Any] {
    let url = URL(fileURLWithPath:path) as CFURL
    guard let src = CGImageSourceCreateWithURL(url,nil),
          let image = CGImageSourceCreateImageAtIndex(src,0,nil) else { throw CheckError.input }
    let face = VNDetectFaceRectanglesRequest()
    let pose = VNDetectHumanBodyPoseRequest()
    let segment = VNGeneratePersonSegmentationRequest()
    segment.qualityLevel = .accurate
    segment.outputPixelFormat = kCVPixelFormatType_OneComponent8
    try VNImageRequestHandler(cgImage:image).perform([face,pose,segment])
    guard let mask = segment.results?.first?.pixelBuffer else { throw CheckError.mask }
    let geometry = try silhouette(mask)
    var output: [String:Any] = ["mask":geometry,"split":try horizontalSplit(image)]
    let faces = (face.results ?? []).map { obs -> [String:Double] in
        let box = obs.boundingBox
        var data = ["width": Double(box.width), "height": Double(box.height),
                    "x": Double(box.midX), "y": Double(1-box.midY)]
        if let yaw = obs.yaw {data["yaw"] = yaw.doubleValue}
        return data
    }
    let poses = try poseJoints(pose.results ?? [])
    output["faces"] = faces
    output["poses"] = poses
    // A back view has no visible face. Only use alternate crops when the
    // original pose lacks reliable required joints, never to erase a
    // detectable additional person or an already reliable original pose.
    let required = ["ls","rs","lh","rh","la","ra"]
    if faces.isEmpty && poses.count <= 1 &&
        (poses.isEmpty || required.contains(where:{ (poses.first?[$0]?[2] ?? 0) < 0.16 })) {
        output.merge(backEvidence(image,mask:geometry)){ current,_ in current }
    }
    // A profile with an obscured ankle may be reviewed, never auto-accepted.
    if faces.count == 1, (faces[0]["yaw"] ?? 0) <= -0.95, poses.count <= 1 {
        let people = VNGeneratePersonInstanceMaskRequest()
        if (try? VNImageRequestHandler(cgImage:image).perform([people])) != nil,
           let count=people.results?.first?.allInstances.count {output["instances"]=count}
    }
    return output
}

do {
    guard CommandLine.arguments.count == 2 else { throw CheckError.input }
    let result = try check(CommandLine.arguments[1])
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:result))
} catch {
    FileHandle.standardError.write(Data("Unable to inspect character sheet view\n".utf8))
    exit(1)
}

// Observe motion only. Never identify people or assign emotional truth from a face.
import Foundation
import AVFoundation
import Vision

struct ActingSample {
    var yaw: Double?
    var lips: Double?
    var eyes: Double?
    var pose: [Double] = []
}

func opening(_ region: VNFaceLandmarkRegion2D?) -> Double? {
    guard let pts=region?.normalizedPoints,pts.count>=4 else {return nil}
    let x=pts.map(\.x),y=pts.map(\.y)
    let width=x.max()! - x.min()!
    guard width>0.025 else {return nil}
    return Double((y.max()! - y.min()!)/width)
}

func sample(_ image: CGImage) throws -> ActingSample {
    let faces=VNDetectFaceLandmarksRequest()
    let people=VNDetectHumanBodyPoseRequest()
    try VNImageRequestHandler(cgImage:image).perform([faces,people])
    var obs=ActingSample()
    let candidates=(faces.results ?? []).filter {
        $0.confidence>=0.6 && $0.boundingBox.width*CGFloat(image.width)>=48 && $0.landmarks != nil
    }.sorted{$0.boundingBox.width > $1.boundingBox.width}
    if let f=candidates.first, candidates.count==1 || candidates[1].boundingBox.width<f.boundingBox.width*0.65 {
        obs.yaw=f.yaw?.doubleValue
        obs.lips=opening(f.landmarks?.innerLips)
        if let l=opening(f.landmarks?.leftEye),let r=opening(f.landmarks?.rightEye){obs.eyes=(l+r)*0.5}
    }
    if let people=people.results,people.count==1 {
        let pts=try people[0].recognizedPoints(.all)
        let keys:[VNHumanBodyPoseObservation.JointName]=[.leftShoulder,.rightShoulder,.leftWrist,.rightWrist]
        let valid=keys.compactMap{pts[$0]}.filter{$0.confidence>0.35}.map(\.location)
        if valid.count==keys.count {
            let scale=hypot(valid[1].x-valid[0].x,valid[1].y-valid[0].y)
            if scale>0.08 {
                for i in 0...1 {
                    obs.pose.append(Double((valid[i+2].x-valid[i].x)/scale))
                    obs.pose.append(Double((valid[i+2].y-valid[i].y)/scale))
                }
            }
        }
    }
    return obs
}

func span(_ values:[Double]) -> Double {
    guard values.count>=3 else {return 0}
    return values.max()! - values.min()!
}

func main() async throws {
    guard CommandLine.arguments.count==2 else {exit(2)}
    let movie=AVURLAsset(url:URL(fileURLWithPath:CommandLine.arguments[1]))
    let generator=AVAssetImageGenerator(asset:movie)
    generator.maximumSize=CGSize(width:640,height:640)
    generator.appliesPreferredTrackTransform=true
    generator.requestedTimeToleranceBefore = .zero
    generator.requestedTimeToleranceAfter = .zero
    let seconds=try await movie.load(.duration).seconds
    guard seconds.isFinite && seconds>0 else {exit(2)}
    var obs=[ActingSample]()
    let count=min(12,max(3,Int(min(12,seconds*2))))
    for i in 0..<count {
        let time=CMTime(seconds:seconds*(Double(i)+0.5)/Double(count),preferredTimescale:60000)
        guard let frame=try? await generator.image(at:time) else {continue}
        if let value=autoreleasepool(invoking:{try? sample(frame.image)}){obs.append(value)}
    }
    let lips=obs.compactMap(\.lips),eyes=obs.compactMap(\.eyes),yaw=obs.compactMap(\.yaw)
    let pose=obs.map(\.pose).filter{$0.count==4}
    let movement=(0..<4).contains{ i in span(pose.map{$0[i]})>0.13 }
    let body:[String:Any]=["samples":obs.count,"requested":count,"faces":min(lips.count,eyes.count),
        "pose":pose.count,"gesture":movement,"head":span(yaw)>0.09,
        "mouth":span(lips)>0.04,"eyes":span(eyes)>0.05]
    FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:body))
}
do {try await main()} catch {exit(1)}

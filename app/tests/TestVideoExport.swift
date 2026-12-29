import Foundation

@main
struct TestVideoExport {
    static func main() throws {
        let fm = FileManager.default
        let dir = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString,isDirectory:true)
        let gallery = dir.appendingPathComponent("works",isDirectory:true)
        let id = "20261226-010101-abcdef01"
        let name = id + ".mp4"
        let original = gallery.appendingPathComponent(id).appendingPathComponent("video.mp4")
        try fm.createDirectory(at:original.deletingLastPathComponent(),withIntermediateDirectories:true)
        defer {try? fm.removeItem(at:dir)}
        let data = Data([0,1,2,3,255])
        try data.write(to:original)
        let dest = dir.appendingPathComponent("测试 保存.mp4")
        try VideoExport.save(name,history:gallery,to:dest)
        guard try Data(contentsOf:dest) == data else {fatalError("export bytes")}
        let master=original.deletingLastPathComponent().appendingPathComponent("native.mp4")
        try Data([13,17]).write(to:master)
        try VideoExport.save(name,history:gallery,to:dest,master:true)
        guard try Data(contentsOf:dest) == Data([13,17]) else {fatalError("master export bytes")}
        try Data([42]).write(to:dest)
        try VideoExport.save(name,history:gallery,to:dest)
        guard try Data(contentsOf:dest) == data else {fatalError("confirmed replacement")}
        func denied(_ bad:String, _ target:URL) {
            do {try VideoExport.save(bad,history:gallery,to:target);fatalError("unexpected export")}
            catch {}
        }
        denied("../"+name,dest)
        denied(name,original)
        denied(name,dir.appendingPathComponent("video.txt"))
        let link=dir.appendingPathComponent("link.mp4")
        try fm.createSymbolicLink(at:link,withDestinationURL:original)
        denied(name,link)
        try fm.createSymbolicLink(at:gallery.appendingPathComponent("20261226-010101-abcdef02"),withDestinationURL:original.deletingLastPathComponent())
        denied("20261226-010101-abcdef02.mp4",dest)
        guard try Data(contentsOf:original) == data else {fatalError("original changed")}
        print("VideoExport OK")
    }
}

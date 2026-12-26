import Foundation

// Only accept a single completed job ID in the gallery working directory.
let fm = FileManager.default
let gallery = URL(fileURLWithPath: fm.currentDirectoryPath, isDirectory: true)
let args = CommandLine.arguments
func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}
guard args.count == 2, args[1].utf8.count == 24,
      args[1].range(of: #"^[0-9]{8}-[0-9]{6}-[0-9a-f]{8}$"#, options: .regularExpression) != nil,
      gallery.standardizedFileURL.path == ProjectFolders(gallery.deletingLastPathComponent().deletingLastPathComponent()).history.standardizedFileURL.path,
      gallery.deletingLastPathComponent().lastPathComponent == "outputs"
else {fail("无效的作品名或作品库目录。")}
let job = gallery.appendingPathComponent(args[1],isDirectory:true)
do {
    let metadata=job.appendingPathComponent("job.json")
    let output = fm.fileExists(atPath:job.appendingPathComponent("video.mp4").path) ? "video.mp4" : "image.png"
    for u in [job,metadata,job.appendingPathComponent(output)] {
        let flags = try u.resourceValues(forKeys: [.isDirectoryKey,.isRegularFileKey,.isSymbolicLinkKey])
        guard flags.isSymbolicLink == false, (u == job ? flags.isDirectory : flags.isRegularFile) == true
        else {fail("作品包含无效路径，已取消。")}
    }
    try fm.trashItem(at:job,resultingItemURL:nil)
} catch {
    fail("无法移到废纸篓。\(error.localizedDescription)")
}

import Foundation
import Darwin

// The caller chooses a completed job or a recognized, rebuildable cache file.
let fm = FileManager.default
let gallery = URL(fileURLWithPath: fm.currentDirectoryPath, isDirectory: true)
var args = CommandLine.arguments
let recordOnly = args.count == 3 && args[1] == "--record"
if recordOnly { args.remove(at: 1) }
func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(1)
}
// Only a verified, catalog-owned upload copy, never an arbitrary path.
if args.count == 7, args[1] == "--asset" {
    let name=args[2]
    let runtime=gallery.deletingLastPathComponent()
    let root=runtime.deletingLastPathComponent()
    let expected=ProjectFolders(root).runtime.appendingPathComponent("uploads",isDirectory:true)
    let types=Set(["jpg","jpeg","heic","heif","png","bmp","tiff","webp","gif","mp4","m4v","mov","avi","webm","mkv","mp3","flac","ogg","wav","aac","m4a","aiff"])
    guard name.range(of:#"^[a-f0-9]{32}\.[a-z0-9]{2,6}$"#,options:.regularExpression) != nil,
          types.contains((name as NSString).pathExtension),
          gallery.standardizedFileURL.path==expected.standardizedFileURL.path,
          gallery.resolvingSymlinksInPath().standardizedFileURL.path==gallery.standardizedFileURL.path
    else {fail("无效的素材编号或目录。")}
    let item=gallery.appendingPathComponent(name)
    do {
        for directory in [runtime,gallery] {
            let flags=try directory.resourceValues(forKeys:[.isDirectoryKey,.isSymbolicLinkKey])
            guard flags.isDirectory==true,flags.isSymbolicLink==false else {fail("素材目录异常。")}
        }
        var info=stat()
        guard lstat(item.path,&info)==0,(info.st_mode & S_IFMT)==S_IFREG,info.st_nlink==1 else {fail("素材不是独立的普通文件。")}
        let stamp=Int64(info.st_mtimespec.tv_sec)*1_000_000_000+Int64(info.st_mtimespec.tv_nsec)
        guard [String(info.st_dev),String(info.st_ino),String(info.st_size),String(stamp)]==Array(args[3...6]) else {fail("素材已变更，请刷新。")}
        // Native autosaved drafts predate the asset catalog and live in the app's
        // preference domain. Check just the opaque ID, never return the draft.
        let saved=UserDefaults.standard.persistentDomain(forName:"local.pih3.Stargate")?["studioVideoDraftV1"] as? String
        guard saved?.contains(name) != true else {fail("素材仍用于已保存的视频草稿。")}
        try fm.trashItem(at:item,resultingItemURL:nil)
        exit(0)
    } catch {fail("无法将素材移到废纸篓。")}
}
if args.count == 3, args[1] == "--cache" {
    let root = gallery.deletingLastPathComponent()
    let runtime = ProjectFolders(root).runtime
    guard ["swiftvr.h3vc","swiftvr.h3vc.partial"].contains(args[2]),
          [runtime.path,root.appendingPathComponent("StargateCache").path].contains(gallery.path)
    else { fail("无效的缓存目录。") }
    do {
        let url = gallery.appendingPathComponent(args[2])
        let flags = try url.resourceValues(forKeys: [.isRegularFileKey,.isSymbolicLinkKey])
        guard flags.isRegularFile == true, flags.isSymbolicLink == false else { fail("无效的缓存文件。") }
        let handle = try FileHandle(forReadingFrom:url)
        let magic = handle.readData(ofLength:12)
        try handle.close()
        guard magic == Data([72,51,86,67,1,0,0,0,1,0,0,0]) else { fail("缓存标头不符。") }
        try fm.trashItem(at:url,resultingItemURL:nil)
        exit(0)
    } catch { fail("无法将缓存移至废纸篓。") }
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
    var check = [job,metadata]
    if recordOnly {
        let names = try fm.contentsOfDirectory(atPath:job.path)
        guard !names.contains("image.png"), !names.contains("video.mp4") else {fail("任务已有作品，请刷新。")}
    } else {check.append(job.appendingPathComponent(output))}
    for u in check {
        let flags = try u.resourceValues(forKeys: [.isDirectoryKey,.isRegularFileKey,.isSymbolicLinkKey])
        guard flags.isSymbolicLink == false, (u == job ? flags.isDirectory : flags.isRegularFile) == true
        else {fail("作品包含无效路径，已取消。")}
    }
    try fm.trashItem(at:job,resultingItemURL:nil)
} catch {
    fail("无法移到废纸篓。\(error.localizedDescription)")
}

import Foundation

// A work ID is the only input accepted from WebKit. Never copy a web URL.
enum VideoExport {
    enum Failure: LocalizedError {
        case invalid, same, incomplete
        var errorDescription: String? {
            switch self {
            case .invalid: return "作品文件不存在或已移动。"
            case .same: return "请在作品库以外选择保存位置。"
            case .incomplete: return "复制未完成，原始作品已保留。"
            }
        }
    }
    static func source(_ name: String, history: URL, master: Bool = false) throws -> URL {
        guard name.range(of: #"^[0-9]{8}-[0-9]{6}-[0-9a-f]{8}\.mp4\z"#, options: .regularExpression) != nil
        else { throw Failure.invalid }
        let file = history.appendingPathComponent(String(name.dropLast(4))).appendingPathComponent(master ? "native.mp4" : "video.mp4")
        let info = try file.resourceValues(forKeys: [.isRegularFileKey,.fileSizeKey,.isSymbolicLinkKey])
        guard info.isRegularFile == true, info.isSymbolicLink != true, (info.fileSize ?? 0) > 0,
              file.resolvingSymlinksInPath().deletingLastPathComponent().deletingLastPathComponent().path ==
                  history.resolvingSymlinksInPath().path,
              file.deletingLastPathComponent().resolvingSymlinksInPath().lastPathComponent == String(name.dropLast(4))
        else { throw Failure.invalid }
        return file
    }
    static func save(_ name: String, history: URL, to destination: URL, master: Bool = false) throws {
        let source = try source(name,history:history,master:master)
        let fm = FileManager.default
        let target = destination.resolvingSymlinksInPath().standardizedFileURL
        let library = history.resolvingSymlinksInPath().standardizedFileURL
        guard target.isFileURL, target.pathExtension.lowercased() == "mp4",
              !target.path.lowercased().hasPrefix(library.path.lowercased()+"/"),
              (try? destination.resourceValues(forKeys: [.isSymbolicLinkKey]).isSymbolicLink) != true
        else { throw Failure.same }
        // Copy to the chosen volume first. A full disk must leave an existing export intact.
        let tmp = destination.deletingLastPathComponent().appendingPathComponent(".stargate-\(UUID().uuidString).mp4")
        defer { try? fm.removeItem(at:tmp) }
        try fm.copyItem(at:source,to:tmp)
        guard try tmp.resourceValues(forKeys:[.fileSizeKey]).fileSize ==
                  source.resourceValues(forKeys:[.fileSizeKey]).fileSize else { throw Failure.incomplete }
        if fm.fileExists(atPath:destination.path) {
            guard try destination.resourceValues(forKeys:[.isRegularFileKey]).isRegularFile == true else { throw Failure.invalid }
            _ = try fm.replaceItemAt(destination, withItemAt:tmp)
        } else {
            try fm.moveItem(at:tmp,to:destination)
        }
    }
}

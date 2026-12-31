import Foundation

struct ProjectFolders {
    let runtime: URL
    let history: URL

    static func canonical(_ url: URL) -> URL {
        url.resolvingSymlinksInPath().standardizedFileURL
    }

    private static func directory(_ url: URL) -> Bool {
        var isDirectory: ObjCBool = false
        return FileManager.default.fileExists(atPath:url.path,isDirectory:&isDirectory) && isDirectory.boolValue
    }

    static func sourceCheckout(_ root: URL) -> Bool {
        let fm=FileManager.default
        return fm.fileExists(atPath:root.appendingPathComponent(".git").path) &&
               fm.fileExists(atPath:root.appendingPathComponent("app/pipeline.py").path)
    }

    static func existingProject(_ root: URL) -> Bool {
        let layout=ProjectFolders(root)
        if directory(root.appendingPathComponent("models")) {return true}
        // A source worktree may contain synthetic runtime/output folders from tests.
        // Without its own model directory, it is not an implicit production project.
        return !sourceCheckout(root) && directory(layout.runtime) && directory(layout.history)
    }

    static func suggestedRoot(container: URL, remembered: URL? = nil) -> URL {
        let bundle=canonical(container)
        // Side-by-side releases in the established project retain exactly the
        // old model lock, history, settings, uploads and restoration folders.
        let parent=bundle.deletingLastPathComponent()
        if sourceCheckout(bundle), existingProject(parent) {return parent}
        if existingProject(bundle) {return bundle}
        if let saved=remembered.map(canonical), existingProject(saved) {return saved}
        return bundle
    }

    static func legacyModelDirectory(container: URL) -> URL? {
        let inferred=suggestedRoot(container:container)
        let models=inferred.appendingPathComponent("models",isDirectory:true)
        let lock=models.appendingPathComponent(".pih3.lock")
        return directory(models) && FileManager.default.fileExists(atPath:lock.path) ? canonical(models):nil
    }

    static func selectable(_ root: URL) -> Bool {
        let folder=canonical(root)
        return directory(folder) && (!sourceCheckout(folder) || existingProject(folder))
    }

    init(_ root: URL) {
        let path = root.appendingPathComponent(".stargate-layout.json")
        let config = (try? JSONDecoder().decode([String: String].self, from: Data(contentsOf: path))) ?? [:]
        func folder(_ key: String, _ fallback: String) -> String {
            guard let name = config[key],
                  name.range(of: #"^[A-Za-z0-9_-]{1,64}$"#, options: .regularExpression) != nil
            else { return fallback }
            return name
        }
        runtime = root.appendingPathComponent(folder("runtime", "StargateRuntime"), isDirectory: true)
        history = root.appendingPathComponent("outputs", isDirectory: true)
            .appendingPathComponent(folder("library", "Stargate"), isDirectory: true)
    }
}

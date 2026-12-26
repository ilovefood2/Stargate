import Foundation

struct ProjectFolders {
    let runtime: URL
    let history: URL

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

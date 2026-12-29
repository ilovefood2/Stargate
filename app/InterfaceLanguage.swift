import Foundation

enum InterfaceLanguage: String {
    case chinese = "zh-Hans", english = "en"

    static var current: Self {
        get { UserDefaults.standard.string(forKey:"interfaceLanguage") == english.rawValue ? .english : .chinese }
        set { UserDefaults.standard.set(newValue.rawValue, forKey:"interfaceLanguage") }
    }

    private static let catalog: [String:String] = {
        guard let url=Bundle.main.url(forResource:"en",withExtension:"json",subdirectory:"ui"),
              let data=try? Data(contentsOf:url),
              let words=try? JSONDecoder().decode([String:String].self,from:data) else {return [:]}
        return words
    }()

    func text(_ source:String) -> String {
        self == .english ? Self.catalog[source] ?? source : source
    }

    func version(_ info:[String:Any]) -> String {
        let version=info["CFBundleShortVersionString"] as? String ?? "–"
        let build=info["CFBundleVersion"] as? String ?? "–"
        return self == .english ? "Version \(version) (Build \(build))" : "版本 \(version)（构建号 \(build)）"
    }

    // Translate the stage header only. The original log remains safe to copy.
    func stage(_ source:String) -> String {
        guard self == .english else {return source}
        return source.components(separatedBy:" · ").map { part in
            if part.hasPrefix("前方 "), part.hasSuffix(" 项") {
                return String(part.dropFirst(3).dropLast(2)) + " ahead"
            }
            if let i=part.firstIndex(of:" "), part[i...].contains(where: { $0.isNumber }) {
                let name=String(part[..<i])
                if let label=Self.catalog[name] {
                    return label + String(part[i...]).replacingOccurrences(of:" 步",with:" steps")
                }
            }
            if part.hasSuffix(" 步") {return String(part.dropLast(2)) + " steps"}
            return text(part)
        }.joined(separator:" · ")
    }
}

func uiText(_ source:String) -> String { InterfaceLanguage.current.text(source) }

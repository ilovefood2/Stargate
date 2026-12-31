// The local worker supplies the endpoint and operation over stdin. No secrets in argv.
import Foundation
import Security

func finish(_ code: Int32, _ data: Data? = nil) -> Never {
    if let data = data { FileHandle.standardOutput.write(data) }
    exit(code)
}

let input = FileHandle.standardInput.readDataToEndOfFile()
guard input.count <= 8192,
      let request = try? JSONDecoder().decode([String:String].self, from:input),
      let operation = request["action"], let account = request["account"],
      account == "deepseek" || account.hasPrefix("lan:") else { finish(2) }
let query: [CFString:Any] = [
    kSecClass:kSecClassGenericPassword,
    kSecAttrService:"local.pih3.Stargate.assistant",
    kSecAttrAccount:account
]
var status: OSStatus
switch operation {
case "read","has":
    var find = query
    find[kSecMatchLimit] = kSecMatchLimitOne
    find[kSecReturnData] = operation == "read"
    find[kSecReturnAttributes] = operation == "has"
    var result: CFTypeRef?
    status = SecItemCopyMatching(find as CFDictionary, &result)
    if status == errSecSuccess {finish(0, operation == "read" ? result as? Data : nil)}
case "save":
    guard let key = request["key"], !key.isEmpty else {finish(2)}
    let update: [CFString:Any] = [kSecValueData:Data(key.utf8)]
    status = SecItemUpdate(query as CFDictionary, update as CFDictionary)
    if status == errSecItemNotFound {
        var item = query
        item[kSecAttrLabel] = "Stargate · " + account
        item[kSecValueData] = Data(key.utf8)
        item[kSecAttrSynchronizable] = false
        status = SecItemAdd(item as CFDictionary, nil)
    }
case "forget":
    status = SecItemDelete(query as CFDictionary)
    if status == errSecItemNotFound {finish(0)}
default: finish(2)
}
finish(status == errSecSuccess ? 0 : status == errSecItemNotFound ? 3 : 1)

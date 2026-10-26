import Foundation
import CryptoKit

/// Keychain accounts are bound to one canonical HTTPS API origin.
enum SessionOrigin {
    static func canonical(_ input: String) -> String? {
        guard input.count <= 2048,
              let url = URLComponents(string: input.trimmingCharacters(in: .whitespacesAndNewlines)),
              url.scheme?.lowercased() == "https",
              let host = url.host?.lowercased(), !host.isEmpty,
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil,
              url.path.isEmpty || url.path == "/",
              url.port == nil || (1...65535).contains(url.port!) else { return nil }
        // On an iPhone these addresses identify the phone, not the desktop.
        let plainHost = host.trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
        guard plainHost != "localhost", !plainHost.hasSuffix(".localhost"),
              !plainHost.hasPrefix("127."), !["::1", "::", "0.0.0.0"].contains(plainHost) else { return nil }
        let formattedHost = host.contains(":") && !host.hasPrefix("[") ? "[\(host)]" : host
        return "https://" + formattedHost + ((url.port != nil && url.port != 443) ? ":\(url.port!)" : "")
    }

    static func account(_ origin: String) -> String {
        SHA256.hash(data: Data(origin.utf8)).map { String(format: "%02x", $0) }.joined()
    }
}

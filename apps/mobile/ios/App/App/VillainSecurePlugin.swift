import Foundation
import Capacitor
import Security
import LocalAuthentication

/// Stores only opaque VILLAINTRADE sessions. Broker/model/wallet credentials
/// never cross this bridge. Native Keychain access control enforces biometrics;
/// a modified JavaScript caller cannot disable protection on an existing item.
@objc(VillainSecurePlugin)
public final class VillainSecurePlugin: CAPPlugin, CAPBridgedPlugin {
    public let identifier = "VillainSecurePlugin"
    public let jsName = "VillainSecure"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "configure", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "saveSession", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "loadSession", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "clearSession", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "biometricStatus", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "unlock", returnType: CAPPluginReturnPromise)
    ]

    private let service = "com.villaintrade.mobile.session.v1"
    private let queue = DispatchQueue(label: "com.villaintrade.mobile.keychain")
    private var configuredOrigin: String?

    private struct Session: Codable {
        let origin: String
        let token: String
        let expiresAt: Double
        let biometric: Bool
    }

    private func origin(_ call: CAPPluginCall) -> String? {
        guard let raw = call.getString("origin"), let value = SessionOrigin.canonical(raw),
              configuredOrigin == value else {
            call.reject("Configure the HTTPS backend origin before accessing its saved session.", "ORIGIN_REQUIRED")
            return nil
        }
        return value
    }

    private func query(_ origin: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: service,
         kSecAttrAccount as String: SessionOrigin.account(origin),
         kSecAttrSynchronizable as String: false]
    }

    @objc public func configure(_ call: CAPPluginCall) {
        queue.async {
            guard let raw = call.getString("origin"), let value = SessionOrigin.canonical(raw) else {
                call.reject("The native app requires an HTTPS backend origin without a path or credentials.", "HTTPS_REQUIRED")
                return
            }
            self.configuredOrigin = value
            call.resolve(["origin": value])
        }
    }

    @objc public func biometricStatus(_ call: CAPPluginCall) {
        let context = LAContext()
        var error: NSError?
        let available = context.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &error)
        let kind = context.biometryType == .faceID ? "faceID" : context.biometryType == .touchID ? "touchID" : "none"
        call.resolve(["available": available, "biometryType": kind])
    }

    @objc public func saveSession(_ call: CAPPluginCall) {
        queue.async {
            guard let origin = self.origin(call) else { return }
            guard let token = call.getString("token"), (20...4096).contains(token.utf8.count),
                  token.unicodeScalars.allSatisfy({ $0.value >= 33 && $0.value <= 126 }) else {
                call.reject("A valid opaque backend session is required.", "INVALID_SESSION"); return
            }
            let now = Date().timeIntervalSince1970
            let requestedExpiry = call.getDouble("expiresAt") ?? (now + 8 * 3600)
            guard requestedExpiry.isFinite, requestedExpiry > now else {
                call.reject("The backend session has expired. Sign in again.", "SESSION_EXPIRED"); return
            }
            let context = LAContext()
            var authError: NSError?
            let available = context.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &authError)
            let biometric = call.getBool("biometric") ?? available
            if biometric && !available {
                call.reject("Enroll Face ID or Touch ID before enabling biometric session protection.", "BIOMETRIC_UNAVAILABLE"); return
            }
            let session = Session(origin: origin, token: token,
                                  expiresAt: min(requestedExpiry, now + 8 * 3600), biometric: biometric)
            guard let data = try? JSONEncoder().encode(session) else {
                call.reject("The session could not be encoded.", "SECURE_STORAGE_ERROR"); return
            }
            var attributes: [String: Any] = [kSecValueData as String: data]
            if biometric {
                var error: Unmanaged<CFError>?
                guard let control = SecAccessControlCreateWithFlags(nil,
                    kSecAttrAccessibleWhenUnlockedThisDeviceOnly, .biometryCurrentSet, &error) else {
                    call.reject("Biometric Keychain protection is unavailable.", "SECURE_STORAGE_ERROR"); return
                }
                attributes[kSecAttrAccessControl as String] = control
            } else {
                attributes[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
            }
            let base = self.query(origin)
            // Replacing a session follows an explicit server-authenticated login
            // or renewal. No API/provider password is ever persisted here.
            let deletion = SecItemDelete(base as CFDictionary)
            guard deletion == errSecSuccess || deletion == errSecItemNotFound else {
                call.reject("The previous session could not be replaced safely.", "SECURE_STORAGE_ERROR"); return
            }
            let status = SecItemAdd(base.merging(attributes) { _, new in new } as CFDictionary, nil)
            guard status == errSecSuccess else {
                call.reject("iOS Keychain could not save this session.", "SECURE_STORAGE_ERROR"); return
            }
            call.resolve(["saved": true, "origin": origin, "expiresAt": session.expiresAt, "biometric": biometric])
        }
    }

    private func read(_ call: CAPPluginCall, origin: String, context: LAContext) {
        var request = query(origin)
        request[kSecReturnData as String] = true
        request[kSecMatchLimit as String] = kSecMatchLimitOne
        request[kSecUseAuthenticationContext as String] = context
        var result: CFTypeRef?
        let status = SecItemCopyMatching(request as CFDictionary, &result)
        if status == errSecItemNotFound { call.resolve(["token": NSNull()]); return }
        if status == errSecInteractionNotAllowed || status == errSecAuthFailed || status == errSecUserCanceled {
            call.reject("Unlock the saved session with Face ID or Touch ID, or sign in again.", "BIOMETRIC_REQUIRED"); return
        }
        guard status == errSecSuccess, let data = result as? Data,
              let session = try? JSONDecoder().decode(Session.self, from: data), session.origin == origin else {
            call.reject("The protected session is unavailable. Sign in again.", "SECURE_STORAGE_ERROR"); return
        }
        if session.expiresAt <= Date().timeIntervalSince1970 {
            SecItemDelete(query(origin) as CFDictionary)
            call.resolve(["token": NSNull(), "expired": true]); return
        }
        call.resolve(["origin": session.origin, "token": session.token,
                      "expiresAt": session.expiresAt, "biometric": session.biometric])
    }

    @objc public func loadSession(_ call: CAPPluginCall) {
        queue.async {
            guard let origin = self.origin(call) else { return }
            let context = LAContext()
            context.interactionNotAllowed = true
            // Never trigger a biometric dialog during automatic background or
            // startup refresh. The user's Unlock button invokes unlock().
            self.read(call, origin: origin, context: context)
        }
    }

    @objc public func unlock(_ call: CAPPluginCall) {
        queue.async {
            guard let origin = self.origin(call) else { return }
            let context = LAContext()
            context.localizedCancelTitle = "Cancel"
            var error: NSError?
            guard context.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &error) else {
                call.reject("Biometric unlock is unavailable. Use your backend password and authenticator.", "BIOMETRIC_UNAVAILABLE"); return
            }
            context.evaluatePolicy(.deviceOwnerAuthenticationWithBiometrics,
                localizedReason: "Unlock your VILLAINTRADE session") { success, _ in
                guard success else {
                    call.reject("Biometric unlock was cancelled or unsuccessful.", "BIOMETRIC_CANCELLED"); return
                }
                self.queue.async { self.read(call, origin: origin, context: context) }
            }
        }
    }

    @objc public func clearSession(_ call: CAPPluginCall) {
        queue.async {
            guard let origin = self.origin(call) else { return }
            let status = SecItemDelete(self.query(origin) as CFDictionary)
            guard status == errSecSuccess || status == errSecItemNotFound else {
                call.reject("The saved session could not be removed.", "SECURE_STORAGE_ERROR"); return
            }
            call.resolve(["cleared": true])
        }
    }
}

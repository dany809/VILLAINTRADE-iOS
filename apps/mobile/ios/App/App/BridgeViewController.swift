import UIKit
import Capacitor

/// Explicit registration keeps the app-local Keychain bridge in the shipped
/// native target without relying on a JavaScript-only plugin declaration.
final class BridgeViewController: CAPBridgeViewController {
    override func capacitorDidLoad() {
        bridge?.registerPluginInstance(VillainSecurePlugin())
        webView?.isOpaque = false
        webView?.backgroundColor = UIColor(red: 8/255, green: 12/255, blue: 19/255, alpha: 1)
    }
}

import XCTest
@testable import App

final class SessionOriginTests: XCTestCase {
    func testCanonicalHTTPSOriginAndDefaultPort() {
        XCTAssertEqual(SessionOrigin.canonical("https://Example.COM:443/"), "https://example.com")
        XCTAssertEqual(SessionOrigin.canonical("https://backend.example:8443"), "https://backend.example:8443")
    }
    func testRejectsHTTPAndPhoneLoopbackSubstitution() {
        XCTAssertNil(SessionOrigin.canonical("http://127.0.0.1:8000"))
        XCTAssertNil(SessionOrigin.canonical("http://backend.example"))
        XCTAssertNil(SessionOrigin.canonical("capacitor://localhost"))
        XCTAssertNil(SessionOrigin.canonical("https://127.0.0.1:8000"))
        XCTAssertNil(SessionOrigin.canonical("https://localhost"))
        XCTAssertNil(SessionOrigin.canonical("https://[::1]"))
    }
    func testRejectsCredentialsPathsQueriesAndFragments() {
        for value in ["https://user:password@example.com", "https://example.com/api/v1", "https://example.com?token=secret", "https://example.com/#secret"] {
            XCTAssertNil(SessionOrigin.canonical(value))
        }
    }
    func testKeychainAccountDoesNotContainOriginAndIsStable() {
        let first = SessionOrigin.account("https://one.example")
        XCTAssertEqual(first.count, 64)
        XCTAssertEqual(first, SessionOrigin.account("https://one.example"))
        XCTAssertNotEqual(first, SessionOrigin.account("https://two.example"))
    }
    func testRejectsInvalidPortsAndOversizedValues() {
        XCTAssertNil(SessionOrigin.canonical("https://example.com:65536"))
        XCTAssertNil(SessionOrigin.canonical(String(repeating: "x", count: 2049)))
    }
}

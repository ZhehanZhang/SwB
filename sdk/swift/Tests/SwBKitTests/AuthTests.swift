import CryptoKit
import Foundation
import Testing
@testable import SwBKit

struct AuthTests {
    @Test
    func pairingPersistsBearerAndDoesNotRefresh() async throws {
        let fixture = AuthFixture()
        fixture.redeemPairing = { code in
            #expect(code == "ABC-123")
            return AuthReply(json: ["key": "paired-key", "key_id": "agent-key-id"])
        }
        let store = MemoryTokenStore()
        let auth = fixture.auth(store: store)
        await #expect(throws: SwBAuthError.notJoined) { _ = try await auth.accessToken() }
        try await auth.join(pairingCode: " ABC-123\n")
        #expect(try await auth.accessToken() == "paired-key")
        #expect(try await fixture.auth(store: store).accessToken() == "paired-key")
        #expect(try await auth.refreshAfterUnauthorized("paired-key") == nil)
        #expect(fixture.requests == ["/connect"])
    }

    @Test
    func dcrExchangesCodeAndRefreshesConcurrentlyWithTheRotatedToken() async throws {
        let fixture = AuthFixture()
        let store = MemoryTokenStore()
        let auth = fixture.auth(store: store)
        try await auth.joinOAuth(fixture.configuration, presenter: fixture.presenter())
        #expect(fixture.requests == [
            "/.well-known/oauth-protected-resource/mcp",
            "/.well-known/oauth-authorization-server",
            "/register",
            "/token",
        ])
        #expect(try await auth.accessToken() == "access-0")

        fixture.clock.advance(by: 1000)
        try await withThrowingTaskGroup(of: String?.self) { group in
            for index in 0..<20 {
                group.addTask {
                    if index.isMultiple(of: 2) {
                        try await auth.accessToken()
                    } else {
                        try await auth.refreshAfterUnauthorized("access-0")
                    }
                }
            }
            for try await result in group {
                #expect(result == "access-1")
            }
        }
        #expect(fixture.refreshRequests == ["refresh-0"])

        let reopened = fixture.auth(store: store)
        #expect(try await reopened.accessToken() == "access-1")
        #expect(try await reopened.refreshAfterUnauthorized("access-0") == "access-1")
        #expect(try await reopened.refreshAfterUnauthorized("access-1") == "access-2")
        #expect(fixture.refreshRequests == ["refresh-0", "refresh-1"])
    }

    @Test
    func cimdUsesTheDocumentURLAsClientIDWithoutDCR() async throws {
        let fixture = AuthFixture()
        let documentURL = try #require(URL(string: "https://example.org/swift-client.json"))
        fixture.metadataDocument = documentURL
        fixture.resourcePathMissing = true
        let auth = fixture.auth()
        let configuration = SwBOAuthConfiguration(
            clientName: fixture.configuration.clientName,
            redirectURI: fixture.configuration.redirectURI,
            clientMetadataURL: documentURL
        )
        try await auth.joinOAuth(configuration, presenter: fixture.presenter())
        #expect(try await auth.accessToken() == "access-0")
        #expect(fixture.requests == [
            "/.well-known/oauth-protected-resource/mcp",
            "/.well-known/oauth-protected-resource",
            "/.well-known/oauth-authorization-server",
            "/token",
        ])
    }

    @Test(arguments: ["state", "iss", "path", "duplicate-code", "denied"])
    func rejectsInvalidOwnerApprovalBeforeTokenExchange(failure: String) async throws {
        let fixture = AuthFixture()
        let auth = fixture.auth()
        let presenter = fixture.presenter { callback, items in
            switch failure {
            case "state":
                items[1].value = "another-state"
            case "iss":
                items[2].value = "https://different.example"
            case "path":
                callback.path = "/different-callback"
            case "duplicate-code":
                items.append(URLQueryItem(name: "code", value: "second-code"))
            case "denied":
                items[0] = URLQueryItem(name: "error", value: "access_denied")
            default:
                Issue.record("Unknown fixture variant")
            }
        }
        let expected: SwBAuthError = failure == "denied" ? .authorizationDenied : .invalidCallback
        await #expect(throws: expected) {
            try await auth.joinOAuth(fixture.configuration, presenter: presenter)
        }
        #expect(!fixture.requests.contains("/token"))
        await #expect(throws: SwBAuthError.notJoined) { _ = try await auth.accessToken() }
    }

    @Test(arguments: [
        "http://example.org",
        "https://name:password@example.org",
        "https://example.org/?params=1",
        "https://example.org/#section",
        "https://example.org/path/%2e%2e",
    ])
    func rejectsInvalidServerURL(address: String) async throws {
        let auth = SwBAuth(serverURL: try #require(URL(string: address)), tokenStore: MemoryTokenStore())
        await #expect(throws: SwBAuthError.invalidServerURL) {
            try await auth.join(pairingCode: "ABC-123")
        }
    }

    @Test
    func acceptsLoopbackAndNormalizesServerRoot() throws {
        let root = try #require(URL(string: "http://LOCALHOST:80/swift/"))
        #expect(try SwBAuthAddress.root(root).absoluteString == "http://localhost/swift")
        let ipv6 = try #require(URL(string: "http://[::1]:1234/"))
        #expect(try SwBAuthAddress.root(ipv6).absoluteString == "http://[::1]:1234")
    }

    @Test
    func refusesPairingRedirect() async throws {
        let fixture = AuthFixture()
        fixture.redeemPairing = { _ in
            AuthReply(status: 307, headers: ["Location": "http://elsewhere.example/connect"], json: [:])
        }
        let auth = fixture.auth()
        await #expect(throws: SwBAuthError.unexpectedRedirect) {
            try await auth.join(pairingCode: "ABC-123")
        }
        #expect(fixture.requests == ["/connect"])
    }

    @Test
    func refusesOAuthEndpointOnDifferentOrigin() async throws {
        let fixture = AuthFixture()
        fixture.tokenEndpoint = URL(string: "https://different.example/token")!
        let auth = fixture.auth()
        await #expect(throws: SwBAuthError.invalidResponse) {
            try await auth.joinOAuth(fixture.configuration, presenter: fixture.presenter())
        }
        #expect(fixture.requests == [
            "/.well-known/oauth-protected-resource/mcp",
            "/.well-known/oauth-authorization-server",
        ])
    }

    @Test
    func rejectsRevokedGrantAndClearsItsStoredCredentials() async throws {
        let fixture = AuthFixture()
        let store = MemoryTokenStore()
        let auth = fixture.auth(store: store)
        try await auth.joinOAuth(fixture.configuration, presenter: fixture.presenter())
        fixture.revokeGrant = true
        await #expect(throws: SwBAuthError.notJoined) {
            _ = try await auth.refreshAfterUnauthorized("access-0")
        }
        await #expect(throws: SwBAuthError.notJoined) {
            _ = try await fixture.auth(store: store).accessToken()
        }
        #expect(fixture.refreshRequests == ["refresh-0"])
    }

    @Test
    func retriesSavingARotatedGrantWithoutReplayingTheSpentRefreshToken() async throws {
        let fixture = AuthFixture()
        let store = AuthFlakyTokenStore()
        let auth = fixture.auth(store: store)
        try await auth.joinOAuth(fixture.configuration, presenter: fixture.presenter())
        store.failNextSave()
        await #expect(throws: AuthFlakyTokenStore.Failure.self) {
            _ = try await auth.refreshAfterUnauthorized("access-0")
        }
        #expect(try await auth.accessToken() == "access-1")
        #expect(try await fixture.auth(store: store).accessToken() == "access-1")
        #expect(fixture.refreshRequests == ["refresh-0"])
    }
}

struct FileClientTests {
    private static let digest = "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"

    @Test func ownerFileRequestsUseConsoleAuthAndDecodeResponses() async throws {
        let fixture = FileClientFixture { request in
            let settings = [
                "max_bundle_bytes": 209715200, "max_file_bytes": 209715200, "max_files": 2000,
                "retention_days": 30, "url_ttl_seconds": 300,
            ]
            #expect(request.value(forHTTPHeaderField: "Cookie") == "__Host-swb_session=fixture-owner")
            #expect(request.value(forHTTPHeaderField: "Authorization") == nil)
            switch (request.httpMethod, request.url?.path) {
            case ("GET", "/auth/session"):
                return AuthReply(json: ["signed_in": true, "csrf": "fixture-csrf"])
            case ("GET", "/api/settings/files"):
                return AuthReply(json: settings)
            case ("POST", "/api/settings/files"):
                #expect(request.value(forHTTPHeaderField: "X-CSRF-Token") == "fixture-csrf")
                #expect(request.value(forHTTPHeaderField: "Content-Type") == "application/json")
                let update = try? JSONDecoder().decode([String: Int].self, from: requestBody(request))
                #expect(update == ["retention_days": 14])
                return AuthReply(json: settings.merging(["retention_days": 14]) { _, new in new })
            case ("GET", "/api/files"):
                guard let url = request.url, let query = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems else {
                    return AuthReply(json: ["files": []])
                }
                #expect(query == [URLQueryItem(name: "conversation", value: "h_example&one")])
                return AuthReply(json: ["files": [[
                    "id": "f_example", "name": "hello.txt", "path": "notes/hello.txt", "size": 5,
                    "sha256": Self.digest, "media_type": "text/plain", "conversation": "h_example&one",
                    "uploader": "agent:writer", "trust": "agent",
                    "created_at": "2026-12-20T12:00:00Z", "expires_at": "2027-01-19T12:00:00Z",
                ] as [String: Any]]])
            case ("GET", "/api/files/f_example/content"):
                return AuthReply(headers: ["x-swb-sha256": Self.digest.uppercased()], json: [:], data: Data("hello".utf8))
            case ("DELETE", "/api/files/f_example"):
                #expect(request.value(forHTTPHeaderField: "X-CSRF-Token") == "fixture-csrf")
                return AuthReply(status: 204, json: [:], data: Data())
            default:
                Issue.record("Unexpected owner API request")
                return AuthReply(status: 404, json: [:])
            }
        }
        let client = fixture.client
        #expect(try await client.filesSettings().maxFiles == 2000)
        #expect(try await client.updateFilesSettings(.init(retentionDays: 14)).retentionDays == 14)
        #expect(try await client.files().isEmpty)
        let files = try await client.files(conversation: "h_example&one")
        let file = try #require(files.first)
        #expect(file.path == "notes/hello.txt")
        #expect(file.mediaType == "text/plain")
        #expect(file.trust == "agent")
        let downloaded = try await client.fileContent(id: file.id)
        #expect(downloaded.data == Data("hello".utf8))
        #expect(downloaded.sha256 == Self.digest.uppercased())
        try await client.deleteFile(id: file.id)
        withExtendedLifetime(fixture) {}
    }

    @Test func fileContentRejectsMissingHashAndChangedBytes() async throws {
        let fixture = FileClientFixture { request in
            let headers = request.url?.path == "/api/files/f_changed/content" ? ["X-SwB-SHA256": Self.digest] : [:]
            return AuthReply(headers: headers, json: [:], data: Data("changed".utf8))
        }
        await #expect(throws: SwBClientError.invalidFileDigest) {
            _ = try await fixture.client.fileContent(id: "f_missing")
        }
        await #expect(throws: SwBClientError.fileDigestMismatch) {
            _ = try await fixture.client.fileContent(id: "f_changed")
        }
    }

    @Test func fileRequestsRejectInvalidIDsAndOwnerWritesRequireAnActiveSession() async throws {
        let fixture = FileClientFixture { request in
            #expect(request.httpMethod == "GET")
            #expect(request.url?.path == "/auth/session")
            return AuthReply(json: ["signed_in": false, "csrf": NSNull()])
        }
        await #expect(throws: SwBClientError.invalidFileID) {
            try await fixture.client.deleteFile(id: "../settings")
        }
        await #expect(throws: SwBClientError.ownerSessionRequired) {
            try await fixture.client.deleteFile(id: "f_example")
        }
    }
}

private final class FileClientFixture {
    let client: SwBClient
    private let host = "\(UUID().uuidString.lowercased()).swb.test"

    init(handler: @escaping @Sendable (URLRequest) -> AuthReply) {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.protocolClasses = [AuthStubURLProtocol.self]
        configuration.httpShouldSetCookies = false
        configuration.httpCookieStorage = nil
        client = SwBClient(
            serverURL: URL(string: "https://\(host)")!,
            ownerSessionCookie: "fixture-owner",
            ownerSessionConfiguration: configuration
        )
        AuthStubURLProtocol.routes.register(host: host, handler: handler)
    }

    deinit {
        AuthStubURLProtocol.routes.unregister(host: host)
    }
}

private struct AuthPresenter: SwBOAuthPresenter {
    let callback: @MainActor @Sendable (URL, URL) throws -> URL

    @MainActor
    func authorize(url: URL, callbackURL: URL) async throws -> URL {
        try callback(url, callbackURL)
    }
}

private final class AuthFixture: @unchecked Sendable {
    private struct State {
        var requests: [String] = []
        var refreshRequests: [String] = []
        var challenge: String?
        var tokenEndpoint: URL?
        var metadataDocument: URL?
        var resourcePathMissing = false
        var revokeGrant = false
        var redeemPairing: (@Sendable (String) -> AuthReply)?
    }

    let root = URL(string: "https://\(UUID().uuidString.lowercased()).swb.test")!
    let clock = AuthTestClock()
    let configuration = SwBOAuthConfiguration(
        clientName: "Swift App",
        redirectURI: URL(string: "example.swb.swift:/callback?route=a+b")!
    )

    private let lock = NSLock()
    private var state = State()
    private let session: URLSession

    init() {
        let config = URLSessionConfiguration.ephemeral
        config.protocolClasses = [AuthStubURLProtocol.self]
        session = URLSession(configuration: config)
        AuthStubURLProtocol.routes.register(host: root.host!) { [weak self] request in
            self?.receive(request) ?? AuthReply(status: 500, json: [:])
        }
    }

    deinit {
        AuthStubURLProtocol.routes.unregister(host: root.host!)
        session.invalidateAndCancel()
    }

    var requests: [String] { lock.withLock { state.requests } }
    var refreshRequests: [String] { lock.withLock { state.refreshRequests } }

    var redeemPairing: (@Sendable (String) -> AuthReply)? {
        get { lock.withLock { state.redeemPairing } }
        set { lock.withLock { state.redeemPairing = newValue } }
    }

    var metadataDocument: URL? {
        get { lock.withLock { state.metadataDocument } }
        set { lock.withLock { state.metadataDocument = newValue } }
    }

    var tokenEndpoint: URL? {
        get { lock.withLock { state.tokenEndpoint } }
        set { lock.withLock { state.tokenEndpoint = newValue } }
    }

    var resourcePathMissing: Bool {
        get { lock.withLock { state.resourcePathMissing } }
        set { lock.withLock { state.resourcePathMissing = newValue } }
    }

    var revokeGrant: Bool {
        get { lock.withLock { state.revokeGrant } }
        set { lock.withLock { state.revokeGrant = newValue } }
    }

    func auth(store: any TokenStore = MemoryTokenStore()) -> SwBAuth {
        SwBAuth(serverURL: root, tokenStore: store, session: session, now: clock.now)
    }

    func presenter(
        mutate: @escaping @Sendable (inout URLComponents, inout [URLQueryItem]) -> Void = { _, _ in }
    ) -> AuthPresenter {
        AuthPresenter { url, callbackURL in
            #expect(url.path == "/authorize")
            let query = try #require(URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems)
            let fields = Dictionary(uniqueKeysWithValues: query.map { ($0.name, $0.value ?? "") })
            #expect(fields["client_id"] == self.clientID)
            #expect(fields["response_type"] == "code")
            #expect(fields["scope"] == "switchboard")
            #expect(fields["code_challenge_method"] == "S256")
            #expect(fields["code_challenge"]?.count == 43)
            #expect(fields["redirect_uri"] == self.configuration.redirectURI.absoluteString)
            #expect(fields["resource"] == self.root.appending(path: "mcp").absoluteString)
            #expect(fields["state"]?.count == 43)
            self.lock.withLock { self.state.challenge = fields["code_challenge"] }
            var callback = try #require(URLComponents(url: callbackURL, resolvingAgainstBaseURL: false))
            var reply = [
                URLQueryItem(name: "code", value: "fixture-code"),
                URLQueryItem(name: "state", value: fields["state"]),
                URLQueryItem(name: "iss", value: self.root.absoluteString),
            ]
            mutate(&callback, &reply)
            callback.queryItems = (callback.queryItems ?? []) + reply
            return try #require(callback.url)
        }
    }

    private var clientID: String { metadataDocument?.absoluteString ?? "dcr-client" }

    private func receive(_ request: URLRequest) -> AuthReply {
        let path = request.url!.path
        lock.withLock { state.requests.append(path) }
        switch path {
        case "/connect":
            #expect(request.httpMethod == "POST")
            #expect(request.value(forHTTPHeaderField: "Content-Type") == "application/json")
            let body = (try? JSONSerialization.jsonObject(with: requestBody(request))) as? [String: String]
            return redeemPairing?(body?["code"] ?? "") ?? AuthReply(status: 500, json: [:])
        case "/.well-known/oauth-protected-resource/mcp", "/.well-known/oauth-protected-resource":
            if path.hasSuffix("/mcp"), resourcePathMissing { return AuthReply(status: 404, json: [:]) }
            return AuthReply(json: [
                "resource": root.appending(path: "mcp").absoluteString,
                "authorization_servers": [root.absoluteString],
            ])
        case "/.well-known/oauth-authorization-server":
            return AuthReply(json: [
                "issuer": root.absoluteString,
                "authorization_endpoint": root.appending(path: "authorize").absoluteString,
                "token_endpoint": (tokenEndpoint ?? root.appending(path: "token")).absoluteString,
                "registration_endpoint": root.appending(path: "register").absoluteString,
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["none"],
                "client_id_metadata_document_supported": true,
            ])
        case "/register":
            #expect(request.httpMethod == "POST")
            #expect(request.value(forHTTPHeaderField: "Content-Type") == "application/json")
            let body = (try? JSONSerialization.jsonObject(with: requestBody(request))) as? [String: Any]
            #expect(body?["client_name"] as? String == configuration.clientName)
            #expect(body?["redirect_uris"] as? [String] == [configuration.redirectURI.absoluteString])
            #expect(body?["token_endpoint_auth_method"] as? String == "none")
            #expect(body?["response_types"] as? [String] == ["code"])
            #expect(body?["grant_types"] as? [String] == ["authorization_code", "refresh_token"])
            return AuthReply(status: 201, json: [
                "client_id": clientID,
                "redirect_uris": [configuration.redirectURI.absoluteString],
                "token_endpoint_auth_method": "none",
            ])
        case "/token":
            return tokens(request)
        default:
            Issue.record("Unexpected request path \(path)")
            return AuthReply(status: 404, json: [:])
        }
    }

    private func tokens(_ request: URLRequest) -> AuthReply {
        #expect(request.httpMethod == "POST")
        #expect(request.value(forHTTPHeaderField: "Content-Type") == "application/x-www-form-urlencoded")
        var form = URLComponents()
        form.percentEncodedQuery = String(decoding: requestBody(request), as: UTF8.self)
        let fields = Dictionary(uniqueKeysWithValues: (form.queryItems ?? []).map { ($0.name, $0.value ?? "") })
        #expect(fields["client_id"] == clientID)
        #expect(fields["resource"] == root.appending(path: "mcp").absoluteString)
        #expect(fields["client_secret"] == nil)
        let index: Int
        if fields["grant_type"] == "authorization_code" {
            #expect(fields["code"] == "fixture-code")
            #expect(fields["redirect_uri"] == configuration.redirectURI.absoluteString)
            let verifier = fields["code_verifier"] ?? ""
            #expect(verifier.count == 43)
            let digest = Data(SHA256.hash(data: Data(verifier.utf8))).base64EncodedString()
                .replacingOccurrences(of: "=", with: "")
                .replacingOccurrences(of: "+", with: "-")
                .replacingOccurrences(of: "/", with: "_")
            #expect(digest == lock.withLock { state.challenge })
            index = 0
        } else {
            #expect(fields["grant_type"] == "refresh_token")
            index = lock.withLock {
                state.refreshRequests.append(fields["refresh_token"] ?? "")
                return state.refreshRequests.count
            }
            #expect(fields["refresh_token"] == "refresh-\(index - 1)")
            if revokeGrant {
                return AuthReply(status: 400, json: ["error": "invalid_grant"])
            }
        }
        return AuthReply(json: [
            "access_token": "access-\(index)",
            "refresh_token": "refresh-\(index)",
            "expires_in": 600,
            "token_type": "Bearer",
        ])
    }

}

private func requestBody(_ request: URLRequest) -> Data {
    if let body = request.httpBody { return body }
    guard let stream = request.httpBodyStream else { return Data() }
    var body = Data()
    var buffer = [UInt8](repeating: 0, count: 4096)
    stream.open()
    defer { stream.close() }
    while stream.hasBytesAvailable {
        let count = stream.read(&buffer, maxLength: buffer.count)
        if count <= 0 { break }
        body.append(contentsOf: buffer.prefix(count))
    }
    return body
}

private final class AuthTestClock: @unchecked Sendable {
    private var value = Date(timeIntervalSince1970: 1_000)
    private let lock = NSLock()

    func now() -> Date { lock.withLock { value } }
    func advance(by seconds: TimeInterval) { lock.withLock { value += seconds } }
}

private final class AuthFlakyTokenStore: TokenStore, @unchecked Sendable {
    struct Failure: Error {}

    private let store = MemoryTokenStore()
    private let lock = NSLock()
    private var shouldFail = false

    func failNextSave() { lock.withLock { shouldFail = true } }
    func load(for serverURL: URL) -> Data? { store.load(for: serverURL) }
    func remove(for serverURL: URL) { store.remove(for: serverURL) }

    func save(_ data: Data, for serverURL: URL) throws {
        try lock.withLock {
            if shouldFail {
                shouldFail = false
                throw Failure()
            }
            store.save(data, for: serverURL)
        }
    }
}

private struct AuthReply {
    var status = 200
    var headers: [String: String] = ["Content-Type": "application/json"]
    var json: [String: Any]
    var data: Data? = nil
}

private final class AuthStubURLProtocol: URLProtocol, @unchecked Sendable {
    static let routes = Routes()

    override class func canInit(with request: URLRequest) -> Bool { true }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        guard let url = request.url, let host = url.host, let handler = Self.routes.handler(for: host) else {
            client?.urlProtocol(self, didFailWithError: URLError(.badURL))
            return
        }
        let reply = handler(request)
        do {
            let payload = try reply.data ?? JSONSerialization.data(withJSONObject: reply.json)
            guard let response = HTTPURLResponse(url: url, statusCode: reply.status, httpVersion: nil, headerFields: reply.headers) else {
                throw URLError(.badServerResponse)
            }
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: payload)
            client?.urlProtocolDidFinishLoading(self)
        } catch {
            client?.urlProtocol(self, didFailWithError: error)
        }
    }

    override func stopLoading() {}

    final class Routes: @unchecked Sendable {
        private let lock = NSLock()
        private var handlers: [String: @Sendable (URLRequest) -> AuthReply] = [:]

        func register(host: String, handler: @escaping @Sendable (URLRequest) -> AuthReply) {
            lock.withLock { handlers[host] = handler }
        }

        func unregister(host: String) {
            lock.withLock { handlers[host] = nil }
        }

        func handler(for host: String) -> (@Sendable (URLRequest) -> AuthReply)? {
            lock.withLock { handlers[host] }
        }
    }
}

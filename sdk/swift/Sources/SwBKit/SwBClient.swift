import CryptoKit
import Foundation
import MCP
import os

public actor SwBClient {
    public let serverURL: URL
    private let auth: SwBAuth
    private let ownerSessionCookie: String?
    private let ownerSessionConfiguration: URLSessionConfiguration
    private var pendingConnection: (id: UUID, task: Task<Connection, Error>)?

    private struct Connection {
        let client: MCP.Client
        let info: Initialize.Result
    }

    public init(
        serverURL: URL,
        tokenStore: any TokenStore = KeychainTokenStore(),
        ownerSessionCookie: String? = nil
    ) {
        self.serverURL = serverURL
        self.auth = SwBAuth(serverURL: serverURL, tokenStore: tokenStore)
        self.ownerSessionCookie = ownerSessionCookie
        self.ownerSessionConfiguration = Self.sessionConfiguration()
    }

    init(serverURL: URL, ownerSessionCookie: String, ownerSessionConfiguration: URLSessionConfiguration) {
        self.serverURL = serverURL
        self.auth = SwBAuth(serverURL: serverURL, tokenStore: MemoryTokenStore())
        self.ownerSessionCookie = ownerSessionCookie
        self.ownerSessionConfiguration = ownerSessionConfiguration
    }

    public func join(pairingCode: String) async throws {
        try await auth.join(pairingCode: pairingCode)
        await disconnect()
    }

    public func joinOAuth(
        _ configuration: SwBOAuthConfiguration,
        presenter: any SwBOAuthPresenter
    ) async throws {
        try await auth.joinOAuth(configuration, presenter: presenter)
        await disconnect()
    }

    public func disconnect() async {
        let pending = pendingConnection
        pendingConnection = nil
        if let pending, case .success(let connection) = await pending.task.result {
            await connection.client.disconnect()
        }
    }

    public func serverHealth() async throws -> SwBServerHealth {
        let root = try SwBAuthAddress.root(serverURL)
        let session = URLSession(configuration: Self.sessionConfiguration(), delegate: NoRedirect(), delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }
        let (data, response) = try await session.data(from: root.appending(path: "healthz"))
        guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode),
              let health = try? JSONDecoder().decode(SwBServerHealth.self, from: data)
        else { throw SwBClientError.invalidHealthResponse }
        return health
    }

    public func filesSettings() async throws -> SwBFilesSettings {
        let (data, _) = try await ownerRequest("api/settings/files")
        return try JSONDecoder().decode(SwBFilesSettings.self, from: data)
    }

    public func updateFilesSettings(_ update: SwBFilesSettingsUpdate) async throws -> SwBFilesSettings {
        let (data, _) = try await ownerRequest("api/settings/files", method: "POST", body: JSONEncoder().encode(update))
        return try JSONDecoder().decode(SwBFilesSettings.self, from: data)
    }

    public func files(conversation: String? = nil) async throws -> [SwBFile] {
        let query = conversation.map { [URLQueryItem(name: "conversation", value: $0)] } ?? []
        let (data, _) = try await ownerRequest("api/files", query: query)
        return try JSONDecoder().decode(FileListResult.self, from: data).files
    }

    public func fileContent(id: String) async throws -> SwBFileContent {
        let path = try Self.filePath(id)
        let (data, response) = try await ownerRequest("\(path)/content")
        guard let sha256 = response.value(forHTTPHeaderField: "X-SwB-SHA256"),
              sha256.range(of: #"\A[0-9a-fA-F]{64}\z"#, options: .regularExpression) != nil
        else { throw SwBClientError.invalidFileDigest }
        let actual = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        guard actual == sha256.lowercased() else { throw SwBClientError.fileDigestMismatch }
        return SwBFileContent(data: data, sha256: sha256)
    }

    public func deleteFile(id: String) async throws {
        let path = try Self.filePath(id)
        let (_, response) = try await ownerRequest(path, method: "DELETE")
        guard response.statusCode == 204 else { throw SwBClientError.invalidOwnerResponse }
    }

    public func capabilities() async throws -> SwBCapabilities {
        let connection = try await connection()
        var names = Set<String>()
        if connection.info.capabilities.tools != nil {
            var cursor: String?
            var visited = Set<String>()
            repeat {
                let page = try await connection.client.listTools(cursor: cursor)
                names.formUnion(page.tools.map(\.name))
                cursor = page.nextCursor
            } while cursor.map({ visited.insert($0).inserted }) ?? false
        }
        return SwBCapabilities(
            serverName: connection.info.serverInfo.name,
            serverVersion: connection.info.serverInfo.version,
            protocolVersion: connection.info.protocolVersion,
            toolNames: names,
            resourceSubscriptions: connection.info.capabilities.resources?.subscribe == true,
            eventNames: Set(try await events().map(\.name))
        )
    }

    public func send(
        to agent: String,
        body: String,
        project: String? = nil,
        title: String? = nil,
        memory: String? = nil
    ) async throws -> SwBSendReceipt {
        try await tool("send", [
            "to": .string(try Self.mailboxAddress(agent)), "task": .string(body),
            "project": project.map(Value.string), "title": title.map(Value.string),
            "memory": memory.map(Value.string),
        ])
    }

    public func inbox(
        sinceCursor: Int? = nil,
        conversation: String? = nil,
        limit: Int = 50,
        project: String? = nil,
        peek: Bool = false
    ) async throws -> SwBInbox {
        guard (1...50).contains(limit) else { throw SwBClientError.invalidLimit }
        return try await tool("inbox", [
            "since_cursor": sinceCursor.map(Value.int), "conversation": conversation.map(Value.string),
            "limit": .int(limit), "project": project.map(Value.string), "peek": .bool(peek),
        ])
    }

    public func acknowledgeInbox(cursor: Int) async throws -> Int {
        let result: CursorResult = try await tool("inbox_ack", ["cursor": .int(cursor)])
        return result.cursor
    }

    public func reply(
        conversation: String,
        body: String,
        final: Bool = true,
        memory: String? = nil
    ) async throws -> SwBSendReceipt {
        try await tool("reply", [
            "conversation": .string(conversation), "text": .string(body), "final": .bool(final),
            "memory": memory.map(Value.string),
        ])
    }

    public func getMessage(id: String) async throws -> SwBMessage {
        try await tool("get_message", ["message_id": .string(id)])
    }

    public func wait(
        conversation: String? = nil,
        timeout: TimeInterval? = nil,
        project: String? = nil
    ) async throws -> SwBInbox {
        if let timeout, !timeout.isFinite || timeout < 0 { throw SwBClientError.invalidWaitTimeout }
        return try await tool("wait", [
            "conversation": conversation.map(Value.string), "timeout_s": timeout.map(Value.double),
            "project": project.map(Value.string),
        ])
    }

    public func readMemory(
        id: String? = nil,
        scope: String? = nil,
        namespace: String? = nil,
        key: String? = nil,
        path: String? = nil
    ) async throws -> SwBMemory {
        try await tool("memory_read", [
            "id": id.map(Value.string), "scope": scope.map(Value.string),
            "namespace": namespace.map(Value.string), "key": key.map(Value.string),
            "path": path.map(Value.string),
        ])
    }

    public func writeMemory(
        scope: String,
        namespace: String,
        title: String,
        body: String,
        key: String? = nil,
        tags: [String]? = nil,
        id: String? = nil,
        mode: SwBMemoryMode = .replace,
        project: String? = nil,
        confirmGeneral: Bool = false
    ) async throws -> SwBMemory {
        try await tool("memory_write", [
            "scope": .string(scope), "namespace": .string(namespace), "title": .string(title),
            "body": .string(body), "key": key.map(Value.string), "tags": tags.map { .array($0.map(Value.string)) },
            "id": id.map(Value.string), "mode": .string(mode.rawValue), "project": project.map(Value.string),
            "confirm_general": .bool(confirmGeneral),
        ])
    }

    public func memoryLevel(
        agent: String? = nil,
        recall: SwBMemoryRecall? = nil,
        save: SwBMemorySave? = nil
    ) async throws -> SwBMemoryLevel {
        try await tool("memory_level", [
            "agent": agent.map(Value.string), "recall": recall.map { .string($0.rawValue) },
            "save": save.map { .string($0.rawValue) },
        ])
    }

    public func events() async throws -> [SwBEventDescriptor] {
        do {
            var events = [SwBEventDescriptor]()
            var cursor: String?
            var visited = Set<String>()
            repeat {
                let page = try await request(ListEvents.request(.init(cursor: cursor)))
                events.append(contentsOf: page.events)
                cursor = page.nextCursor
            } while cursor.map({ visited.insert($0).inserted }) ?? false
            return events
        } catch let error as MCPError where error.code == -32601 || error.code == -32026 {
            return []
        }
    }

    public func subscribeToMessages(
        mailboxID: String,
        callbackURL: URL,
        secret: String,
        cursor: String? = nil,
        ttlMilliseconds: Int? = nil
    ) async throws -> SwBEventSubscription {
        guard try await events().contains(where: {
            $0.name == SwBEventDescriptor.messageCreated && $0.delivery.contains("webhook")
        }) else { throw SwBClientError.unsupportedFeature("MCP Events") }
        return try await request(SubscribeEvents.request(.init(
            name: SwBEventDescriptor.messageCreated,
            arguments: ["mailbox_id": mailboxID],
            delivery: .init(mode: "webhook", url: callbackURL, secret: secret),
            cursor: cursor,
            ttlMs: ttlMilliseconds
        )))
    }

    public func unsubscribeFromMessages(id: String) async throws {
        _ = try await request(UnsubscribeEvents.request(.init(id: id)))
    }

    public nonisolated func messages(
        eventMessageIDs: AsyncStream<String>? = nil,
        onError: @escaping @Sendable (any Error) -> Void = { _ in }
    ) -> AsyncStream<SwBMessage> {
        AsyncStream { continuation in
            let worker = Task {
                var seen = RecentMessageIDs()
                defer { continuation.finish() }
                if let eventMessageIDs {
                    do {
                        let capabilities = try await capabilities()
                        if capabilities.supportsEvents && capabilities.supportsGetMessage {
                            for await id in eventMessageIDs {
                                try Task.checkCancellation()
                                if !seen.contains(id) {
                                    let message = try await getMessage(id: id)
                                    if seen.insert(message.id) { continuation.yield(message) }
                                }
                            }
                        }
                    } catch is CancellationError {
                        return
                    } catch {
                        if !Task.isCancelled { onError(error) }
                    }
                }
                do {
                    while !Task.isCancelled {
                        let started = ContinuousClock.now
                        let result = try await wait(timeout: 20)
                        for message in result.items where seen.insert(message.id) {
                            continuation.yield(message)
                        }
                        if result.items.isEmpty, started.duration(to: .now) < .milliseconds(250) {
                            try await Task.sleep(for: .milliseconds(250))
                        }
                    }
                } catch is CancellationError {
                } catch {
                    if !Task.isCancelled { onError(error) }
                }
            }
            continuation.onTermination = { _ in worker.cancel() }
        }
    }

    private func connection() async throws -> Connection {
        try Task.checkCancellation()
        let root = try SwBAuthAddress.root(serverURL)
        _ = try await auth.accessToken()
        if let pendingConnection { return try await pendingConnection.task.value }
        let endpoint = root.appending(path: "mcp")
        let auth = self.auth
        let task = Task {
            let client = MCP.Client(name: "SwBKit", version: "0.1.0")
            let configuration = Self.sessionConfiguration()
            configuration.timeoutIntervalForRequest = 240
            let transport = HTTPClientTransport(
                endpoint: endpoint,
                configuration: configuration,
                streaming: false,
                authorizer: SwBMCPAuthorizer(auth: auth)
            )
            do {
                return Connection(client: client, info: try await client.connect(transport: transport))
            } catch {
                await client.disconnect()
                throw error
            }
        }
        let id = UUID()
        pendingConnection = (id, task)
        do {
            return try await task.value
        } catch {
            if pendingConnection?.id == id { pendingConnection = nil }
            throw error
        }
    }

    private func request<M: MCP.Method>(_ request: Request<M>) async throws -> M.Result {
        let client = try await connection().client
        try Task.checkCancellation()
        let context = try await client.send(request)
        return try await withTaskCancellationHandler {
            try await context.value
        } onCancel: {
            Task { try? await client.cancelRequest(context.requestID) }
        }
    }

    private func tool<T: Decodable>(_ name: String, _ arguments: [String: Value?]) async throws -> T {
        let result = try await request(CallTool.request(.init(name: name, arguments: arguments.compactMapValues { $0 })))
        return try Self.decodeToolResult(name, result)
    }

    static func decodeToolResult<T: Decodable>(_ name: String, _ result: CallTool.Result) throws -> T {
        let text = result.content.compactMap { part -> String? in
            guard case .text(let text, _, _) = part else { return nil }
            return text
        }.first
        if result.isError == true {
            throw SwBClientError.toolFailed(tool: name, message: text ?? "The server refused this call.")
        }
        let data = try result.structuredContent.map { try JSONEncoder().encode($0) } ?? text.map { Data($0.utf8) }
        guard let data, let value = try? JSONDecoder().decode(T.self, from: data) else {
            throw SwBClientError.invalidToolResult(name)
        }
        return value
    }

    static func mailboxAddress(_ agent: String) throws -> String {
        let value = agent.lowercased()
        let slug = value.hasPrefix("agent:") ? String(value.dropFirst("agent:".count)) : value
        guard slug.range(of: #"\A[a-z0-9][a-z0-9-]{0,39}\z"#, options: .regularExpression) != nil else {
            throw SwBClientError.invalidAgent
        }
        return "agent:\(slug)"
    }

    private static func filePath(_ id: String) throws -> String {
        guard id.range(of: #"\A[A-Za-z0-9_-]+\z"#, options: .regularExpression) != nil else {
            throw SwBClientError.invalidFileID
        }
        return "api/files/\(id)"
    }

    private func ownerRequest(
        _ path: String, method: String = "GET", query: [URLQueryItem] = [], body: Data? = nil
    ) async throws -> (Data, HTTPURLResponse) {
        let root = try SwBAuthAddress.root(serverURL)
        guard root.scheme == "https" else { throw SwBAuthError.invalidServerURL }
        guard let ownerSessionCookie,
              ownerSessionCookie.range(of: #"\A[A-Za-z0-9_-]+\z"#, options: .regularExpression) != nil
        else { throw SwBClientError.ownerSessionRequired }
        let session = URLSession(configuration: ownerSessionConfiguration, delegate: NoRedirect(), delegateQueue: nil)
        defer { session.finishTasksAndInvalidate() }

        let endpoint = root.appending(path: path)
        var request = URLRequest(url: query.isEmpty ? endpoint : endpoint.appending(queryItems: query))
        let cookie = "__Host-swb_session=\(ownerSessionCookie)"
        request.httpMethod = method
        request.setValue(cookie, forHTTPHeaderField: "Cookie")
        if method != "GET" {
            var sessionRequest = URLRequest(url: root.appending(path: "auth/session"))
            sessionRequest.setValue(cookie, forHTTPHeaderField: "Cookie")
            let (data, _) = try await Self.ownerResponse(session, sessionRequest)
            let state = try JSONDecoder().decode(OwnerSessionResult.self, from: data)
            guard state.signedIn, let csrf = state.csrf, !csrf.isEmpty else {
                throw SwBClientError.ownerSessionRequired
            }
            request.setValue(csrf, forHTTPHeaderField: "X-CSRF-Token")
        }
        if let body {
            request.httpBody = body
            request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        return try await Self.ownerResponse(session, request)
    }

    private static func ownerResponse(
        _ session: URLSession, _ request: URLRequest
    ) async throws -> (Data, HTTPURLResponse) {
        let (data, response) = try await session.data(for: request)
        guard let http = response as? HTTPURLResponse else { throw SwBClientError.invalidOwnerResponse }
        guard (200..<300).contains(http.statusCode) else { throw SwBClientError.ownerHTTPStatus(http.statusCode) }
        return (data, http)
    }

    private static func sessionConfiguration() -> URLSessionConfiguration {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.httpShouldSetCookies = false
        configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil
        configuration.urlCache = nil
        return configuration
    }
}

private final class SwBMCPAuthorizer: HTTPClientAuthorizer {
    let maxAuthorizationAttempts = 1
    private let auth: SwBAuth
    private let token = OSAllocatedUnfairLock<String?>(initialState: nil)

    init(auth: SwBAuth) { self.auth = auth }

    func validateEndpointSecurity(for endpoint: URL) throws { _ = try SwBAuthAddress.root(endpoint) }

    func authorizationHeader(for endpoint: URL) -> String? {
        token.withLock { $0.map { "Bearer \($0)" } }
    }

    func prepareAuthorization(for endpoint: URL, session: URLSession) async throws {
        do {
            let current = try await auth.accessToken()
            token.withLock { $0 = current }
        } catch {
            token.withLock { $0 = nil }
            throw error
        }
    }

    func handleChallenge(
        statusCode: Int, headers: [String: String], endpoint: URL, operationKey: String?, session: URLSession
    ) async throws -> Bool {
        guard statusCode == 401, let rejected = token.withLock({ $0 }),
              let replacement = try await auth.refreshAfterUnauthorized(rejected)
        else { return false }
        token.withLock { $0 = replacement }
        return true
    }
}

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(
        _ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
        newRequest request: URLRequest, completionHandler: @escaping @Sendable (URLRequest?) -> Void
    ) {
        completionHandler(nil)
    }
}

private struct CursorResult: Decodable {
    let cursor: Int
}

private struct FileListResult: Decodable {
    let files: [SwBFile]
}

private struct OwnerSessionResult: Decodable {
    let signedIn: Bool
    let csrf: String?

    private enum CodingKeys: String, CodingKey {
        case signedIn = "signed_in"
        case csrf
    }
}

private enum ListEvents: MCP.Method {
    static let name = "events/list"
    struct Parameters: Codable, Hashable, Sendable { let cursor: String? }
    struct Result: Codable, Hashable, Sendable {
        let events: [SwBEventDescriptor]
        let nextCursor: String?
    }
}

private enum SubscribeEvents: MCP.Method {
    static let name = "events/subscribe"
    struct Parameters: Codable, Hashable, Sendable {
        struct Delivery: Codable, Hashable, Sendable {
            let mode: String
            let url: URL
            let secret: String
        }
        let name: String
        let arguments: [String: String]
        let delivery: Delivery
        let cursor: String?
        let ttlMs: Int?
    }
    typealias Result = SwBEventSubscription
}

private enum UnsubscribeEvents: MCP.Method {
    static let name = "events/unsubscribe"
    struct Parameters: Codable, Hashable, Sendable { let id: String }
}

private struct RecentMessageIDs {
    private var ids = Set<String>()
    private var ring = [String]()
    private var next = 0

    func contains(_ id: String) -> Bool { ids.contains(id) }

    mutating func insert(_ id: String) -> Bool {
        guard ids.insert(id).inserted else { return false }
        if ring.count < 256 {
            ring.append(id)
        } else {
            ids.remove(ring[next])
            ring[next] = id
            next = (next + 1) % ring.count
        }
        return true
    }
}

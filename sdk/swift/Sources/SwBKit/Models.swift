import Foundation

public struct SwBMessage: Decodable, Sendable, Equatable, Identifiable {
    public struct Sender: Decodable, Sendable, Equatable {
        public let kind: String?
        public let agent: String?
        public let label: String?
        public let auth: String?
        public let clientID: String?
        public let origin: String?
        public let trust: String?
        public let block: String?
        public let space: String?

        private enum CodingKeys: String, CodingKey {
            case kind, agent, label, auth, origin, trust, block, space
            case clientID = "client_id"
        }
    }

    public let id: String
    public let cursor: Int
    public let handle: String
    public let owner: String
    public let destination: String
    public let kind: String
    public let at: String
    public let subject: String?
    public let text: String?
    public let trust: String?
    public let sender: Sender?
    public let project: String?
    public let inReplyTo: String?
    public let final: Bool?
    public let memory: SwBMemoryContext?
    public var body: String? { text }

    private enum CodingKeys: String, CodingKey {
        case cursor, handle, owner, destination, kind, at, subject, text, trust, project, final, memory
        case id = "message_id"
        case sender = "from"
        case inReplyTo = "in_reply_to"
    }
}

public struct SwBConversation: Decodable, Sendable, Equatable {
    public let handle: String
    public let conversation: String
    public let block: String
    public let target: String?
    public let threadID: String
    public let status: String
    public let title: String

    private enum CodingKeys: String, CodingKey {
        case handle, conversation, block, target, status, title
        case threadID = "thread_id"
    }
}

public struct SwBInbox: Decodable, Sendable, Equatable {
    public let items: [SwBMessage]
    public let cursor: Int
    public let open: [SwBConversation]?
    public let timedOut: Bool?
    public let handleStatus: String?
    public let next: String?
    public let memory: SwBMemoryContext?

    private enum CodingKeys: String, CodingKey {
        case items, cursor, open, next, memory
        case timedOut = "timed_out"
        case handleStatus = "handle_status"
    }
}

public struct SwBSendReceipt: Decodable, Sendable, Equatable {
    public let to: String?
    public let handle: String?
    public let conversation: String?
    public let delivered: Bool?
    public let mailbox: Bool?
    public let project: String?
    public let status: String?
    public let inReplyTo: String?
    public let final: Bool?
    public let waitingForConnection: Bool?
    public let note: String?
    public let memorySaved: SwBMemoryReference?

    private enum CodingKeys: String, CodingKey {
        case to, handle, conversation, delivered, mailbox, project, status, final, note
        case inReplyTo = "in_reply_to"
        case waitingForConnection = "waiting_for_connection"
        case memorySaved = "memory_saved"
    }
}

public struct SwBMemoryReference: Decodable, Sendable, Equatable {
    public let id: String
    public let scope: String?
}

public struct SwBMemoryDigestItem: Decodable, Sendable, Equatable, Identifiable {
    public let id: String
    public let scope: String?
    public let title: String?
    public let snippet: String?
    public let updatedAt: String?

    private enum CodingKeys: String, CodingKey {
        case id, scope, title, snippet
        case updatedAt = "updated_at"
    }
}

public struct SwBMemoryContext: Decodable, Sendable, Equatable {
    public let recall: String?
    public let save: String?
    public let digest: [SwBMemoryDigestItem]?
    public let next: String?
}

public enum SwBMemoryRecall: String, Sendable {
    case always
    case proactive
    case lazy
}

public enum SwBMemorySave: String, Sendable {
    case proactive
    case onRequest = "on-request"
    case off
}

public struct SwBMemoryLevel: Decodable, Sendable, Equatable {
    public let agent: String
    public let recall: String
    public let save: String
}

public struct SwBMemory: Decodable, Sendable, Equatable, Identifiable {
    public struct Revision: Decodable, Sendable, Equatable {
        public let rev: Int
        public let at: String
        public let source: String
        public let action: String
    }

    public let id: String
    public let path: String
    public let scope: String?
    public let namespace: String?
    public let key: String?
    public let title: String?
    public let body: String?
    public let tags: [String]?
    public let source: String?
    public let updatedAt: String?
    public let contentTrust: String?
    public let action: String?
    public let history: [Revision]?

    private enum CodingKeys: String, CodingKey {
        case id, path, scope, namespace, key, title, body, tags, source, action, history
        case updatedAt = "updated_at"
        case contentTrust = "content_trust"
    }
}

public enum SwBMemoryMode: String, Sendable {
    case replace
    case append
}

public struct SwBServerHealth: Decodable, Sendable, Equatable {
    public let status: String
    public let version: String
}

public struct SwBFilesSettings: Decodable, Sendable, Equatable {
    public let maxBundleBytes: Int
    public let maxFileBytes: Int
    public let maxFiles: Int
    public let retentionDays: Int
    public let urlTTLSeconds: Int

    private enum CodingKeys: String, CodingKey {
        case maxBundleBytes = "max_bundle_bytes"
        case maxFileBytes = "max_file_bytes"
        case maxFiles = "max_files"
        case retentionDays = "retention_days"
        case urlTTLSeconds = "url_ttl_seconds"
    }
}

public struct SwBFilesSettingsUpdate: Encodable, Sendable, Equatable {
    public let maxBundleBytes: Int?
    public let maxFileBytes: Int?
    public let maxFiles: Int?
    public let retentionDays: Int?
    public let urlTTLSeconds: Int?

    public init(
        maxBundleBytes: Int? = nil,
        maxFileBytes: Int? = nil,
        maxFiles: Int? = nil,
        retentionDays: Int? = nil,
        urlTTLSeconds: Int? = nil
    ) {
        self.maxBundleBytes = maxBundleBytes
        self.maxFileBytes = maxFileBytes
        self.maxFiles = maxFiles
        self.retentionDays = retentionDays
        self.urlTTLSeconds = urlTTLSeconds
    }

    private enum CodingKeys: String, CodingKey {
        case maxBundleBytes = "max_bundle_bytes"
        case maxFileBytes = "max_file_bytes"
        case maxFiles = "max_files"
        case retentionDays = "retention_days"
        case urlTTLSeconds = "url_ttl_seconds"
    }
}

public struct SwBFile: Decodable, Sendable, Equatable, Identifiable {
    public let id: String
    public let name: String
    public let path: String?
    public let size: Int
    public let sha256: String
    public let mediaType: String?
    public let conversation: String?
    public let uploader: String
    public let trust: String?
    public let createdAt: String
    public let expiresAt: String

    private enum CodingKeys: String, CodingKey {
        case id, name, path, size, sha256, conversation, uploader, trust
        case mediaType = "media_type"
        case createdAt = "created_at"
        case expiresAt = "expires_at"
    }
}

public struct SwBFileContent: Sendable, Equatable {
    public let data: Data
    public let sha256: String
}

public struct SwBCapabilities: Sendable, Equatable {
    public let serverName: String
    public let serverVersion: String
    public let protocolVersion: String
    public let toolNames: Set<String>
    public let resourceSubscriptions: Bool
    public let eventNames: Set<String>

    public var supportsEvents: Bool { eventNames.contains(SwBEventDescriptor.messageCreated) }
    public var supportsWait: Bool { toolNames.contains("wait") }
    public var supportsGetMessage: Bool { toolNames.contains("get_message") }
    public var supportsMemoryRead: Bool { toolNames.contains("memory_read") }
    public var supportsMemoryWrite: Bool { toolNames.contains("memory_write") }
}

public struct SwBEventDescriptor: Codable, Sendable, Hashable {
    public static let messageCreated = "switchboard.message.created"

    public let name: String
    public let description: String?
    public let delivery: [String]
}

public struct SwBEventSubscription: Codable, Sendable, Hashable, Identifiable {
    public struct DeliveryStatus: Codable, Sendable, Hashable {
        public let active: Bool
        public let lastDeliveryAt: String?
        public let lastError: String?
        public let failedSince: String?
    }

    public let id: String
    public let refreshBefore: String
    public let cursor: String?
    public let truncated: Bool
    public let deliveryStatus: DeliveryStatus?
}

public struct SwBMessageEvent: Decodable, Sendable, Equatable {
    public struct Payload: Decodable, Sendable, Equatable {
        public let mailboxID: String
        public let messageID: String
        public let conversation: String
        public let kind: String

        private enum CodingKeys: String, CodingKey {
            case mailboxID = "mailbox_id"
            case messageID = "message_id"
            case conversation, kind
        }
    }

    public let eventID: String
    public let name: String
    public let timestamp: String
    public let cursor: String
    public let data: Payload

    private enum CodingKeys: String, CodingKey {
        case eventID = "eventId"
        case name, timestamp, cursor, data
    }
}

public enum SwBClientError: LocalizedError, Equatable, Sendable {
    case invalidAgent
    case invalidLimit
    case invalidWaitTimeout
    case unsupportedFeature(String)
    case toolFailed(tool: String, message: String)
    case invalidToolResult(String)
    case invalidHealthResponse
    case ownerSessionRequired
    case invalidOwnerResponse
    case ownerHTTPStatus(Int)
    case invalidFileID
    case invalidFileDigest
    case fileDigestMismatch

    public var errorDescription: String? {
        switch self {
        case .invalidAgent: "Use an SwB agent name."
        case .invalidLimit: "Use an inbox limit from 1 to 50."
        case .invalidWaitTimeout: "Use a finite, nonnegative wait timeout."
        case .unsupportedFeature(let name): "This SwB connection does not offer \(name)."
        case .toolFailed(let tool, let message): "\(tool): \(message)"
        case .invalidToolResult(let tool): "SwB returned an invalid result for \(tool)."
        case .invalidHealthResponse: "SwB returned an invalid health response."
        case .ownerSessionRequired: "Use an active SwB owner session."
        case .invalidOwnerResponse: "SwB returned an invalid owner response."
        case .ownerHTTPStatus(let status): "The SwB owner request returned HTTP \(status)."
        case .invalidFileID: "Use a file ID from SwB."
        case .invalidFileDigest: "SwB returned an invalid file hash."
        case .fileDigestMismatch: "The file differs from its SwB hash."
        }
    }
}

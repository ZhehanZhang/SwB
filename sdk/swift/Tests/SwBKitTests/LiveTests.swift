import Foundation
import XCTest
import SwBKit

final class LiveTests: XCTestCase {
    private struct Fixture: Decodable {
        let serverURL: URL
        let senderCode: String
        let recipientCode: String
        let recipient: String
        let callbackURL: URL
        let secret: String
    }

    private struct Delivery: Decodable {
        let headers: [String: String]
        let body: Data
    }

    private struct Challenge: Decodable {
        let type: String
        let challenge: String
    }

    func testPairedAgentsExchangeMessagesAndReceiveSignedWebhook() async throws {
        guard let path = ProcessInfo.processInfo.environment["SWB_LIVE_FIXTURE"] else {
            throw XCTSkip("Run the checkout integration harness to start SwB.")
        }
        let fixtureURL = URL(fileURLWithPath: path)
        let directory = fixtureURL.deletingLastPathComponent()
        let decoder = JSONDecoder()
        let fixture = try decoder.decode(Fixture.self, from: Data(contentsOf: fixtureURL))
        let sender = SwBClient(serverURL: fixture.serverURL, tokenStore: MemoryTokenStore())
        let recipient = SwBClient(serverURL: fixture.serverURL, tokenStore: MemoryTokenStore())
        let health = try await sender.serverHealth()
        XCTAssertEqual(health.status, "ok")
        XCTAssertFalse(health.version.isEmpty)
        try await sender.join(pairingCode: fixture.senderCode)
        try await recipient.join(pairingCode: fixture.recipientCode)

        let capabilities = try await recipient.capabilities()
        XCTAssertTrue(capabilities.supportsEvents)
        XCTAssertTrue(capabilities.supportsWait)
        XCTAssertTrue(capabilities.supportsGetMessage)
        XCTAssertTrue(capabilities.supportsMemoryRead)
        XCTAssertTrue(capabilities.supportsMemoryWrite)
        XCTAssertTrue(["send", "reply", "inbox"].allSatisfy { capabilities.toolNames.contains($0) })
        XCTAssertFalse(capabilities.toolNames.contains("login_link"))

        let descriptors = try await recipient.events()
        XCTAssertTrue(descriptors.contains { $0.name == "switchboard.message.created" })
        let subscription = try await recipient.subscribeToMessages(
            mailboxID: fixture.recipient, callbackURL: fixture.callbackURL, secret: fixture.secret
        )
        let verifier = try WebhookVerifier(secret: fixture.secret)
        let challenge = try await delivery("challenge", in: directory)
        let verifiedChallenge = try verifier.verify(body: challenge.body, headers: challenge.headers)
        XCTAssertTrue(verifiedChallenge.id.hasPrefix("msg_verification_"))
        XCTAssertEqual(challenge.headers["x-mcp-subscription-id"], subscription.id)
        let challengeBody = try decoder.decode(Challenge.self, from: challenge.body)
        XCTAssertEqual(challengeBody.type, "verification")
        XCTAssertFalse(challengeBody.challenge.isEmpty)

        let text = "Swift SDK live message café ☕"
        let receipt = try await sender.send(to: "agent:\(fixture.recipient)", body: text)
        XCTAssertEqual(receipt.delivered, true)
        let webhook = try await delivery("event", in: directory)
        let verified = try verifier.verify(body: webhook.body, headers: webhook.headers)
        let event = try decoder.decode(SwBMessageEvent.self, from: webhook.body)
        XCTAssertEqual(webhook.headers["x-mcp-subscription-id"], subscription.id)
        XCTAssertEqual(verified.id, event.eventID)
        XCTAssertEqual(event.name, "switchboard.message.created")
        XCTAssertEqual(event.data.mailboxID, fixture.recipient)
        XCTAssertEqual(event.data.conversation, receipt.handle)
        XCTAssertEqual(event.cursor, event.data.messageID)

        let inbox = try await recipient.inbox()
        let message = try XCTUnwrap(inbox.items.first { $0.id == event.data.messageID })
        XCTAssertTrue(message.body?.contains(text) == true)
        let fetched = try await recipient.getMessage(id: event.data.messageID)
        XCTAssertNotNil(fetched.memory?.next)
        XCTAssertEqual(fetched.id, message.id)
        XCTAssertEqual(fetched.body, message.body)
        XCTAssertEqual(fetched.handle, message.handle)
        let (eventIDs, feed) = AsyncStream<String>.makeStream()
        feed.yield(event.data.messageID)
        defer { feed.finish() }
        let streamedMessage = try await firstMessage(in: recipient.messages(eventMessageIDs: eventIDs))
        XCTAssertEqual(streamedMessage.id, message.id)
        XCTAssertEqual(streamedMessage.body, message.body)

        let outstanding = try await sender.wait(conversation: event.data.conversation, timeout: 0)
        XCTAssertTrue(outstanding.items.isEmpty)
        XCTAssertEqual(outstanding.timedOut, true)
        let replyBody = "Swift SDK live reply"
        _ = try await recipient.reply(conversation: event.data.conversation, body: replyBody)
        let polledReply = try await firstMessage(in: sender.messages())
        XCTAssertEqual(polledReply.inReplyTo, event.data.conversation)
        XCTAssertTrue(polledReply.body?.contains(replyBody) == true)

        let memoryText = "Swift SDK live memory café ☕"
        let scope = "agent:\(fixture.recipient)"
        let saved = try await recipient.writeMemory(
            scope: scope, namespace: "notes", title: "Swift SDK live test", body: memoryText, key: "swift-live"
        )
        let memory = try await recipient.readMemory(scope: scope, namespace: "notes", key: "swift-live")
        XCTAssertEqual(memory.id, saved.id)
        XCTAssertTrue(memory.body?.contains(memoryText) == true)
        await sender.disconnect()
        await recipient.disconnect()
    }

    private func firstMessage(in stream: AsyncStream<SwBMessage>) async throws -> SwBMessage {
        try await withThrowingTaskGroup(of: SwBMessage.self) { group in
            group.addTask {
                var iterator = stream.makeAsyncIterator()
                guard let message = await iterator.next() else { throw StreamFailure.closed }
                return message
            }
            group.addTask {
                try await Task.sleep(for: .seconds(5))
                throw StreamFailure.timedOut
            }
            defer { group.cancelAll() }
            guard let message = try await group.next() else { throw StreamFailure.closed }
            return message
        }
    }

    private enum StreamFailure: Error {
        case closed
        case timedOut
    }

    private func delivery(_ name: String, in directory: URL) async throws -> Delivery {
        let file = directory.appendingPathComponent("\(name).json")
        let clock = ContinuousClock()
        let deadline = clock.now.advanced(by: .seconds(10))
        while clock.now < deadline {
            if FileManager.default.fileExists(atPath: file.path) {
                return try JSONDecoder().decode(Delivery.self, from: Data(contentsOf: file))
            }
            try await Task.sleep(for: .milliseconds(50))
        }
        throw DeliveryTimeout(name: name)
    }

    private struct DeliveryTimeout: Error {
        let name: String
    }
}

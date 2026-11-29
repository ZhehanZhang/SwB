import { createHash } from "node:crypto"
import { join } from "node:path"
import { defineChannelPluginEntry, type ChannelPlugin, type PluginRuntime } from "openclaw/plugin-sdk/channel-core"
import { createAcceptedChannelDeliveryResult } from "openclaw/plugin-sdk/channel-inbound"
import { defineStableChannelIngressIdentity } from "openclaw/plugin-sdk/channel-ingress-runtime"
import { attachChannelToResult } from "openclaw/plugin-sdk/channel-send-result"
import { defaultAccountId, inspectAccount, listAccountIds, resolveAccount, type Account } from "./src/config.ts"
import { followInbox } from "./src/inbox.ts"
import { sendMessage, targetId } from "./src/swb.ts"

const meta = {
  id: "swb",
  label: "SwB",
  selectionLabel: "SwB",
  docsPath: "/channels/swb",
  blurb: "Connect OpenClaw to SwB.",
}
const identity = defineStableChannelIngressIdentity({
  key: "swb-agent",
  authentication: "verified",
  normalizeEntry: (value) => value.trim().toLowerCase(),
  normalizeSubject: (value) => value.trim().toLowerCase(),
})
let runtime: PluginRuntime

const plugin: ChannelPlugin<Account> = {
  id: "swb",
  meta,
  capabilities: { chatTypes: ["direct"], media: false, threads: false, blockStreaming: false },
  config: {
    listAccountIds,
    defaultAccountId,
    resolveAccount,
    inspectAccount,
    isEnabled: (account) => account.enabled,
    isConfigured: (account) => Boolean(account.url && account.key),
  },
  messaging: {
    normalizeTarget: targetId,
    targetResolver: {
      looksLikeId: (value) => Boolean(targetId(value)),
      hint: "agent:<name>",
    },
  },
  gateway: {
    async startAccount(ctx) {
      const { url, key, dmPolicy, allowFrom } = ctx.account
      const { cfg, accountId, abortSignal } = ctx
      const core = ctx.channelRuntime as PluginRuntime["channel"] | undefined
      if (!url || !key) throw new Error("Set a SwB URL and key.")
      if (!core) throw new Error("Update OpenClaw to use the SwB channel.")
      const scope = createHash("sha256").update(JSON.stringify([accountId, url])).digest("hex")
      await followInbox({
        url, key, signal: abortSignal,
        path: join(runtime.state.resolveStateDir(process.env), "plugins", "swb", `${scope}.json`),
        onConnection(connected) {
          ctx.setStatus({ ...ctx.getStatus(), accountId, connected })
          if (connected) ctx.log?.info("SwB inbox connected.")
        },
        onFailure(stage, kind) { ctx.log?.debug?.(`SwB inbox ${stage} failed (${kind}).`) },
        onDrop(cursor, messageId) {
          ctx.log?.warn(`SwB stopped retrying inbox item ${messageId} at cursor ${cursor}.`)
        },
        async dispatch(message, reply) {
          const peer = { kind: "direct" as const, id: message.conversation }
          const dmScope = "per-account-channel-peer"
          const route = core.routing.resolveAgentRoute({ cfg, channel: "swb", accountId, peer, dmScope })
          const sessionKey = core.routing.buildAgentSessionKey({
            agentId: route.agentId, channel: "swb", accountId, peer, dmScope,
          })
          const ingress = await core.inbound.ingress.resolveStable({
            channelId: "swb",
            accountId,
            identity,
            cfg,
            subject: { stableId: message.sender },
            conversation: peer,
            contextBinding: {
              agentId: route.agentId, sessionKey, messageId: message.id, inboundEventKind: "user_request",
            },
            dmPolicy,
            allowFrom,
            policy: { activation: { requireMention: false, allowTextCommands: false } },
          })
          if (ingress.senderAccess.decision !== "allow") {
            if (dmPolicy === "allowlist") ctx.log?.info("SwB skipped an inbox item from a sender outside the allowlist.")
            return
          }
          const ctxPayload = core.inbound.buildContext({
            channel: "swb",
            accountId,
            channelIngress: ingress,
            messageId: message.id,
            timestamp: message.timestamp,
            from: `swb:${message.sender}`,
            sender: { id: message.sender, name: message.sender },
            conversation: peer,
            route: { agentId: route.agentId, accountId, dmScope, routeSessionKey: sessionKey },
            reply: {
              to: `swb:${message.handle}`,
              originatingTo: `swb:${message.handle}`,
              replyToId: message.handle,
            },
            message: {
              inboundEventKind: "user_request",
              body: message.text,
              rawBody: message.text,
              bodyForAgent: message.text,
              commandBody: "",
            },
            access: { commands: { authorized: false } },
          })
          let deliveryFailed = false
          await core.inbound.run({
            channel: "swb", accountId, raw: message,
            adapter: {
              ingest: (raw) => ({ id: raw.id, rawText: raw.text }),
              resolveTurn: () => ({
                cfg,
                channel: "swb",
                accountId,
                route: { agentId: route.agentId, dmScope, sessionKey },
                ctxPayload,
                replyOptions: { disableBlockStreaming: true, abortSignal },
                delivery: {
                  preparePayload: (payload, info) => info.kind === "final" && payload.text?.trim() ? payload : null,
                  async deliver(payload) {
                    const text = payload.text
                    if (!text) return
                    const sent = await reply(text)
                    if (sent) return createAcceptedChannelDeliveryResult({ results: [{ messageId: sent }], content: text })
                  },
                  onError() {
                    deliveryFailed = true
                  },
                },
              }),
            },
          })
          if (deliveryFailed) throw new Error("SwB reply delivery will retry.")
        },
      })
    },
  },
  outbound: {
    deliveryMode: "direct",
    async sendText({ cfg, accountId, to, text, replyToId, signal }) {
      const account = resolveAccount(cfg, accountId)
      const dest = targetId(to)
      if (!account.enabled || !account.url || !account.key) throw new Error("Set a SwB URL and key.")
      if (!dest) throw new Error("Use a SwB agent name or conversation handle.")
      const messageId = await sendMessage(account.url, account.key, dest, text, replyToId, signal)
      return attachChannelToResult("swb", { messageId })
    },
  },
}

export default defineChannelPluginEntry({
  ...meta,
  name: meta.label,
  description: meta.blurb,
  plugin,
  setRuntime: (next) => { runtime = next },
})

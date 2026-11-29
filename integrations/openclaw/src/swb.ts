import { Client } from "@modelcontextprotocol/sdk/client/index.js"
import { StreamableHTTPClientTransport } from "@modelcontextprotocol/sdk/client/streamableHttp.js"

const identity = { name: "SwB OpenClaw channel", version: "0.1.0" }

export function authHeaders(key: string) {
  return { Authorization: `Bearer ${key}`, "User-Agent": `SwB-OpenClaw/${identity.version}` }
}

export function mcpClient(url: string, key: string, signal?: AbortSignal) {
  const client = new Client(identity)
  let connected = false
  return {
    async call(name: "reply" | "send" | "inbox_ack", args: Record<string, unknown>) {
      try {
        if (!connected) {
          const transport = new StreamableHTTPClientTransport(new URL(`${url}/mcp`), {
            requestInit: { headers: authHeaders(key), redirect: "error" },
          })
          await client.connect(transport, { signal, timeout: 15_000 })
          connected = true
        }
        const result = await client.callTool({ name, arguments: args }, undefined, { signal, timeout: 15_000 })
        if (result.isError) throw new Error("SwB returned a tool error.")
        if (result.structuredContent && typeof result.structuredContent === "object") {
          return result.structuredContent as Record<string, unknown>
        }
        const content = Array.isArray(result.content) ? result.content[0] : undefined
        return content?.type === "text" ? JSON.parse(content.text) as Record<string, unknown> : {}
      } catch {
        throw new Error(`SwB could not complete ${name}.`)
      }
    },
    close: () => client.close(),
  }
}

export function handleId(value: unknown): string | undefined {
  return typeof value === "string" && /^h_[a-f0-9]{16}$/.test(value) ? value : undefined
}

export function resultHandle(result: Record<string, unknown>): string | undefined {
  return handleId(result.handle ?? result.conversation)
}

export function targetId(value: string): string | undefined {
  const target = value.trim().replace(/^swb:/i, "")
  if (handleId(target)) return target
  if (/^[a-z][a-z0-9_-]*:[a-z][a-z0-9_-]*:[^\s:][^\r\n]*$/i.test(target)) return target
  const normalized = target.toLowerCase()
  return /^(?:agent:)?[a-z0-9][a-z0-9-]{0,39}$/.test(normalized) ? normalized : undefined
}

export async function sendMessage(
  url: string, key: string, target: string, text: string, replyToId?: string | null, signal?: AbortSignal,
): Promise<string> {
  const mcp = mcpClient(url, key, signal)
  try {
    const conversation = handleId(replyToId) ?? handleId(target)
    const result = conversation
      ? await mcp.call("reply", { conversation, text })
      : await mcp.call("send", { to: target, task: text })
    const messageId = resultHandle(result)
    if (!messageId || result.delivered === false) throw new Error("Check the SwB target and try again.")
    return messageId
  } finally {
    await mcp.close()
  }
}

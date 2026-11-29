import { mkdir, readFile, rename, rm, writeFile } from "node:fs/promises"
import { randomUUID } from "node:crypto"
import { dirname } from "node:path"
import { setTimeout as sleep } from "node:timers/promises"
import { authHeaders, handleId, mcpClient, resultHandle } from "./swb.ts"

type State = {
  agent?: string
  cursor?: number
  handled?: number
  pending?: { cursor: number; failures: number; text?: string }
  roots: Record<string, string>
}

const maxAttempts = 5
const maxRoots = 1_000

export type Message = {
  id: string
  handle: string
  conversation: string
  sender: string
  text: string
  timestamp?: number
}

type Frame = { event: string; id?: string; data: string }
type RetryStage = "stream" | "item" | "reply" | "acknowledgment"
type FailureKind = "syntax" | "type" | "timeout" | "operation"

function failureKind(error: unknown): FailureKind {
  if (error instanceof SyntaxError) return "syntax"
  if (error instanceof TypeError) return "type"
  if (error instanceof DOMException && error.name === "TimeoutError") return "timeout"
  return "operation"
}

async function* frames(body: ReadableStream<Uint8Array>): AsyncGenerator<Frame> {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ""
  let event = "message"
  let id: string | undefined
  let data: string[] = []
  let skipLf = false
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) return
      const chunk = decoder.decode(value, { stream: true })
      if (!chunk) continue
      buffer += skipLf && chunk.startsWith("\n") ? chunk.slice(1) : chunk
      skipLf = false
      let end: number
      while ((end = buffer.search(/[\r\n]/)) !== -1) {
        const line = buffer.slice(0, end)
        const cr = buffer[end] === "\r"
        skipLf = cr && end === buffer.length - 1
        buffer = buffer.slice(end + (cr && buffer[end + 1] === "\n" ? 2 : 1))
        if (!line) {
          if (data.length) yield { event, id, data: data.join("\n") }
          event = "message"
          id = undefined
          data = []
          continue
        }
        const split = line.indexOf(":")
        const name = split === -1 ? line : line.slice(0, split)
        const value = split === -1 ? "" : line.slice(split + 1).replace(/^ /, "")
        if (name === "event") event = value
        if (name === "id") id = value
        if (name === "data") data.push(value)
      }
    }
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

function cursor(value: unknown): number | undefined {
  const n = typeof value === "string" && /^\d+$/.test(value) ? Number(value) : value
  return typeof n === "number" && Number.isSafeInteger(n) && n >= 0 ? n : undefined
}

export function toMessage(item: Record<string, unknown>, roots: Record<string, string>): Message | undefined {
  const handle = handleId(item.handle)
  const sender = (item.from as { agent?: unknown } | undefined)?.agent
  const text = item.text
  if (!handle || typeof sender !== "string" || !sender || typeof text !== "string" || !text.trim()) return
  const parent = handleId(item.in_reply_to)
  const conversation = handleId(item.conversation) ?? (parent && (roots[parent] ?? parent)) ?? handle
  const timestamp = typeof item.at === "string" ? Date.parse(item.at) : NaN
  return {
    id: typeof item.message_id === "string" ? item.message_id : `swb-${item.cursor}`,
    handle,
    conversation,
    sender,
    text,
    timestamp: Number.isFinite(timestamp) ? timestamp : undefined,
  }
}

async function loadState(path: string): Promise<State> {
  try {
    const state = JSON.parse(await readFile(path, "utf8")) as State
    return { ...state, cursor: cursor(state.cursor), roots: Object.fromEntries(Object.entries(state.roots ?? {}).slice(-maxRoots)) }
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error
    return { roots: {} }
  }
}

async function saveState(path: string, state: State) {
  const temp = `${path}.${randomUUID()}`
  await mkdir(dirname(path), { recursive: true, mode: 0o700 })
  try {
    await writeFile(temp, JSON.stringify(state), { mode: 0o600 })
    await rename(temp, path)
  } finally {
    await rm(temp, { force: true })
  }
}

export async function followInbox({
  url, key, path, signal, dispatch, onConnection, onFailure, onDrop, retryMs = 1_000,
}: {
  url: string
  key: string
  path: string
  signal: AbortSignal
  dispatch: (message: Message, reply: (text: string) => Promise<string | undefined>) => Promise<void>
  onConnection?: (connected: boolean) => void
  onFailure?: (stage: RetryStage, kind: FailureKind) => void
  onDrop?: (cursor: number, messageId: string) => void
  retryMs?: number
}): Promise<void> {
  let state = await loadState(path)
  const commit = async (next: State) => {
    await saveState(path, next)
    state = next
  }
  let delay = retryMs
  while (!signal.aborted) {
    const stream = new AbortController()
    const streamSignal = AbortSignal.any([signal, stream.signal])
    const mcp = mcpClient(url, key, signal)
    let stage: RetryStage = "stream"
    let timer: ReturnType<typeof setTimeout> | undefined
    const expectFrame = () => {
      clearTimeout(timer)
      timer = setTimeout(() => stream.abort(), 45_000)
    }
    try {
      expectFrame()
      const response = await fetch(`${url}/inbox/events`, {
        headers: {
          ...authHeaders(key),
          Accept: "text/event-stream",
          ...(state.cursor !== undefined ? { "Last-Event-ID": String(state.cursor) } : {}),
        },
        redirect: "error",
        signal: streamSignal,
      })
      if (!response.ok || !response.body || !response.headers.get("content-type")?.startsWith("text/event-stream")) {
        throw new Error("SwB inbox stream is unavailable.")
      }
      let ready = false
      for await (const frame of frames(response.body)) {
        expectFrame()
        if (frame.event === "ready") {
          const data = JSON.parse(frame.data)
          const head = cursor(data.cursor)
          if (typeof data.agent !== "string" || head === undefined) throw new Error("SwB sent an invalid ready frame.")
          if (state.agent !== undefined && state.agent !== data.agent) {
            await commit({ roots: {} })
            break
          }
          if (state.cursor === undefined) await commit({ agent: data.agent, cursor: head, roots: {} })
          ready = true
          onConnection?.(true)
          continue
        }
        if (!ready || frame.event !== "item") continue
        clearTimeout(timer)
        const next = cursor(frame.id)
        if (next === undefined || next < 1) throw new Error("SwB sent an invalid inbox cursor.")
        if (next > (state.cursor ?? 0)) {
          let pending = state.pending?.cursor === next ? state.pending : { cursor: next, failures: 0 }
          const recordFailure = async (error: unknown) => {
            pending = { ...pending, failures: pending.failures + 1 }
            if (pending.failures < maxAttempts) {
              await commit({ ...state, pending })
              throw error
            }
            onFailure?.(stage, failureKind(error))
          }
          if (state.handled !== next) {
            stage = "item"
            const markHandled = async (message?: Message, sent?: string) => {
              const roots = new Map(Object.entries(state.roots))
              if (message) {
                for (const handle of [message.handle, sent]) {
                  if (!handle || handle === message.conversation) continue
                  roots.delete(handle)
                  roots.set(handle, message.conversation)
                }
              }
              const handled = { cursor: next, failures: pending.failures }
              await commit({ ...state, handled: next, pending: handled,
                roots: Object.fromEntries([...roots].slice(-maxRoots)) })
              pending = handled
            }
            try {
              const item = JSON.parse(frame.data) as Record<string, unknown>
              if (item?.cursor !== next) throw new Error("SwB sent an invalid inbox item.")
              const message = toMessage(item, state.roots)
              if (message) {
                let startedReply = false
                const reply = async (text: string) => {
                  if (startedReply) return
                  startedReply = true
                  stage = "reply"
                  pending = { ...pending, text: pending.text ?? text }
                  if (state.pending?.cursor !== next || state.pending.text === undefined) await commit({ ...state, pending })
                  const result = await mcp.call("reply", { conversation: message.handle, text: pending.text })
                  const sent = resultHandle(result)
                  if (!sent || result.delivered === false) throw new Error("SwB did not accept the reply.")
                  await markHandled(message, sent)
                  return sent
                }
                if (pending.text !== undefined) await reply(pending.text)
                else await dispatch(message, reply)
                if (state.handled !== next && pending.text !== undefined) throw new Error("SwB did not accept the reply.")
              } else if (item.kind === "message") {
                throw new Error("SwB sent an invalid inbox message.")
              }
              if (state.handled !== next) await markHandled(message)
            } catch (error) {
              if (signal.aborted) break
              if (state.handled !== next) {
                await recordFailure(error)
                await markHandled()
                onDrop?.(next, `msg_${next}`)
              } else {
                onFailure?.(stage, failureKind(error))
              }
            }
          }
          stage = "acknowledgment"
          try {
            await mcp.call("inbox_ack", { cursor: next })
          } catch (error) {
            if (signal.aborted) break
            if (pending.failures < maxAttempts) {
              await recordFailure(error)
              onDrop?.(next, `msg_${next}`)
            } else {
              onFailure?.(stage, failureKind(error))
            }
          }
          await commit({ agent: state.agent, cursor: next, roots: state.roots })
          stage = "stream"
          delay = retryMs
        }
        expectFrame()
      }
    } catch (error) {
      if (signal.aborted) break
      onFailure?.(stage, failureKind(error))
    } finally {
      clearTimeout(timer)
      stream.abort()
      await mcp.close()
      onConnection?.(false)
    }
    await sleep(delay, undefined, { signal }).catch(() => {})
    delay = Math.min(delay * 2, 60_000)
  }
}

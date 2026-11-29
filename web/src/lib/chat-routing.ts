import { queryOptions } from "@tanstack/react-query"
import { isObject, requestJson } from "@/lib/api"

const endpoint = "/api/chat-routing"
const flags = [
  "dm", "groups", "threads", "mentions", "edit", "reactions", "attachments_in", "attachments_out",
  "typing", "persona", "owner_only", "direct_only",
] as const

type ChannelCaps = Record<typeof flags[number], boolean> & { native_commands: string | null; max_text: number }
export type ChatMain = { target: string; name: string; level: string }
export type ChatTarget = { slug: string; name: string; kind: string }
export type ChatRoutingBlock = {
  block: string
  title: string
  caps: ChannelCaps
  spaces: { space: string; main: ChatMain | null; chats: {
    chat: string; name: string | null; dm: boolean; use: string; main: ChatMain | null
  }[] }[]
}
type ChatRouting = { blocks: ChatRoutingBlock[]; targets: ChatTarget[] }
export type ChatMainChange = { block: string; space: string; chat: string; target: string }

function isMain(value: unknown): value is ChatMain | null {
  return value === null || (isObject(value) && typeof value.target === "string"
    && typeof value.name === "string" && typeof value.level === "string")
}

function isBlock(value: unknown): value is ChatRoutingBlock {
  if (!isObject(value) || !isObject(value.caps)) return false
  const { caps } = value
  return typeof value.block === "string" && typeof value.title === "string"
    && flags.every(flag => typeof caps[flag] === "boolean")
    && (caps.native_commands === null || typeof caps.native_commands === "string")
    && typeof caps.max_text === "number" && Number.isSafeInteger(caps.max_text) && caps.max_text >= 0
    && Array.isArray(value.spaces) && value.spaces.every(space => isObject(space)
      && typeof space.space === "string" && isMain(space.main)
      && Array.isArray(space.chats) && space.chats.every(chat => isObject(chat)
        && typeof chat.chat === "string" && (chat.name === null || typeof chat.name === "string")
        && typeof chat.dm === "boolean" && typeof chat.use === "string" && isMain(chat.main)))
}

function isRouting(value: unknown): value is ChatRouting {
  return isObject(value) && Array.isArray(value.blocks) && value.blocks.every(isBlock)
    && Array.isArray(value.targets) && value.targets.every(target => isObject(target)
      && typeof target.slug === "string" && typeof target.name === "string" && typeof target.kind === "string")
}

export const chatRoutingQuery = queryOptions({
  queryKey: ["chat-routing"],
  queryFn: ({ signal }) => requestJson(endpoint, isRouting, { signal }),
  staleTime: 15_000,
})

export function saveChatMain(change: ChatMainChange, csrf: string | null) {
  return requestJson(endpoint,
    (value): value is ChatRoutingBlock => isBlock(value) && value.block === change.block,
    { method: "PUT", csrf, headers: { "Content-Type": "application/json" }, body: JSON.stringify(change) })
}

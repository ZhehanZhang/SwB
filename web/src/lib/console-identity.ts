import { agentToolKind, agentToolNames } from "./agent-identity.js"
import { identityMessages } from "./console-messages.js"
import { connectorKind } from "./connector-kind.js"
import { displayReference } from "./display-reference.js"

const identityKinds = ["owner", "delegate", "agent", "person", "service"] as const
type IdentityKind = typeof identityKinds[number]

export type IdentityInput = {
  source?: string | null
  name?: string | null
  mark?: string | null
  kind?: IdentityKind
}

export type ConsoleIdentity = { label: string; kind: IdentityKind; mark?: string }

const marks: Record<string, readonly [label: string, mark: string]> = {
  capy: ["Capy", "capy"], captain: ["Capy Captain", "capy"], capy_thread: ["Capy thread", "capy"],
  chatgpt: ["ChatGPT", "chatgpt"], claude: ["Claude", "claude"], "claude-code": ["Claude Code", "claude-code"],
  codex: ["Codex", "codex"], discord: ["Discord", "discord"], dots: ["Dots", "dots"], dsh: ["DeepSeek Harness", "dsh"], gemini: ["Gemini", "gemini"],
  "gemini-cli": ["Gemini CLI", "gemini"], github: ["GitHub", "github"], goose: ["Goose", "goose"], grok: ["Grok", "grok"],
  "grok-bot": ["Grok Bot", "grok-bot"], "grok-routine": ["Grok Bot", "grok-bot"], muse: ["Muse", "muse"],
  opencode: ["OpenCode", "opencode"], slack: ["Slack", "slack"], swb: ["SwB", "swb"], telegram: ["Telegram", "telegram"],
  wechat: ["WeChat", "wechat"], webhook: ["Webhook", "webhook"], xai: ["xAI", "grok"],
}

function knownIdentity(source: string | null | undefined) {
  if (!source) return undefined
  const key = source.toLowerCase().replaceAll(" ", "-")
  const tool = agentToolKind(key)
  if (tool === key) return [agentToolNames[tool], tool === "conductor" ? undefined : tool] as const
  const canonical = connectorKind(key) ?? key
  return Object.hasOwn(marks, canonical) ? marks[canonical] : undefined
}

export function isIdentityInput(value: unknown): value is IdentityInput | null | undefined {
  if (value == null) return true
  if (typeof value !== "object" || Array.isArray(value) || !("kind" in value)
    || !identityKinds.some((kind) => value.kind === kind)) return false
  return (!("name" in value) || typeof value.name === "string") && (!("mark" in value) || typeof value.mark === "string")
    && (!("source" in value) || typeof value.source === "string")
}

export function consoleIdentity({ source, name, mark, kind }: IdentityInput): ConsoleIdentity | null {
  const raw = source?.trim()
  if (kind === "owner" || (!kind && raw && (/^(?:you|owner|admin|owner_session|key:owner)$/i.test(raw) || /^(?:admin|owner|owner_session):/.test(raw)))) {
    return { kind: "owner", label: identityMessages["identity.you"] }
  }
  const principal = raw?.match(/^(oauth|connect|key|agent|capability|delegate|companion|inbox_key):(.+)$/)
  const reference = principal?.[2] ?? (raw && raw !== "-" ? raw : undefined)
  const known = kind !== "person" ? knownIdentity(reference) : undefined
  const emblem = known?.[1] ?? knownIdentity(mark)?.[1]
  const auto = raw === "auto" && !kind
  const display = name?.trim() || known?.[0] || (auto ? "SwB" : reference && displayReference(reference))
  if (!display) return null
  const delegated = principal && /^(?:oauth|key|capability|delegate)$/.test(principal[1])
  const role = kind ?? (known && delegated ? "delegate" : known ? "agent" : auto ? "service" : "person")
  const label = role === "delegate" ? identityMessages["identity.agentForYou"].replace("{agent}", () => display) : display
  const canonicalMark = auto ? "swb" : emblem
  return { label, kind: role, ...(canonicalMark ? { mark: canonicalMark } : {}) }
}

export function hasIndependentRegistrant(identities: (ConsoleIdentity | null)[]): boolean {
  return identities.some((identity) => identity && identity.kind !== "owner" && identity.kind !== "delegate")
}

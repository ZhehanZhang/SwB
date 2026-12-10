import { agentToolKind, agentToolNames } from "./agent-identity.js"
import { formatServerMessage, translate, type ServerMessageFields, type Translate } from "../i18n/runtime.js"
import { connectorKind } from "./connector-kind.js"
import { displayReference } from "./display-reference.js"

const identityKinds = ["owner", "delegate", "agent", "person", "service"] as const
type IdentityKind = typeof identityKinds[number]

export type IdentityInput = {
  source?: string | null
  name?: string | null
  mark?: string | null
  kind?: IdentityKind
} & ServerMessageFields<"name">

export type ConsoleIdentity = { label: string; kind: IdentityKind; mark?: string }

const marks: Record<string, readonly [label: string, mark: string]> = {
  capy: ["Capy", "capy"],
  chatgpt: ["ChatGPT", "chatgpt"], claude: ["Claude", "claude"], "claude-code": ["Claude Code", "claude-code"],
  codex: ["Codex", "codex"], discord: ["Discord", "discord"], dots: ["Dots", "dots"], dsh: ["DeepSeek", "dsh"], gemini: ["Gemini", "gemini"],
  cline: ["Cline", "cline"], copilot: ["GitHub Copilot CLI", "github"], fx: ["fx", "fx"],
  kiro: ["Kiro", "kiro"], omp: ["omp", "omp"], pi: ["Pi", "pi"],
  "antigravity-cli": ["Antigravity CLI", "antigravity"], "gemini-cli": ["Antigravity CLI", "antigravity"], github: ["GitHub", "github"], goose: ["Goose", "goose"], grok: ["Grok", "grok"],
  "grok-bot": ["Grok Bot", "grok-bot"], "grok-routine": ["Grok Bot", "grok-bot"], muse: ["Muse", "muse"],
  opencode: ["OpenCode", "opencode"], slack: ["Slack", "slack"], swb: ["SwB", "swb"], telegram: ["Telegram", "telegram"],
  wechat: ["WeChat", "wechat"], xai: ["xAI", "grok"],
}

function knownIdentity(source: string | null | undefined, t: Translate) {
  if (!source) return undefined
  const key = source.toLowerCase().replaceAll(" ", "-")
  const tool = agentToolKind(key)
  if (tool === key) return [agentToolNames[tool], tool === "conductor" ? undefined : tool] as const
  const canonical = connectorKind(key) ?? key
  if (canonical === "captain") return [t("identity.capyCaptain", { product: "Capy" }), "capy"] as const
  if (canonical === "capy_thread") return [t("common.capyThread", { product: "Capy" }), "capy"] as const
  if (canonical === "webhook") return [t("identity.webhook"), "webhook"] as const
  return Object.hasOwn(marks, canonical) ? marks[canonical] : undefined
}

export function isIdentityInput(value: unknown): value is IdentityInput | null | undefined {
  if (value == null) return true
  if (typeof value !== "object" || Array.isArray(value) || !("kind" in value)
    || !identityKinds.some((kind) => value.kind === kind)) return false
  return (!("name" in value) || typeof value.name === "string") && (!("mark" in value) || typeof value.mark === "string")
    && (!("source" in value) || typeof value.source === "string")
}

export function consoleIdentity({ source, name, name_key, name_args, mark, kind }: IdentityInput, t: Translate = translate): ConsoleIdentity | null {
  const raw = source?.trim()
  if (kind === "owner" || (!kind && raw && (/^(?:you|owner|admin|owner_session|key:owner)$/i.test(raw) || /^(?:admin|owner|owner_session):/.test(raw)))) {
    return { kind: "owner", label: t("identity.you") }
  }
  const principal = raw?.match(/^(oauth|connect|key|agent|capability|delegate|companion|inbox_key):(.+)$/)
  const reference = principal?.[2] ?? (raw && raw !== "-" ? raw : undefined)
  const known = kind !== "person" ? knownIdentity(reference, t) : undefined
  const emblem = known?.[1] ?? knownIdentity(mark, t)?.[1]
  const auto = raw === "auto" && !kind
  const display = formatServerMessage(t, name, name_key, name_args)?.trim()
    || known?.[0] || (auto ? "SwB" : reference && displayReference(reference))
  if (!display) return null
  const delegated = principal && /^(?:oauth|key|capability|delegate)$/.test(principal[1])
  const role = kind ?? (known && delegated ? "delegate" : known ? "agent" : auto ? "service" : "person")
  const label = role === "delegate" ? t("identity.agentForYou", { agent: display }) : display
  const canonicalMark = auto ? "swb" : emblem
  return { label, kind: role, ...(canonicalMark ? { mark: canonicalMark } : {}) }
}

export function hasIndependentRegistrant(identities: (ConsoleIdentity | null)[]): boolean {
  return identities.some((identity) => identity && identity.kind !== "owner" && identity.kind !== "delegate")
}

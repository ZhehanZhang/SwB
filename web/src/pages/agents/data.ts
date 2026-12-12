import type { MessageKey } from "../../i18n/runtime.js"
import { agentLogo, principalLabel } from "../../lib/agent-identity.js"
import { routineMark } from "../../lib/target-identity.js"
import { ApiError, requestJson } from "../../lib/api.js"
import { isIdentityInput, type IdentityInput } from "../../lib/console-identity.js"
import { displayReference } from "../../lib/display-reference.js"
import type { AuditEvent } from "../audit/events.js"

type Registration = { created_by?: string | null; registrant?: IdentityInput | null }

export type Key = Registration & {
  id: string
  agent: string
  client: string | null
  project: string | null
  created_at: string | null
  last_used_at: string | null
  aliases?: string[]
}

type Routine = Registration & {
  name: string
  agent: string
  block: string
  project: string | null
  claude_project?: string | null
  routine_id?: string | null
  slugs?: string[]
  visibility?: Visibility
  visibility_resource?: string
  address?: string
  aliases?: string[]
  primary: boolean
  status: string
  source?: string
  created_at: string | null
  last_seen_at: string | null
}

export type Visibility = string | string[]

type Target = Registration & {
  id: string
  address?: string
  slugs?: string[]
  visibility?: Visibility
  visibility_resource?: string
  aliases?: string[]
  name: string
  block: string
  project?: string | null
  projects?: string[]
  online: boolean
  created_at?: string | null
  last_seen_at?: string | null
  avatar_url?: string | null
}
type Pending = Registration & { name: string; project: string; created_at: string; claim_url?: string | null }
type Inventory = { keys: Key[]; routines: Routine[]; captains: Target[]; dots: Target[]; pending_claims: Pending[] }
export const agentKindLabels = {
  routine: "agents.kind.routine",
  captain: "agents.kind.captain",
  dot: "agents.kind.dot",
  key: "agents.kind.mcpClient",
  mailbox: "agents.kind.mailbox",
  pending: "agents.kind.routine",
} as const satisfies Record<string, MessageKey>
type AgentKind = keyof typeof agentKindLabels

export type Agent = {
  id: string
  reference: string
  block?: string
  type: AgentKind
  name: string
  logo: string
  avatar_url?: string | null
  projects: string[]
  registered_by: IdentityInput
  registered_at: string | null
  last_seen: string | null
  state: "on" | "off" | "fault"
  claim_url?: string | null
  address?: string
  slugs?: string[]
  visibility?: Visibility
  primary?: boolean
  stored?: boolean
  grok?: boolean
  detail_kind?: "mailbox"
  aliases?: string[]
  visibility_resource?: string
  routine_id?: string | null
  claude_project?: string | null
}

export type AgentRoute = {
  id: string | number; destination: string; agent?: string | null; project?: string | null
  target: { destination: string; kind: string | null; id: string | null; name: string | null }
}
export const memoryRecallLevels = ["always", "proactive", "lazy"] as const
export const memorySaveLevels = ["proactive", "on-request", "off"] as const
export type MemoryLevels = { recall: typeof memoryRecallLevels[number]; save: typeof memorySaveLevels[number] }
type FireCaps = { burst: { count: number; window_seconds: number } | null; daily: number | null }
export type AgentDetail = { agent: Agent; keys: Key[]; routines: Routine[]; audit: AuditEvent[]; routes: AgentRoute[]; memory?: MemoryLevels; fire_caps?: FireCaps }
type AgentDetailResponse = Omit<AgentDetail, "agent" | "routes" | "memory" | "fire_caps"> & { routes?: AgentRoute[]; memory?: unknown; fire_caps?: unknown } & (
  | { kind: "routine"; agent: Routine }
  | { kind: "captain"; agent: Target }
  | { kind: "dot"; agent: Target }
  | { kind: "key" | "mailbox"; agent: Key }
)

function isRecord(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value)
}

function memoryLevels(value: unknown): MemoryLevels | undefined {
  if (!isRecord(value)) return undefined
  const recall = memoryRecallLevels.find(level => level === value.recall)
  const save = memorySaveLevels.find(level => level === value.save)
  return recall && save ? { recall, save } : undefined
}

function fireCaps(value: unknown): FireCaps | undefined {
  if (!isRecord(value) || value.daily !== null && typeof value.daily !== "number") return undefined
  const { burst, daily } = value
  if (burst === null) return { burst, daily }
  if (isRecord(burst) && typeof burst.count === "number" && typeof burst.window_seconds === "number") {
    return { burst: { count: burst.count, window_seconds: burst.window_seconds }, daily }
  }
}

function fields(row: Record<string, unknown>, required: string[], optional: string[] = []) {
  return required.every((key) => typeof row[key] === "string")
    && optional.every((key) => row[key] == null || typeof row[key] === "string")
    && isIdentityInput(row.registrant)
}

function isKey(row: unknown): row is Key {
  return isRecord(row) && fields(row, ["id", "agent"], ["client", "project", "created_by", "created_at", "last_used_at"])
}

function isRoutine(row: unknown): row is Routine {
  return isRecord(row) && typeof row.primary === "boolean"
    && fields(row, ["name", "agent", "block", "status"], ["project", "claude_project", "source", "created_by", "created_at", "last_seen_at"])
}

function isTarget(row: unknown): row is Target {
  return isRecord(row) && typeof row.online === "boolean"
    && fields(row, ["id", "name", "block"], ["project", "created_by", "created_at", "last_seen_at", "avatar_url"])
    && (row.projects === undefined || Array.isArray(row.projects) && row.projects.every((value: unknown) => typeof value === "string"))
}

function isInventory(value: unknown): value is Inventory {
  return isRecord(value) && Array.isArray(value.keys) && value.keys.every(isKey) && Array.isArray(value.routines) && value.routines.every(isRoutine)
    && Array.isArray(value.captains) && value.captains.every(isTarget) && Array.isArray(value.dots) && value.dots.every(isTarget)
    && Array.isArray(value.pending_claims) && value.pending_claims.every((row: unknown) =>
      isRecord(row) && fields(row, ["name", "project", "created_by", "created_at"], ["claim_url"]))
}

function isAgentDetail(value: unknown): value is AgentDetailResponse {
  if (!isRecord(value) || !Array.isArray(value.keys) || !value.keys.every(isKey)
    || !Array.isArray(value.routines) || !value.routines.every(isRoutine) || !Array.isArray(value.audit)) return false
  switch (value.kind) {
    case "routine": return isRoutine(value.agent)
    case "captain":
    case "dot": return isTarget(value.agent)
    case "key":
    case "mailbox": return isKey(value.agent)
    default: return false
  }
}

function registrant(row: Registration): IdentityInput {
  return row.registrant === undefined ? { source: row.created_by } : row.registrant ?? {}
}

export const agentListKey = ["registered-agents"]

function routineAgent(row: Routine): Agent {
  return {
    id: `routine:${row.block}:${row.name}`, reference: row.name, block: row.block, type: "routine", name: row.claude_project || row.name,
    logo: routineMark(row.agent), projects: row.project ? [row.project] : [],
    registered_by: registrant(row), registered_at: row.created_at ?? null,
    last_seen: row.last_seen_at ?? null, state: row.status.startsWith("tested") ? "on" : row.status === "untested" ? "off" : "fault",
    address: row.address, aliases: row.aliases, slugs: row.slugs, visibility: row.visibility, visibility_resource: row.visibility_resource, primary: row.primary,
    stored: row.source === "stored", grok: row.agent === "grok", routine_id: row.routine_id, claude_project: row.claude_project,
  }
}

function targetAgent(kind: "captain" | "dot", row: Target): Agent {
  return {
    id: `${kind}:${row.block}:${row.id}`, reference: row.id, block: row.block, type: kind,
    name: kind === "captain" ? displayReference(row.name, "Capy Captain") : row.name,
    logo: kind, projects: row.projects ?? (row.project ? [row.project] : []),
    avatar_url: kind === "captain" ? undefined : row.avatar_url,
    registered_by: registrant(row), registered_at: row.created_at ?? null,
    last_seen: row.last_seen_at ?? null, state: row.online ? "on" : "off",
    address: row.address, aliases: row.aliases, slugs: row.slugs, visibility: row.visibility, visibility_resource: row.visibility_resource,
  }
}

function clientAgent(kind: "key" | "mailbox", row: Key): Agent {
  return {
    id: `${kind}:${row.id}`, reference: row.id, type: kind, name: principalLabel(row.agent),
    logo: agentLogo(row.agent),
    projects: row.project ? [row.project] : [],
    registered_by: registrant(row), registered_at: row.created_at ?? null, last_seen: row.last_used_at ?? null,
    state: row.last_used_at ? "on" : "off",
    aliases: row.aliases,
  }
}

function groupByAgent(keys: Key[]): Agent[] {
  const groups = new Map<string, Key[]>()
  for (const row of keys) groups.set(row.agent, [...groups.get(row.agent) ?? [], row])
  return [...groups.values()].map((rows) => {
    if (rows.length === 1) return clientAgent("key", rows[0])
    const seen = rows.map((row) => row.last_used_at).filter((value): value is string => !!value).sort()
    return {
      ...clientAgent("key", rows[0]), id: `key:${rows[0].agent}`, reference: rows[0].agent, detail_kind: "mailbox",
      projects: [...new Set(rows.map((row) => row.project).filter((value): value is string => !!value))].sort(),
      last_seen: seen.at(-1) ?? null, state: seen.length ? "on" : "off",
    }
  })
}

export const agentDetailKey = ["agent-detail"]

export async function getAgentDetail(subject: string | Agent, signal: AbortSignal): Promise<AgentDetail | null> {
  let path: string
  if (typeof subject === "string") {
    if (subject === "." || subject === "..") return null
    path = `/api/agents/${encodeURIComponent(subject)}`
  } else {
    const params = new URLSearchParams({ kind: subject.detail_kind ?? subject.type, id: subject.reference })
    if (subject.block) params.set("block", subject.block)
    path = `/api/agents/detail?${params}`
  }
  try {
    const detail = await requestJson(path, isAgentDetail, { signal })
    const agent = typeof subject !== "string" && subject.detail_kind && detail.kind === "mailbox" ? subject
      : detail.kind === "routine" ? routineAgent(detail.agent)
      : detail.kind === "captain" || detail.kind === "dot" ? targetAgent(detail.kind, detail.agent)
        : clientAgent(detail.kind, detail.agent)
    return { agent, keys: detail.keys, routines: detail.routines, audit: detail.audit,
      routes: Array.isArray(detail.routes) ? detail.routes.filter(route => isRecord(route) && isRecord(route.target)) : [],
      memory: memoryLevels(detail.memory), fire_caps: fireCaps(detail.fire_caps) }
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}

export async function listAgents(signal: AbortSignal): Promise<Agent[]> {
  const { keys, routines, captains, dots, pending_claims: pending } = await requestJson("/api/agents", isInventory, { signal })
  return [
    ...routines.map(routineAgent),
    ...captains.map((row) => targetAgent("captain", row)),
    ...dots.map((row) => targetAgent("dot", row)),
    ...groupByAgent(keys),
    ...pending.map((row): Agent => ({
      id: `pending:${row.name}`, reference: row.name, type: "pending", name: row.name, logo: "claude",
      projects: [row.project], registered_by: registrant(row), registered_at: row.created_at,
      last_seen: null, state: "off", claim_url: row.claim_url,
    })),
  ]
}

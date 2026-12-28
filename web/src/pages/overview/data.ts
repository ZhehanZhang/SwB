import { queryOptions } from "@tanstack/react-query"
import { formatServerMessage, type ServerMessageFields, type Translate, type Translator } from "@/i18n/runtime"
import { agentToolKind, agentToolLabel, sessionIdentity } from "@/lib/agent-identity"
import { requestJson, requestMarkdown } from "@/lib/api"
import { isIdentityInput, type IdentityInput } from "@/lib/console-identity"

export type LampState = "on" | "off" | "fault"

export type Endpoint = {
  id: string
  label: string
  kind: string
  short_label: string | null
  detail: string | null
  avatar_url?: string | null
  identity?: IdentityInput | null
  session?: { harness: string | null; detail: string | null }
} & ServerMessageFields<"label" | "short_label" | "detail">

type Placement = Endpoint & {
  role: string
  state: LampState | null
  by: Endpoint | null
  at: string | null
} & ServerMessageFields<"role" | "state">

type Project = {
  slug: string
  scope: string
  name: string
  archived: boolean
  created_at: string | null
  turn_cap: number | null
  memory_count: number
  open_count: number
}

export type Board = {
  runtime: { mcp_url: string | null; online: boolean; host: string; version: string | null; uptime_seconds: number }
  projects: (Project & { sources: Endpoint[]; agents: Placement[] })[]
  unassigned: Endpoint[]
}

export type ProjectRoute = {
  id: string
  from: Endpoint
  to: Endpoint
  direction: "route" | "reply"
  by: Endpoint | null
  at: string | null
  state: LampState | null
  delivery: string | null
} & ServerMessageFields<"delivery" | "state">

type History = {
  id: number
  at: string | null
  action: string
  by: Endpoint | null
  destination: string
  outcome: string
} & ServerMessageFields<"destination">

type Conversation = { handle: string; endpoint: Endpoint; title: string | null; at: string | null } & ServerMessageFields<"title">
type Note = { id: string; key: string | null; title: string; updated_at: string | null; by: Endpoint | null }

export type ProjectBoard = {
  project: Project
  claude_project: string | null
  routes: ProjectRoute[]
  conversations: Conversation[]
  history: History[]
  memory: Note[]
}

export function endpointLabel(t: Translator, endpoint: Endpoint, short = false) {
  const compact = short ? formatServerMessage(t, endpoint.short_label, endpoint.short_label_key, endpoint.short_label_args) : null
  if (compact !== null) return compact
  if (endpoint.label_key === "server.board.repoCount.one" || endpoint.label_key === "server.board.repoCount.other") {
    const count = endpoint.label_args?.count
    if (typeof count === "number" && Number.isSafeInteger(count) && count >= 0) return t.plural("server.board.repoCount", count)
  }
  return formatServerMessage(t, endpoint.label, endpoint.label_key, endpoint.label_args)
}

export function boardStateLabel(t: Translate, state: LampState, fields: ServerMessageFields<"state">) {
  return formatServerMessage(t, null, fields.state_key, fields.state_args) ?? t(state === "on"
    ? "project.routeStatus.available" : state === "fault" ? "project.routeStatus.failed" : "project.routeStatus.unavailable")
}

function object(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}

function text(value: unknown): value is string {
  return typeof value === "string"
}

function count(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0
}

function nullable<T>(value: unknown, check: (value: unknown) => value is T): value is T | null {
  return value === null || check(value)
}

function list<T>(value: unknown, check: (value: unknown) => value is T): value is T[] {
  return Array.isArray(value) && value.every(check)
}

function state(value: unknown): value is LampState {
  return value === "on" || value === "off" || value === "fault"
}

function endpoint(value: unknown): value is Endpoint {
  return object(value) && text(value.id) && text(value.label) && text(value.kind)
    && nullable(value.short_label, text) && nullable(value.detail, text) && (value.avatar_url == null || text(value.avatar_url))
    && isIdentityInput(value.identity)
    && (value.session === undefined || object(value.session)
      && nullable(value.session.harness, text) && nullable(value.session.detail, text))
}

function placement(value: unknown): value is Placement {
  return object(value) && text(value.role) && nullable(value.state, state)
    && nullable(value.by, endpoint) && nullable(value.at, text) && endpoint(value)
}

function project(value: unknown): value is Project {
  return object(value) && text(value.slug) && text(value.name) && text(value.scope)
    && typeof value.archived === "boolean" && nullable(value.created_at, text)
    && nullable(value.turn_cap, count) && count(value.memory_count) && count(value.open_count)
}

function summary(value: unknown): value is Board["projects"][number] {
  return object(value) && list(value.sources, endpoint) && list(value.agents, placement) && project(value)
}

function board(value: unknown): value is Board {
  return object(value) && object(value.runtime) && nullable(value.runtime.mcp_url, text)
    && typeof value.runtime.online === "boolean" && text(value.runtime.host) && nullable(value.runtime.version, text)
    && count(value.runtime.uptime_seconds)
    && list(value.projects, summary) && list(value.unassigned, endpoint)
}

function route(value: unknown): value is ProjectRoute {
  return object(value) && text(value.id) && endpoint(value.from) && endpoint(value.to)
    && (value.direction === "route" || value.direction === "reply")
    && nullable(value.by, endpoint) && nullable(value.at, text) && nullable(value.state, state)
    && nullable(value.delivery, text)
}

function history(value: unknown): value is History {
  return object(value) && count(value.id) && nullable(value.at, text) && text(value.action)
    && nullable(value.by, endpoint) && text(value.destination) && text(value.outcome)
}

function conversation(value: unknown): value is Conversation {
  return object(value) && text(value.handle) && endpoint(value.endpoint) && nullable(value.title, text) && nullable(value.at, text)
}

function note(value: unknown): value is Note {
  return object(value) && text(value.id) && nullable(value.key, text) && text(value.title)
    && nullable(value.updated_at, text) && nullable(value.by, endpoint)
}

function projectBoard(value: unknown): value is ProjectBoard {
  return object(value) && project(value.project) && nullable(value.claude_project, text) && list(value.routes, route)
    && list(value.conversations, conversation) && list(value.history, history) && list(value.memory, note)
}

function displayEndpoint<T extends Endpoint>(endpoint: T): T
function displayEndpoint(endpoint: Endpoint | null): Endpoint | null
function displayEndpoint(endpoint: Endpoint | null): Endpoint | null {
  if (!endpoint) return null
  if (endpoint.session) {
    const { label, kind, avatarUrl } = sessionIdentity({
      ...endpoint.session, name: endpoint.label, kind: endpoint.kind, avatarUrl: endpoint.avatar_url,
    })
    return { ...endpoint, label, kind, avatar_url: avatarUrl }
  }
  const tool = endpoint.id.startsWith("agent:") && agentToolKind(endpoint.id.slice(6))
  return tool ? { ...endpoint, label: agentToolLabel(endpoint.label), kind: tool } : endpoint
}

export const boardQuery = queryOptions({
  queryKey: ["board"],
  queryFn: ({ signal }) => requestJson("/api/board", board, { signal }),
  select: (data): Board => ({
    ...data,
    projects: data.projects.map(project => ({
      ...project,
      agents: project.agents.map(agent => ({ ...displayEndpoint(agent), by: displayEndpoint(agent.by) })),
    })),
    unassigned: data.unassigned.map(endpoint => displayEndpoint(endpoint)),
  }),
  staleTime: 15_000,
})

export function projectBoardQuery(slug: string) {
  return queryOptions({
    queryKey: ["board", "project", slug],
    queryFn: ({ signal }) => requestJson(`/api/board/projects/${encodeURIComponent(slug)}`, projectBoard, { signal }),
    select: (data): ProjectBoard => ({
      ...data,
      routes: data.routes.map(route => ({
        ...route, from: displayEndpoint(route.from), to: displayEndpoint(route.to), by: displayEndpoint(route.by),
      })),
      conversations: data.conversations.map(conversation => ({ ...conversation, endpoint: displayEndpoint(conversation.endpoint) })),
      history: data.history.map(row => ({ ...row, by: displayEndpoint(row.by) })),
      memory: data.memory.map(row => ({ ...row, by: displayEndpoint(row.by) })),
    }),
    staleTime: 15_000,
    retry: false,
  })
}

export const coordinatorQuery = queryOptions({
  queryKey: ["prompt", "coordinator"],
  queryFn: ({ signal }) => requestMarkdown("/api/prompts/coordinator", signal),
})

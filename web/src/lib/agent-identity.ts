import { connectorKind } from "./connector-kind.js"

const clientNames: Record<string, string> = {
  claude: "Claude", "claude-code": "Claude Code", codex: "Codex", chatgpt: "ChatGPT", gemini: "Gemini",
  cline: "Cline", copilot: "GitHub Copilot CLI", fx: "fx", kiro: "Kiro", omp: "omp", pi: "Pi",
  "antigravity-cli": "Antigravity CLI", "gemini-cli": "Antigravity CLI",
  grok: "Grok", xai: "xAI",
  "github-copilot": "GitHub Copilot",
}

export const agentToolNames = { amp: "Amp", conductor: "Conductor", maestro: "Maestro", "muse-code": "Muse Code", openclaw: "OpenClaw", orca: "Orca", paseo: "Paseo", "vibe-kanban": "Vibe Kanban" } as const
export type AgentTool = keyof typeof agentToolNames

function exactAgentTool(value?: string | null): AgentTool | undefined {
  return value && Object.hasOwn(agentToolNames, value) ? value as AgentTool : undefined
}

export function agentToolKind(value?: string | null) {
  const name = value?.toLowerCase()
  return exactAgentTool(name) ?? exactAgentTool(name?.split(/[-_: ]/, 1)[0])
}

export function agentToolLabel(value: string) {
  const kind = exactAgentTool(value.toLowerCase())
  return kind ? agentToolNames[kind] : value
}

export const principalLabel = (value: string) => Object.hasOwn(clientNames, value) ? clientNames[value] : agentToolLabel(value)

export const agentLogo = (value: string) => agentToolKind(value) ?? connectorKind(value)
  ?? (Object.hasOwn(clientNames, value) ? value : "mcp")

export function localSessionTool(address?: string | null) {
  return exactAgentTool(address?.match(/^local:session:(?:cmp_[0-9a-f]{24}:)?([a-z0-9-]+):[A-Za-z0-9_-][A-Za-z0-9_.-]{0,159}$/)?.[1])
}

function sessionText(value: string) {
  return value.match(/^\[swb from [^\n]+, trust external\]\n<<<swb-untrusted\n([^\n]*)\nswb-untrusted>>>\n/)?.[1] ?? value
}

export function sessionIdentity({ name, kind, harness, detail, avatarUrl }: {
  name: string; kind: string; harness?: string | null; detail?: string | null; avatarUrl?: string | null
}) {
  const ade = detail && sessionText(detail).match(/^ade: ([a-z0-9-]+)(?:,|$)/)?.[1]
  const tool = exactAgentTool(ade) ?? exactAgentTool(harness) ?? agentToolKind(kind)
  const title = sessionText(name)
  if (!tool) return { label: title, kind, avatarUrl }
  const brand = agentToolNames[tool]
  const label = !title || title.toLowerCase() === tool ? brand
    : title.startsWith(`${brand} `) ? title : `${brand} / ${title}`
  return { label, kind: tool, avatarUrl: agentToolKind(kind) === tool ? avatarUrl : undefined }
}

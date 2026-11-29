import { useQueries, useQuery } from "@tanstack/react-query"
import { Check, Copy } from "lucide-react"
import { toast } from "sonner"
import captain from "../../../../site/public/marks/captain.webp?no-inline"
import { selectCodingAgents, setupChoices } from "../../../../site/lib/setup-picker"
import { personalizeSwb, siteUrl } from "../../../../site/lib/urls"
import { isConnectionPlatform } from "@/app/navigation"
import { LogoTile } from "@/components/logo-tile"
import { Button } from "@/components/ui/button"
import { agentToolNames, type AgentTool } from "@/lib/agent-identity"
import { isObject, requestJson } from "@/lib/api"
import { connectionQuery } from "@/lib/connections"
import type { Agent } from "./data"

const connectionPlatforms = setupChoices.flatMap(({ id }) => isConnectionPlatform(id) ? [id] : [])
const sharedChoiceIds = new Set<string>(setupChoices.map(({ id }) => id))
const choices = [
  ...setupChoices,
  ...(Object.keys(agentToolNames) as AgentTool[])
    .filter(id => !sharedChoiceIds.has(id))
    .map(id => ({ id, mark: id, name: agentToolNames[id], prompt: id })),
]

function setupDocs(prompt: string, origin: string, version: string) {
  const locale = document.documentElement.lang
  const prefix = /^(zh-Hans|zh-Hant|es|fr|de|ko|ja)$/.test(locale) ? `/${locale}` : ""
  const path = prompt === "webhook" ? "blocks/webhooks" : `setup/${prompt}`
  return `${siteUrl}${prefix}/docs/v${version}/${path}#swb=${encodeURIComponent(origin)}`
}

export function AgentSetup({ agents }: { agents: Agent[] }) {
  const setup = useQuery({
    queryKey: ["agent-setup"],
    queryFn: ({ signal }) => requestJson("/api/agents/setup",
      (value): value is { public_origin: string | null; docs_version: string; prompts: Record<string, string> } => isObject(value)
        && (value.public_origin === null || typeof value.public_origin === "string")
        && typeof value.docs_version === "string" && /^\d+\.\d+$/.test(value.docs_version)
        && isObject(value.prompts) && Object.values(value.prompts).every((prompt) => typeof prompt === "string"), { signal }),
  })
  const connections = useQueries({ queries: connectionPlatforms.map(connectionQuery) })
  const publicOrigin = setup.data?.public_origin ?? location.origin
  const registered = new Set(agents.filter(agent => agent.type !== "pending").map(agent =>
    agent.type === "captain" ? "capy-captain" : agent.type === "dot" ? "dots" :
      agent.type === "routine" && agent.logo === "claude" ? "claude-project" : agent.logo))
  for (const connection of connections) {
    if (connection.data?.state === "connected"
      && (connection.data.platform !== "webhook" || connection.data.details?.webhooks.length)) registered.add(connection.data.platform)
  }

  async function copy({ id, prompt }: (typeof choices)[number]) {
    const text = setup.data?.prompts[prompt]
    if (!text) return
    try {
      const content = prompt === "coding-agent" ? selectCodingAgents(text, [id]) : text
      await navigator.clipboard.writeText(personalizeSwb(content.trim(), publicOrigin))
      toast.success("Prompt copied")
    } catch {
      toast.error("Copy failed")
    }
  }

  return (
    <section className="border-b pb-4" aria-labelledby="connect-agent">
      <h2 id="connect-agent" className="text-heading-md">Connect an agent</h2>
      <ul className="mt-3 grid grid-cols-2 gap-x-4 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
        {choices.map((choice) => {
          const { id, mark, name, prompt } = choice
          return (
            <li key={id} className="flex min-w-0 flex-col justify-between gap-2 border-b py-2.5">
              <div className="flex min-w-0 items-center gap-2 text-label-sm">
                {id === "capy-captain" ? <img src={captain} alt="" className="size-6 shrink-0 rounded-md object-cover" /> : <LogoTile kind={mark} />}
                <span className="wrap-anywhere">{name}</span>
                {(registered.has(id) || id === "gemini-cli" && registered.has("gemini")
                  || id === "grok-bot" && registered.has("grok-routine")) &&
                  <span className="ms-auto text-muted-foreground" title="Registered"><Check aria-label="Registered" role="img" className="size-4" /></span>}
              </div>
              <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <Button variant="outline" size="sm" className="min-h-8 px-2" aria-label={`Copy ${name} setup prompt`}
                  disabled={!setup.data?.prompts[prompt]} onClick={() => void copy(choice)}><Copy aria-hidden /> Copy prompt</Button>
                <a href={setup.data && setupDocs(prompt, publicOrigin, setup.data.docs_version)} aria-label={`${name} setup guide`}
                  className="text-caption text-muted-foreground underline-offset-2 hover:underline" target="_blank" rel="noreferrer">Guide</a>
              </div>
            </li>
          )
        })}
      </ul>
    </section>
  )
}

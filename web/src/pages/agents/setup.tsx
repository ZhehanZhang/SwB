import { useQueries, useQuery } from "@tanstack/react-query"
import { Check } from "lucide-react"
import { toast } from "sonner"
import { appGroups as siteAppGroups } from "../../../../site/lib/app-groups"
import { setupChoices } from "../../../../site/lib/setup-picker"
import { personalizeSwb, siteUrl } from "../../../../site/lib/urls"
import { isConnectionPlatform } from "@/app/navigation"
import { LogoTile } from "@/components/logo-tile"
import { appGroups } from "@/i18n/app-groups"
import { isObject, requestJson } from "@/lib/api"
import { connectionQuery } from "@/lib/connections"
import { useLocale, useT } from "../../i18n"
import type { Locale } from "../../i18n/locales"
import type { Agent } from "./data"

const connectionPlatforms = setupChoices.flatMap(({ id }) => isConnectionPlatform(id) ? [id] : [])
const nativeAdeGuides = new Set(["maestro", "muse-code", "orca", "vibe-kanban"])
const groupEntries = { firstPartyAgents: siteAppGroups.firstParty, thirdPartyAgents: siteAppGroups.thirdParty, chatPlatformsEvents: siteAppGroups.chatEvents }
const choiceGroups = appGroups.map(group => ({
  group,
  choices: groupEntries[group].map(([name, slug, mark, prompt]) => ({ id: prompt === "webhook" ? prompt : slug, mark, name, prompt })),
}))
type Choice = (typeof choiceGroups)[number]["choices"][number]

function setupDocs(prompt: string, origin: string, version: string, locale: Locale) {
  const prefix = locale === "en" ? "" : `/${locale}`
  const path = prompt === "webhook" ? "blocks/webhooks" : `setup/${prompt}`
  const docs = nativeAdeGuides.has(prompt) ? "docs" : `docs/v${version}`
  return `${siteUrl}${prefix}/${docs}/${path}#swb=${encodeURIComponent(origin)}`
}

export function AgentSetup({ agents }: { agents: Agent[] }) {
  const t = useT()
  const { locale } = useLocale()
  const setup = useQuery({
    queryKey: ["agent-setup"],
    queryFn: ({ signal }) => requestJson("/api/agents/setup",
      (value): value is { public_origin: string | null; docs_version: string; prompts: Record<string, string>; local_drivers?: string[] } => isObject(value)
        && (value.public_origin === null || typeof value.public_origin === "string")
        && typeof value.docs_version === "string" && /^\d+\.\d+$/.test(value.docs_version)
        && isObject(value.prompts) && Object.values(value.prompts).every((prompt) => typeof prompt === "string")
        && (value.local_drivers === undefined || Array.isArray(value.local_drivers) && value.local_drivers.every(id => typeof id === "string")), { signal }),
  })
  const connections = useQueries({ queries: connectionPlatforms.map(connectionQuery) })
  const publicOrigin = setup.data?.public_origin ?? location.origin
  const registered = new Set(agents.filter(agent => agent.type !== "pending").map(agent =>
    agent.type === "captain" ? "capy-captain" : agent.type === "dot" ? "dots" :
      agent.type === "routine" && agent.logo === "claude" ? "claude-project" : agent.logo))
  for (const id of setup.data?.local_drivers ?? []) registered.add(id)
  for (const connection of connections) {
    if (connection.data?.state === "connected"
      && (connection.data.platform !== "webhook" || connection.data.details?.webhooks.length)) registered.add(connection.data.platform)
  }

  async function copy({ prompt }: Choice) {
    const text = setup.data?.prompts[prompt]
    if (!text) return
    try {
      await navigator.clipboard.writeText(personalizeSwb(text.trim(), publicOrigin))
      toast.success(t("agents.setup.copied"))
    } catch {
      toast.error(t("agents.setup.copyFailed"))
    }
  }

  return (
    <section className="mt-10 border-t pt-6" aria-labelledby="connect-agent">
      <h2 id="connect-agent" className="text-heading-md">{t("agents.setup.heading")}</h2>
      {choiceGroups.map(({ group, choices }) => (
        <section key={group} className="mt-4" aria-labelledby={`connect-${group}`}>
          <h3 id={`connect-${group}`} className="text-label-sm">{t(`appGroups.${group}`)}</h3>
          <ul className="grid grid-cols-2 gap-x-4 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
            {choices.map((choice) => {
              const { id, mark, name, prompt } = choice
              const label = id === "webhook" ? t("agents.setup.webhooks") : name
              return (
                <li key={id} className="group relative border-b">
                  <button type="button" className="flex min-h-12 w-full min-w-0 items-center gap-2 py-2.5 text-start text-label-sm hover:bg-surface-sunken focus-visible:outline-2 disabled:opacity-50"
                    aria-label={t("agents.setup.copyNamed", { name: label })} disabled={!setup.data?.prompts[prompt]} onClick={() => void copy(choice)}>
                    <LogoTile kind={id === "capy-captain" ? "captain" : mark} />
                    <span className="wrap-anywhere">{label}</span>
                    {(registered.has(id) || id === "antigravity-cli" && (registered.has("gemini-cli") || registered.has("gemini"))
                      || id === "grok-bot" && registered.has("grok-routine")) &&
                      <span className="ms-auto text-muted-foreground" title={t("agents.list.registered")}><Check aria-label={t("agents.list.registered")} role="img" className="size-4" /></span>}
                  </button>
                  <a href={setup.data && setupDocs(prompt, publicOrigin, setup.data.docs_version, locale)} aria-label={t("agents.setup.namedGuide", { name: label })}
                    className="absolute end-2 top-1/2 -translate-y-1/2 bg-background text-caption text-muted-foreground underline-offset-2 opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 hover:underline" target="_blank" rel="noreferrer">{t("agents.setup.guide")}</a>
                </li>
              )
            })}
          </ul>
        </section>
      ))}
    </section>
  )
}

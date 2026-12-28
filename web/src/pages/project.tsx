import { useQuery } from "@tanstack/react-query"
import { ChevronRight, Copy, ScrollText } from "lucide-react"
import { Link, useParams, useSearchParams } from "react-router-dom"
import { toast } from "sonner"
import { PRODUCT_NAME } from "@/app/brand"
import { usePageTitle } from "@/app/page-title"
import { Actor } from "@/components/console/actor"
import { ChannelModeTable } from "@/components/console/channel-mode-table"
import { Time } from "@/components/time"
import { Lamp } from "@/components/console/lamp"
import { DataState } from "@/components/data-state"
import { LogoTile } from "@/components/logo-tile"
import { Button } from "@/components/ui/button"
import { formatServerMessage, type MessageKey, type Translator } from "@/i18n/runtime"
import { channelModesQuery } from "@/lib/channel-modes"
import { consoleIdentity } from "@/lib/console-identity"
import { displayReference } from "@/lib/display-reference"
import {
  boardStateLabel, coordinatorQuery, endpointLabel, projectBoardQuery,
  type Endpoint, type ProjectBoard, type ProjectRoute,
} from "@/pages/overview/data"
import { useFormat, useT } from "../i18n"

function CopyPrompt() {
  const t = useT()
  const prompt = useQuery(coordinatorQuery)
  const copy = async () => {
    if (!prompt.data) {
      const result = await prompt.refetch()
      if (result.isError) toast.error(t("project.prompt.tryAgain"))
      return
    }
    try {
      await navigator.clipboard.writeText(prompt.data)
      toast.success(t("project.prompt.copied"))
    } catch {
      toast.error(t("project.prompt.tryAgain"))
    }
  }
  return (
    <Button variant="outline" size="sm" disabled={prompt.isPending || prompt.isFetching} onClick={() => void copy()}>
      <Copy aria-hidden /> {t(prompt.isError ? "project.prompt.reload" : "project.prompt.copy")}
    </Button>
  )
}

function ProjectTime({ value, className, withTime = false, separated = false }: {
  value: string
  className?: string
  withTime?: boolean
  separated?: boolean
}) {
  const t = useT()
  const format = useFormat()
  const valid = Number.isFinite(Date.parse(value))
  const date = valid ? format.date(value, { month: "short", day: "numeric" }) : t("project.date.invalid")
  const label = withTime ? t("project.date.dateTime", {
    date,
    time: valid ? format.time(value, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }) : date,
  }) : date
  return <time dateTime={value} className={className}>{separated && /* i18n-literal */ ", "}{label}</time>
}

function ProjectFacts({ data }: { data: ProjectBoard }) {
  const t = useT()
  const format = useFormat()
  const project = data.project
  const facts = [
    { label: t("project.facts.turnCap"), value: project.turn_cap == null
      ? t("project.facts.off") : format.number(project.turn_cap, { useGrouping: false }) },
    { label: t("project.facts.memory"), value: t.plural("project.facts.noteCount", project.memory_count,
      { count: format.number(project.memory_count, { useGrouping: false }) }) },
    ...(project.created_at ? [{ label: t("project.facts.created"), value: <ProjectTime value={project.created_at} /> }] : []),
  ]
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 lg:min-h-9">
      <div className="flex w-full min-w-0 flex-wrap items-center gap-x-8 gap-y-2 lg:w-auto">
        <nav aria-label={t("project.breadcrumb")} className="hidden items-center gap-2 text-body-sm lg:flex">
          <Link to="/" className="rounded-sm text-muted-foreground hover:underline">{PRODUCT_NAME}</Link>
          <ChevronRight aria-hidden className="size-3.5 text-subtle-foreground" />
          <span aria-current="page" className="font-mono text-mono-sm">{project.slug}</span>
        </nav>
        <dl className="flex w-full flex-col gap-x-8 gap-y-1.5 text-body-sm lg:w-auto lg:flex-row">
          {facts.map(({ label, value }) => (
            <div key={label} className="flex justify-between gap-2">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="font-mono text-mono-sm">{value}</dd>
            </div>
          ))}
        </dl>
        {project.archived && <span className="text-body-sm text-muted-foreground">{t("project.facts.archived")}</span>}
      </div>
      <CopyPrompt />
    </div>
  )
}

function RoutePoint({ endpoint, mode, short = false }: {
  endpoint: Endpoint
  mode: "intake" | "route" | "sink"
  short?: boolean
}) {
  const t = useT()
  const color = { intake: "bg-cord-intake", route: "bg-cord-route", sink: "bg-cord-sink" }[mode]
  const label = endpointLabel(t, endpoint)
  const detail = formatServerMessage(t, endpoint.detail, endpoint.detail_key, endpoint.detail_args)
  return (
    <span className="flex min-w-0 items-center gap-2" title={detail ?? label}>
      <span aria-hidden className={`size-1.5 shrink-0 rounded-full ${color}`} />
      <LogoTile kind={endpoint.kind} avatarUrl={endpoint.avatar_url ?? null} className="size-5" />
      <span className={`truncate ${mode !== "route" && "font-mono text-mono-sm"}`}>
        {short ? endpointLabel(t, endpoint, true) : label}
      </span>
    </span>
  )
}

function projectActor(t: Translator, actor: Endpoint | null) {
  if (!actor) return null
  return consoleIdentity(actor.identity ?? { source: actor.kind, name: endpointLabel(t, actor) }, t)
}

function ProjectRoutes({ routes }: { routes: ProjectRoute[] }) {
  const t = useT()
  return (
    <section aria-labelledby="project-routes-heading">
      <h2 id="project-routes-heading" className="text-heading-md">{t("project.routes.heading")}</h2>
      {routes.length > 0 && (
        <>
          <table className="mt-1 hidden w-full table-fixed text-left text-body-sm lg:table">
            <thead className="text-muted-foreground">
              <tr className="border-b border-border">
                <th scope="col" className="w-47/200 py-2 pr-3 font-normal">{t("project.routes.from")}</th>
                <th scope="col" className="w-19/50 py-2 pr-3 font-normal">{t("project.routes.to")}</th>
                <th scope="col" className="py-2 pr-3 font-normal">{t("project.routes.setBy")}</th>
                <th scope="col" className="w-4"><span className="sr-only">{t("project.routes.status")}</span></th>
              </tr>
            </thead>
            <tbody>
              {routes.map((route) => {
                const by = projectActor(t, route.by)
                return <tr key={route.id} className="h-row border-b border-border">
                  <td className="py-2 pr-3"><RoutePoint endpoint={route.from} mode={route.direction === "reply" ? "route" : "intake"} /></td>
                  <td className="py-2 pr-3" title={formatServerMessage(t, route.delivery, route.delivery_key, route.delivery_args) ?? undefined}>
                    <div className="flex items-center gap-2">
                      <RoutePoint endpoint={route.to} mode={route.direction === "reply" ? "sink" : "route"} />
                      {route.direction === "reply" && <span className="shrink-0 text-muted-foreground">{t("project.routes.threadReply")}</span>}
                    </div>
                  </td>
                  <td className="py-2 pr-3">
                    <Actor identity={by}>
                      {route.at && <ProjectTime value={route.at} withTime separated={Boolean(by)} />}
                    </Actor>
                  </td>
                  <td className="text-right">{route.state && <Lamp state={route.state} label={boardStateLabel(t, route.state, route)} />}</td>
                </tr>
              })}
            </tbody>
          </table>
          <ul className="mt-1 lg:hidden">
            {routes.map((route) => {
              const by = projectActor(t, route.by)
              return <li key={route.id} className="space-y-1 border-b border-border py-2.5" title={formatServerMessage(t, route.delivery, route.delivery_key, route.delivery_args) ?? undefined}>
                <div className="flex items-center gap-2">
                  <RoutePoint endpoint={route.from} mode={route.direction === "reply" ? "route" : "intake"} short />
                  <ChevronRight aria-hidden className="size-3.5 shrink-0 text-subtle-foreground" />
                  <RoutePoint endpoint={route.to} mode={route.direction === "reply" ? "sink" : "route"} short />
                </div>
                {(by || route.at || route.direction === "reply") && (
                  <p className="flex flex-wrap items-center gap-x-2 text-body-sm text-muted-foreground">
                    {route.direction === "reply" && <span>{t("project.routes.threadReply")}</span>}
                    <Actor identity={by}>
                      {route.at && <ProjectTime value={route.at} separated={Boolean(by)} />}
                    </Actor>
                  </p>
                )}
              </li>
            })}
          </ul>
        </>
      )}
    </section>
  )
}

const historyActions: Record<string, MessageKey> = {
  route_set: "project.history.routeSet",
  route_remove: "project.history.routeRemoved",
  connect_redeem: "project.history.clientConnected",
  delegate: "project.history.delegated",
  reply: "project.history.replied",
}

const historyOutcomes: Partial<Record<string, MessageKey>> = {
  duplicate: "project.history.result.duplicate",
  dropped: "project.history.result.dropped",
  error: "project.history.result.error",
  failed: "project.history.result.failed",
  queued: "project.history.result.queued",
  refused: "project.history.result.refused",
}

function ProjectHistory({ data }: { data: ProjectBoard }) {
  const t = useT()
  const search = new URLSearchParams({ project: data.project.slug })
  function summarize(row: ProjectBoard["history"][number]) {
    const fallback = row.action.replaceAll("_", " ")
    const action = Object.hasOwn(historyActions, row.action) ? t(historyActions[row.action], { protocol: "MCP" })
      : `${fallback.charAt(0).toUpperCase()}${fallback.slice(1)}`
    const destination = formatServerMessage(t, row.destination, row.destination_key, row.destination_args)
    const summary = row.destination === "core" ? action : t("project.history.destination", { action, destination })
    const status = Object.hasOwn(historyOutcomes, row.outcome) ? historyOutcomes[row.outcome] : undefined
    return displayReference(row.outcome === "ok" ? summary : t("project.history.outcome", { summary, outcome: status ? t(status) : row.outcome }))
  }
  return (
    <section aria-labelledby="project-history-heading">
      <header className="flex items-center justify-between gap-3">
        <h2 id="project-history-heading" className="text-heading-md">{t("project.history.heading")}</h2>
        <Button asChild variant="ghost" size="sm">
          <Link to={`/audit?${search}`}><ScrollText aria-hidden /> {t("project.history.audit")}</Link>
        </Button>
      </header>
      {data.history.length > 0 && (
        <>
          <table className="mt-1 hidden w-full table-fixed text-left text-body-sm lg:table">
            <thead className="text-muted-foreground">
              <tr className="border-b border-border">
                <th scope="col" className="w-31/200 py-2 pr-3 font-normal">{t("project.history.when")}</th>
                <th scope="col" className="w-47/200 py-2 pr-3 font-normal">{t("project.history.who")}</th>
                <th scope="col" className="py-2 font-normal">{t("project.history.what")}</th>
              </tr>
            </thead>
            <tbody>
              {data.history.map((row) => (
                <tr key={row.id} className="h-row border-b border-border">
                  <td className="py-2 pr-3 font-mono text-mono-sm text-muted-foreground">{row.at && <ProjectTime value={row.at} withTime />}</td>
                  <td className="py-2 pr-3"><Actor identity={projectActor(t, row.by)} /></td>
                  <td className="py-2 wrap-anywhere">{summarize(row)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <ul className="mt-1 lg:hidden">
            {data.history.map((row) => (
              <li key={row.id} className="space-y-1 border-b border-border py-2.5">
                <p className="wrap-anywhere">{summarize(row)}</p>
                <p className="flex flex-wrap gap-x-3 text-body-sm text-muted-foreground">
                  {row.at && <ProjectTime value={row.at} withTime />}
                  <Actor identity={projectActor(t, row.by)} />
                </p>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  )
}

function ProjectActivity({ data }: { data: ProjectBoard }) {
  const t = useT()
  const format = useFormat()
  const search = new URLSearchParams({ scope: data.project.scope })
  return (
    <div className="min-w-0 space-y-8 lg:space-y-9">
      <section aria-labelledby="project-conversations-heading">
        <h2 id="project-conversations-heading" className="text-heading-md">{t("project.activity.openConversations")}</h2>
        {data.conversations.length > 0 && (
          <ul className="mt-2">
            {data.conversations.map(({ handle, endpoint, title, title_key, title_args, at }) => (
              <li key={handle} className="border-b border-border">
                <Link to={`/inbox/${encodeURIComponent(handle)}`} className="block py-2.5 hover:bg-muted">
                  <div className="flex min-w-0 items-center gap-2">
                    <LogoTile kind={endpoint.kind} avatarUrl={endpoint.avatar_url ?? null} className="size-5" />
                    <span className="truncate text-label-sm">{endpointLabel(t, endpoint)}</span>
                    <Time value={at} className="ml-auto shrink-0" />
                  </div>
                  <div className="mt-0.5 truncate text-body-sm text-muted-foreground">
                    {displayReference(formatServerMessage(t, title, title_key, title_args) || handle)}
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section aria-labelledby="project-memory-heading">
        <header className="flex items-center justify-between gap-3">
          <h2 id="project-memory-heading" className="text-heading-md">{t("project.facts.memory")}</h2>
          <Button asChild variant="ghost" size="sm">
            <Link to={`/memory?${search}`}><ChevronRight aria-hidden /> {t("project.activity.allMemory",
              { count: format.number(data.project.memory_count, { useGrouping: false }) })}</Link>
          </Button>
        </header>
        {data.memory.length > 0 && (
          <ul className="mt-1.5">
            {data.memory.map((note) => {
              const by = projectActor(t, note.by)
              return <li key={note.id} className="border-b border-border">
                <Link
                  to={`/memory?${search}&${new URLSearchParams({ id: note.id })}`}
                  className="flex items-center justify-between gap-4 py-2.5 hover:bg-muted"
                  title={note.title}
                >
                  <span className="truncate font-mono text-mono-sm">{note.key ?? note.id}</span>
                  <Actor identity={by} compact className="text-body-sm text-muted-foreground">
                    {note.updated_at && <ProjectTime value={note.updated_at} separated={Boolean(by)} />}
                  </Actor>
                </Link>
              </li>
            })}
          </ul>
        )}
      </section>
    </div>
  )
}

function ProjectModes({ slug }: { slug: string }) {
  const t = useT()
  const format = useFormat()
  const result = useQuery(channelModesQuery)
  if (result.isPending) return <DataState kind="loading" />
  if (result.isError) return <DataState kind="error" message={t("project.modes.unavailable")} onRetry={() => void result.refetch()} />
  const rows = result.data?.spaces.filter(row => row.project === slug) ?? []
  if (!result.data || rows.length === 0) return <DataState kind="empty" message={t("project.modes.empty", { count: format.number(0) })} />
  return <ChannelModeTable key={slug} label={t("project.modes.label")} rows={rows} status={result.data} />
}

export function ProjectPage() {
  const t = useT()
  const { slug = "" } = useParams()
  const [search, setSearch] = useSearchParams()
  const showModes = search.get("tab") === "modes"
  const board = useQuery(projectBoardQuery(slug))
  usePageTitle(board.data?.project.name)
  if (board.isPending) return <DataState kind="loading" message={t("project.loading")} />
  if (board.isError) return <DataState kind="error" message={t("project.unavailable")} onRetry={() => void board.refetch()} />
  const data = board.data
  return (
    <div>
      <ProjectFacts data={data} />
      <nav aria-label={t("project.tabs.label")} className="mt-5 flex border-b">
        {([["overview", "project.tabs.overview"], ["modes", "project.modes.label"]] as const).map(([tab, label]) => {
          const selected = showModes === (tab === "modes")
          return <button key={tab} type="button" aria-current={selected ? "page" : undefined}
            className={`border-b-2 px-3 py-2 text-body-sm ${selected ? "border-primary text-foreground" : "border-transparent text-muted-foreground hover:text-foreground"}`}
            onClick={() => setSearch(previous => {
              const next = new URLSearchParams(previous)
              if (tab === "modes") next.set("tab", "modes")
              else next.delete("tab")
              return next
            })}>{t(label)}</button>
        })}
      </nav>
      {showModes ? <ProjectModes slug={data.project.slug} /> : <div className="mt-7 grid min-w-0 gap-x-12 gap-y-8 lg:mt-10 lg:grid-cols-overview-split">
        <div className="min-w-0 space-y-8 lg:space-y-9">
          <ProjectRoutes routes={data.routes} />
          <ProjectHistory data={data} />
        </div>
        <ProjectActivity data={data} />
      </div>}
    </div>
  )
}

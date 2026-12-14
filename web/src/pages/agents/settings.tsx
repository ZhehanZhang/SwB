import { useState, type FormEvent, type ReactNode } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "react-router-dom"
import { toast } from "sonner"
import { Actor } from "@/components/console/actor"
import { ConfirmAction } from "@/components/console/confirm-action"
import { CopyButton } from "@/components/copy-button"
import { Input } from "@/components/field"
import { Time } from "@/components/time"
import { Button } from "@/components/ui/button"
import { Select } from "@/components/ui/select"
import { isObject, requestJson, sessionQuery } from "@/lib/api"
import { channelModesQuery, modeKey, modeTargetsQuery, saveChannelMode, type ModeChanges, type ModeRow } from "@/lib/channel-modes"
import { ModeMenu, modeOptions, rowName } from "@/components/console/channel-mode-row"
import { consoleIdentity } from "@/lib/console-identity"
import { targetIdentity } from "@/lib/target-identity"
import { useFormat, useT } from "../../i18n"
import { auditText } from "../audit/events"
import { agentDetailKey, agentKindLabels, agentListKey, memoryRecallLevels, memorySaveLevels, type Agent, type AgentDetail, type AgentRoute, type MemoryLevels } from "./data"

const row = "grid min-h-row grid-cols-settings items-center gap-x-3 border-b py-2 text-body-sm"

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="mt-6 first:mt-2">
      <h3 className="mb-1 text-heading-sm font-semibold">{title}</h3>
      {children}
    </section>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return <div className={row}><span className="text-muted-foreground">{label}</span><div className="min-w-0 wrap-anywhere">{children}</div></div>
}

const accessKinds = ["scopes", "tools", "targets"] as const
type AccessKind = typeof accessKinds[number]
type AgentAccess = Partial<Record<AccessKind, string[] | null>> & {
  source?: Partial<Record<AccessKind, string | null>>
  owner_access?: boolean
  owner_access_source?: string | null
  owner_access_applies?: boolean
}
const accessLabels = { scopes: "agents.access.scopes", tools: "agents.access.tools", targets: "agents.access.targets" } as const

function listValue(text: string) {
  const items = text.split(/[,\s]+/).map(item => item.trim()).filter(Boolean)
  return items.length ? items : null
}

function agentName(agent: Agent, detail: AgentDetail) {
  return detail.keys[0]?.agent ?? agent.reference
}

export function AgentSettings({ agent, detail }: { agent: Agent; detail: AgentDetail }) {
  const t = useT()
  const format = useFormat()
  const client = useQueryClient()
  const navigate = useNavigate()
  const session = useQuery(sessionQuery)
  const csrf = session.data?.csrf ?? null
  const identity = consoleIdentity(agent.registered_by, t)
  const refresh = () => Promise.all([
    client.invalidateQueries({ queryKey: agentListKey }), client.invalidateQueries({ queryKey: agentDetailKey }),
  ])
  const post = (path: string, body?: unknown) => requestJson(path, (value): value is Record<string, unknown> => isObject(value),
    { method: "POST", csrf, ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }) })
  const saved = { onSuccess: async () => { toast.success(t("agents.settings.saved")); await refresh() }, onError: () => toast.error(t("agents.settings.saveFailed")) }
  const visibility = useMutation({ mutationFn: (value: string) => post("/api/visibility", { resource: agent.visibility_resource, visibility: value }), ...saved })
  const primary = useMutation({
    mutationFn: () => post(`/api/routines/${encodeURIComponent(agent.reference)}/primary?${new URLSearchParams({ block: agent.block ?? "" })}`), ...saved,
  })
  const leave = { onSuccess: async () => { toast.success(t("agents.settings.removed")); await refresh(); void navigate("/agents", { replace: true }) },
    onError: () => toast.error(t("agents.settings.removeFailed")) }
  const removeRoutine = useMutation({
    mutationFn: () => post(`/api/${agent.grok ? "grok-routines" : "routines"}/${encodeURIComponent(agent.reference)}/remove?${new URLSearchParams({ block: agent.block ?? "" })}`), ...leave,
  })
  const revoke = useMutation({
    mutationFn: (id: string) => post(`/api/pairing/keys/${encodeURIComponent(id)}/revoke`),
    onSuccess: async (_, id) => {
      toast.success(t("agents.tokens.revoked"))
      await refresh()
      if (agent.type === "key" && agent.reference === id) void navigate("/agents", { replace: true })
    },
    onError: () => toast.error(t("agents.tokens.revokeFailed")),
  })
  const send = (path: string, method: string, body?: unknown) => requestJson(path, (value): value is Record<string, unknown> => isObject(value),
    { method, csrf, ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }) })
  const mailbox = agent.type === "key" || agent.type === "mailbox" ? agentName(agent, detail) : null
  const [name, setName] = useState(mailbox ?? "")
  const rename = useMutation({
    mutationFn: () => post(`/api/agents/${encodeURIComponent(mailbox ?? "")}/rename`, { name: name.trim() }),
    onSuccess: async () => { toast.success(t("agents.settings.saved")); await refresh(); void navigate("/agents", { replace: true }) },
    onError: () => toast.error(t("agents.settings.saveFailed")),
  })
  const targets = useQuery({ ...modeTargetsQuery, enabled: mailbox !== null })
  const projects = useQuery({ queryKey: ["agent-route-projects"], enabled: mailbox !== null,
    queryFn: ({ signal }) => requestJson("/api/projects", (value): value is { projects: { slug: string; name: string }[] } =>
      isObject(value) && Array.isArray(value.projects), { signal }) })
  const [routeProject, setRouteProject] = useState("")
  const [routeTarget, setRouteTarget] = useState("")
  const addRoute = useMutation({
    mutationFn: () => {
      const target = targets.data?.find(row => row.address === routeTarget)
      if (!target) throw new Error("target")
      const destination = target.block ?? target.kind
      return send("/api/routes", "POST", { destination, agent: mailbox, project: routeProject || null,
        target: { [target.kind === "agent" ? "agent" : target.kind]: target.id } })
    },
    ...saved,
  })
  const removeRoute = useMutation({ mutationFn: (route: AgentRoute) => send(`/api/routes/${encodeURIComponent(String(route.id))}`, "DELETE"), ...saved })
  const [accessKey, setAccessKey] = useState<string>()
  const [accessProject, setAccessProject] = useState("")
  const access = useMutation({
    mutationFn: () => send("/api/pairing/codes", "POST", { agent: mailbox, project: accessProject || null, client: null }),
    onError: () => toast.error(t("agents.settings.saveFailed")),
  })
  const modes = useQuery(channelModesQuery)
  const addresses = new Set([agent.address, mailbox && ["agent", mailbox].join(String.fromCharCode(58)), mailbox, ...(agent.slugs ?? [])]
    .filter((value): value is string => !!value).map(value => value.toLowerCase()))
  const channels = (modes.data?.spaces ?? []).filter(row => row.target && addresses.has(row.target.toLowerCase()))
  const mode = useMutation({
    mutationFn: ({ row, value }: { row: ModeRow; value: ModeChanges["mode"] }) => saveChannelMode(row, { mode: value }, csrf),
    onSuccess: async () => { toast.success(t("agents.settings.saved")); await client.invalidateQueries({ queryKey: channelModesQuery.queryKey }) },
    onError: () => toast.error(t("agents.settings.saveFailed")),
  })
  const wakes = detail.routines.filter(routine => routine.primary && (agent.type === "key" || agent.type === "mailbox"))
  const aliasTarget = agent.address ?? (mailbox ? ["agent", mailbox].join(String.fromCharCode(58)) : undefined)
  const [alias, setAlias] = useState("")
  const addAlias = useMutation({
    mutationFn: () => send("/api/aliases", "POST", { alias: alias.trim().toLowerCase(), target: aliasTarget }),
    onSuccess: async () => { setAlias(""); toast.success(t("agents.settings.saved")); await refresh() },
    onError: () => toast.error(t("agents.settings.saveFailed")),
  })
  const removeAlias = useMutation({ mutationFn: (value: string) => send(`/api/aliases/${encodeURIComponent(value)}`, "DELETE"), ...saved })
  const accessQuery = useQuery({ queryKey: ["agent-access", mailbox], enabled: mailbox !== null,
    queryFn: ({ signal }) => requestJson(`/api/agents/${encodeURIComponent(mailbox ?? "")}/access`, (value): value is AgentAccess => isObject(value), { signal }) })
  const [accessDraft, setAccessDraft] = useState<Partial<Record<AccessKind, string>>>({})
  const saveAccess = useMutation({
    mutationFn: () => send(`/api/agents/${encodeURIComponent(mailbox ?? "")}/access`, "PUT", Object.fromEntries(accessKinds
      .filter(kind => accessQuery.data?.source?.[kind] !== "config")
      .map(kind => [kind, listValue(accessDraft[kind] ?? (accessQuery.data?.[kind] ?? []).join(", "))]))),
    onSuccess: async () => { setAccessDraft({}); toast.success(t("agents.settings.saved")); await accessQuery.refetch(); await refresh() },
    onError: () => toast.error(t("agents.settings.saveFailed")),
  })
  const saveOwnerAccess = useMutation({
    mutationFn: (value: boolean) => send(`/api/agents/${encodeURIComponent(mailbox ?? "")}/access`, "PUT", { owner_access: value }),
    onSuccess: async () => { await accessQuery.refetch(); toast.success(t("agents.settings.saved")) },
    onError: () => toast.error(t("agents.settings.saveFailed")),
  })
  const memory = useMutation({
    mutationFn: (levels: Partial<MemoryLevels>) => send("/api/agents/memory", "PATCH", { agent: agentName(agent, detail), ...levels }), ...saved,
  })
  const caps = detail.fire_caps
  const burstInitial = String(caps?.burst?.count ?? "")
  const dailyInitial = String(caps?.daily ?? "")
  const [burstDraft, setBurstDraft] = useState<string>()
  const [dailyDraft, setDailyDraft] = useState<string>()
  const burstValue = burstDraft ?? burstInitial
  const dailyValue = dailyDraft ?? dailyInitial
  const saveCaps = useMutation({
    mutationFn: () => send(`/api/agents/${encodeURIComponent(agent.reference)}/fire-caps?${new URLSearchParams({ block: agent.block ?? "" })}`,
      "PUT", { burst_count: burstValue ? Number(burstValue) : null, daily: dailyValue ? Number(dailyValue) : null }),
    onSuccess: async () => { await saved.onSuccess(); setBurstDraft(undefined); setDailyDraft(undefined) },
    onError: saved.onError,
  })
  const busy = !csrf || memory.isPending || saveCaps.isPending || addAlias.isPending || removeAlias.isPending || saveAccess.isPending || saveOwnerAccess.isPending || mode.isPending || access.isPending || rename.isPending || addRoute.isPending || removeRoute.isPending || visibility.isPending || primary.isPending || removeRoutine.isPending || revoke.isPending
  const target = agent.visibility_resource
  const current = typeof agent.visibility === "string" ? agent.visibility : agent.visibility ? "custom" : undefined
  const options = [
    { value: "private", label: t("agents.visibility.private") }, { value: "shared", label: t("agents.visibility.shared") },
    ...(current === "custom" ? [{ value: "custom", label: format.list(agent.visibility as string[], { type: "unit" }) }] : []),
  ]
  const unroute = useMutation({
    mutationFn: () => Promise.all(detail.routes.map(route => send(`/api/routes/${encodeURIComponent(String(route.id))}`, "DELETE"))), ...leave,
  })
  const removable = agent.type === "routine" && agent.stored
  const unroutable = agent.type === "captain" && detail.routes.length > 0
  return (
    <div className="pb-mobile-tabbar md:pb-6">
      <Section title={t("agents.settings.details")}>
        <Row label={t("agents.field.kind")}>{t(agentKindLabels[agent.type], { protocol: "MCP" })}</Row>
        {agent.claude_project && <Row label={t("agents.field.claudeProject")}>{agent.claude_project}</Row>}
        {agent.type === "routine" && agent.name !== agent.reference && <Row label={t("agents.field.routine")}>{agent.reference}</Row>}
        {agent.routine_id && <Row label={t("agents.field.routineId")}><span className="font-mono text-mono-sm">{agent.routine_id}</span></Row>}
        {agent.address && <Row label={t("agents.field.address")}><span className="font-mono text-mono-sm">{agent.address}</span></Row>}
        <Row label={t("agents.field.projects")}>{format.list(agent.projects, { type: "unit" })}</Row>
        {(identity || agent.registered_at) && <Row label={t("agents.field.registeredBy")}>
          <Actor identity={identity}>{agent.registered_at && <>{identity && /* i18n-literal */ ", "}<Time value={agent.registered_at} /></>}</Actor>
        </Row>}
        <Row label={t("agents.field.lastSeen")}>
          {agent.last_seen && <Time value={agent.last_seen} />}
        </Row>
      </Section>
      {(target && current || agent.type === "routine") && <Section title={t("agents.settings.settings")}>
        {target && current && <Row label={t("agents.field.visibility")}>
          <Select label={t("agents.field.visibility")} options={options} value={current} disabled={busy}
            onValueChange={value => { if (value !== "custom" && value !== current) visibility.mutate(value) }} />
        </Row>}
        {agent.type === "routine" && <Row label={t("agents.routines.primary")}>
          <label className="inline-flex min-h-9 items-center">
            <input role="switch" type="checkbox" className="peer sr-only" aria-label={t("agents.routines.primary")}
              checked={!!agent.primary} disabled={busy || !agent.stored || agent.grok || !!agent.primary} onChange={() => primary.mutate()} />
            <span aria-hidden className="relative h-4.5 w-8 shrink-0 rounded-full border border-border-strong bg-muted before:absolute before:top-0.5 before:left-0.5 before:size-3 before:rounded-full before:bg-muted-foreground peer-checked:bg-foreground peer-checked:before:translate-x-3.5 peer-checked:before:bg-background peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-ring peer-disabled:opacity-45" />
          </label>
        </Row>}
        {caps && <form onSubmit={event => { event.preventDefault(); saveCaps.mutate() }}>
          <div className={row}>
            <label htmlFor="routine-burst-cap" className="text-muted-foreground">{t("agents.settings.burstWakes")}</label>
            <Input id="routine-burst-cap" type="number" min={1} max={2147483647} value={burstValue}
              placeholder={t("agents.settings.unlimited")} disabled={busy} onChange={event => setBurstDraft(event.currentTarget.value)} />
          </div>
          <div className={row}>
            <label htmlFor="routine-daily-cap" className="text-muted-foreground">{t("agents.settings.dailyWakes")}</label>
            <Input id="routine-daily-cap" type="number" min={1} max={2147483647} value={dailyValue}
              placeholder={t("agents.settings.unlimited")} disabled={busy} onChange={event => setDailyDraft(event.currentTarget.value)} />
          </div>
          <div className="flex justify-end py-2">
            <Button type="submit" variant="outline" size="sm" className="min-h-9"
              disabled={busy || burstValue === burstInitial && dailyValue === dailyInitial}>{t("console.save")}</Button>
          </div>
        </form>}
      </Section>}
      {detail.memory && <Section title={t("agents.settings.memory")}>
        <Row label={t("agents.memory.recall")}>
          <Select label={t("agents.memory.recall")} value={detail.memory.recall} disabled={busy}
            options={memoryRecallLevels.map(level => ({ value: level, label: t(`agents.memory.recall.${level}`) }))}
            onValueChange={value => { if (value !== detail.memory?.recall) memory.mutate({ recall: value as MemoryLevels["recall"] }) }} />
        </Row>
        <Row label={t("agents.memory.save")}>
          <Select label={t("agents.memory.save")} value={detail.memory.save} disabled={busy}
            options={memorySaveLevels.map(level => ({ value: level, label: t(level === "on-request" ? "agents.memory.save.onRequest" : `agents.memory.save.${level}`) }))}
            onValueChange={value => { if (value !== detail.memory?.save) memory.mutate({ save: value as MemoryLevels["save"] }) }} />
        </Row>
      </Section>}
      {mailbox !== null && <Section title={t("agents.settings.name")}>
        <form className={row} onSubmit={(event: FormEvent) => { event.preventDefault(); if (name.trim() && name.trim() !== mailbox) rename.mutate() }}>
          <label htmlFor="agent-name" className="text-muted-foreground">{t("agents.field.name")}</label>
          <div className="flex min-w-0 gap-2">
            <Input id="agent-name" value={name} onChange={event => setName(event.currentTarget.value)} disabled={busy} className="min-w-0 font-mono text-mono-sm" />
            <Button type="submit" variant="outline" size="sm" className="min-h-9" disabled={busy || !name.trim() || name.trim() === mailbox}>{t("console.save")}</Button>
          </div>
        </form>
        {!!agent.slugs?.length && <Row label={t("agents.field.slugs")}><span className="font-mono text-mono-sm">{format.list(agent.slugs, { type: "unit" })}</span></Row>}
        {(agent.aliases ?? []).map(value => <Row key={value} label={t("agents.field.alias")}>
          <span className="flex items-center justify-between gap-2"><span className="font-mono text-mono-sm">{value}</span>
            <ConfirmAction title={t("agents.routes.confirmRemove")} action={t("agents.routines.remove")} onConfirm={() => removeAlias.mutate(value)}>
              <Button variant="ghost" size="sm" className="px-0 text-destructive hover:bg-transparent hover:text-destructive" disabled={busy}>{t("agents.routines.remove")}</Button>
            </ConfirmAction></span>
        </Row>)}
        {aliasTarget && <form className={row} onSubmit={(event: FormEvent) => { event.preventDefault(); if (alias.trim()) addAlias.mutate() }}>
          <label htmlFor="agent-alias" className="text-muted-foreground">{t("agents.field.alias")}</label>
          <div className="flex min-w-0 gap-2">
            <Input id="agent-alias" value={alias} onChange={event => setAlias(event.currentTarget.value)} disabled={busy} className="min-w-0 font-mono text-mono-sm" />
            <Button type="submit" variant="outline" size="sm" className="min-h-9" disabled={busy || !alias.trim()}>{t("agents.routes.add")}</Button>
          </div>
        </form>}
      </Section>}
      {mailbox === null && aliasTarget && <Section title={t("agents.settings.name")}>
        {!!agent.slugs?.length && <Row label={t("agents.field.slugs")}><span className="font-mono text-mono-sm">{format.list(agent.slugs, { type: "unit" })}</span></Row>}
        {(agent.aliases ?? []).map(value => <Row key={value} label={t("agents.field.alias")}>
          <span className="flex items-center justify-between gap-2"><span className="font-mono text-mono-sm">{value}</span>
            <ConfirmAction title={t("agents.routes.confirmRemove")} action={t("agents.routines.remove")} onConfirm={() => removeAlias.mutate(value)}>
              <Button variant="ghost" size="sm" className="px-0 text-destructive hover:bg-transparent hover:text-destructive" disabled={busy}>{t("agents.routines.remove")}</Button>
            </ConfirmAction></span>
        </Row>)}
        <form className={row} onSubmit={(event: FormEvent) => { event.preventDefault(); if (alias.trim()) addAlias.mutate() }}>
          <label htmlFor="target-alias" className="text-muted-foreground">{t("agents.field.alias")}</label>
          <div className="flex min-w-0 gap-2">
            <Input id="target-alias" value={alias} onChange={event => setAlias(event.currentTarget.value)} disabled={busy} className="min-w-0 font-mono text-mono-sm" />
            <Button type="submit" variant="outline" size="sm" className="min-h-9" disabled={busy || !alias.trim()}>{t("agents.routes.add")}</Button>
          </div>
        </form>
      </Section>}
      {accessQuery.data && <Section title={t("agents.access.title")}>
        {accessQuery.data.owner_access_applies !== false && <Row label={t("agents.access.owner")}>
          <label className="inline-flex min-h-9 items-center">
            <input role="switch" type="checkbox" className="peer sr-only" aria-label={t("agents.access.owner")}
              checked={!!accessQuery.data.owner_access} disabled={busy || accessQuery.data.owner_access_source === "config"}
              onChange={event => saveOwnerAccess.mutate(event.currentTarget.checked)} />
            <span aria-hidden className="relative h-4.5 w-8 shrink-0 rounded-full border border-border-strong bg-muted before:absolute before:top-0.5 before:left-0.5 before:size-3 before:rounded-full before:bg-muted-foreground peer-checked:bg-foreground peer-checked:before:translate-x-3.5 peer-checked:before:bg-background peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-ring peer-disabled:opacity-45" />
          </label>
        </Row>}
        <form onSubmit={(event: FormEvent) => { event.preventDefault(); saveAccess.mutate() }}>
          {accessKinds.map(kind => {
            const fromConfig = accessQuery.data?.source?.[kind] === "config"
            const value = accessDraft[kind] ?? (accessQuery.data?.[kind] ?? []).join(", ")
            return <div key={kind} className={row}>
              <label htmlFor={`access-${kind}`} className="text-muted-foreground">{t(accessLabels[kind])}</label>
              {fromConfig ? <span className="font-mono text-mono-sm">{value}</span>
                : <Input id={`access-${kind}`} value={value} disabled={busy} className="min-w-0 font-mono text-mono-sm"
                  onChange={event => { const next = event.currentTarget.value; setAccessDraft(draft => ({ ...draft, [kind]: next })) }} />}
            </div>
          })}
          <div className="py-3"><Button type="submit" variant="outline" size="sm" className="min-h-9" disabled={busy || !Object.keys(accessDraft).length}>{t("console.save")}</Button></div>
        </form>
      </Section>}
      {(detail.routes.length > 0 || mailbox !== null) && <Section title={t("agents.settings.routes")}>
        {detail.routes.map(route => <Row key={route.id} label={route.project || t("agents.tokens.allProjects")}>
          <span className="flex items-center justify-between gap-2">
            <span className="min-w-0 wrap-anywhere">{route.target.name || route.target.id || route.destination}</span>
            <ConfirmAction title={t("agents.routes.confirmRemove")} action={t("agents.routines.remove")} onConfirm={() => removeRoute.mutate(route)}>
              <Button variant="ghost" size="sm" className="px-0 text-destructive hover:bg-transparent hover:text-destructive" disabled={busy}>{t("agents.routines.remove")}</Button>
            </ConfirmAction>
          </span>
        </Row>)}
        {mailbox !== null && <form className="flex flex-wrap items-center gap-2 py-3" onSubmit={(event: FormEvent) => { event.preventDefault(); if (routeTarget) addRoute.mutate() }}>
          <Select label={t("agents.routes.project")} value={routeProject} onValueChange={setRouteProject} disabled={busy}
            options={[{ value: "", label: t("agents.tokens.allProjects") }, ...(projects.data?.projects ?? []).map(p => ({ value: p.slug, label: p.name }))]} />
          <Select label={t("console.target")} value={routeTarget} onValueChange={setRouteTarget} disabled={busy}
            options={[{ value: "", label: t("console.target") }, ...(targets.data ?? []).filter(row => row.kind !== "agent" || row.id !== mailbox)
              .map(row => ({ value: row.address, label: targetIdentity(row).label }))]} />
          <Button type="submit" variant="outline" size="sm" className="min-h-9" disabled={busy || !routeTarget}>{t("agents.routes.add")}</Button>
        </form>}
      </Section>}
      {channels.length > 0 && modes.data && <Section title={t("agents.settings.channels")}>
        {channels.map(row => <Row key={modeKey(row)} label={rowName(row)}>
          <ModeMenu label={t("channelModes.modeForChannel", { name: rowName(row) })} value={row.mode} options={modeOptions(row, modes.data)}
            reset={false} disabled={busy} onChange={value => mode.mutate({ row, value })} />
        </Row>)}
      </Section>}
      {wakes.length > 0 && <Section title={t("agents.settings.wakes")}>
        {wakes.map(routine => <Row key={`${routine.block}:${routine.name}`} label={routine.project || t("agents.tokens.allProjects")}>
          {routine.claude_project || routine.name}
        </Row>)}
      </Section>}
      {detail.keys.length > 0 && <Section title={t("agents.tabs.tokens")}>
        {detail.keys.map(key => <div key={key.id}>
          <Row label={key.project || t("agents.tokens.allProjects")}>
            <span className="flex flex-wrap items-center justify-between gap-2">
              <span><span className="font-mono text-mono-sm">{key.id}</span>{key.created_at && <span className="text-muted-foreground">{t("agents.tokens.added")}<Time value={key.created_at} /></span>}</span>
              {mailbox !== null && <Button variant="ghost" size="sm" className="h-auto min-h-0 px-0 py-0 text-muted-foreground hover:bg-transparent hover:text-foreground" disabled={busy} aria-expanded={accessKey === key.id}
                onClick={() => { access.reset(); setAccessProject(key.project ?? ""); setAccessKey(accessKey === key.id ? undefined : key.id) }}>{t("agents.access.change")}</Button>}
            </span>
          </Row>
          {accessKey === key.id && <div className="flex flex-wrap items-center gap-2 border-b py-3">
            {access.data && (typeof access.data.code === "string" || typeof access.data.secret === "string") ? <>
              {typeof access.data.code === "string" ? <>
                <span className="font-mono text-mono-sm">{access.data.code}</span>
                <CopyButton text={access.data.code} label={t("agents.access.code")} />
              </> : <span>{t("agents.settings.saved")}</span>}
              <ConfirmAction title={t("agents.tokens.confirmRevoke", { id: key.id })} action={t("agents.tokens.revoke")}
                onConfirm={() => { setAccessKey(undefined); revoke.mutate(key.id) }}>
                <Button variant="ghost" size="sm" className="px-0 text-destructive hover:bg-transparent hover:text-destructive" disabled={busy}>{t("agents.tokens.revokeNamed", { id: key.id })}</Button>
              </ConfirmAction>
            </> : <>
              <Select label={t("agents.routes.project")} value={accessProject} onValueChange={setAccessProject} disabled={busy}
                options={[{ value: "", label: t("agents.tokens.allProjects") }, ...(projects.data?.projects ?? []).map(p => ({ value: p.slug, label: p.name }))]} />
              <Button variant="outline" size="sm" className="min-h-9" disabled={busy} onClick={() => access.mutate()}>{t("agents.access.create")}</Button>
            </>}
          </div>}
        </div>)}
      </Section>}
      {detail.audit.length > 0 && <Section title={t("agents.tabs.activity")}>
        <ul>{detail.audit.slice(0, 20).map(entry => <li key={entry.id} className="flex items-center justify-between gap-3 border-b py-2.5 text-body-sm">
          <span className="min-w-0 wrap-anywhere">{auditText(entry)}</span><Time value={entry.at} className="shrink-0 text-muted-foreground" />
        </li>)}</ul>
      </Section>}
      {(removable || unroutable || detail.keys.length > 0) && <section className="mt-6 border-t pt-3">
        <div className="flex flex-wrap gap-2">
          {unroutable && <ConfirmAction title={t("agents.routines.confirmRemove", { name: agent.name })} action={t("agents.routines.remove")} onConfirm={() => unroute.mutate()}>
            <Button variant="ghost" size="sm" className="px-0 text-destructive hover:bg-transparent hover:text-destructive" disabled={busy || unroute.isPending}>{t("agents.routines.remove")}</Button>
          </ConfirmAction>}
          {removable && <ConfirmAction title={t("agents.routines.confirmRemove", { name: agent.name })} action={t("agents.routines.remove")} onConfirm={() => removeRoutine.mutate()}>
            <Button variant="ghost" size="sm" className="px-0 text-destructive hover:bg-transparent hover:text-destructive" disabled={busy}>{t("agents.routines.removeNamed", { name: agent.name })}</Button>
          </ConfirmAction>}
          {detail.keys.map(key => <ConfirmAction key={key.id} title={t("agents.tokens.confirmRevoke", { id: key.id })} action={t("agents.tokens.revoke")} onConfirm={() => revoke.mutate(key.id)}>
            <Button variant="ghost" size="sm" className="px-0 text-destructive hover:bg-transparent hover:text-destructive" disabled={busy}>{t("agents.tokens.revokeNamed", { id: key.id })}</Button>
          </ConfirmAction>)}
        </div>
      </section>}
    </div>
  )
}

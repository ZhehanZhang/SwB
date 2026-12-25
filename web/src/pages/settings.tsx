import { useEffect, useState, type FormEvent } from "react"
import { queryOptions, useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query"
import { Apple, ChevronRight, ExternalLink, KeyRound, LogOut, Monitor, PanelsTopLeft, Smartphone, Terminal, X } from "lucide-react"
import { Link, useSearchParams } from "react-router-dom"
import { toast } from "sonner"
import { PRODUCT_NAME } from "@/app/brand"
import { connectionName, connectionPlatforms } from "@/app/navigation"
import { preloadOnTouch } from "@/app/route-pages"
import { ConnectionStatus } from "@/components/console/connection-status"
import { ConfirmAction } from "@/components/console/confirm-action"
import { Lamp } from "@/components/console/lamp"
import { CopyButton } from "@/components/copy-button"
import { DataState } from "@/components/data-state"
import { Field, Input } from "@/components/field"
import { LogoTile } from "@/components/logo-tile"
import { StatusDot } from "@/components/status-dot"
import { ThemePicker } from "@/components/theme-picker"
import { Button } from "@/components/ui/button"
import { ApiError, markSignedOut, requestJson, sessionQuery, SignedOutError } from "@/lib/api"
import { companionsQuery, connectionQuery, disconnectCompanion, pairCompanion } from "@/lib/connections"
import { consoleDocs } from "@/lib/console-docs"
import { deliverySettingsQuery, fileSettingsQuery, saveDeliverySettings, saveFileSettings, settingsQuery } from "@/lib/console-settings"
import { useIssueReport } from "@/lib/issue-report"
import { addPasskey, listPasskeys, removePasskey, supportsPasskeys } from "@/lib/owner-auth"
import { useFormat, useLocale, useT } from "../i18n"

const passkeysQuery = queryOptions({
  queryKey: ["passkeys"],
  queryFn: ({ signal }) => listPasskeys(signal),
})

const commands = ["swb up", "swb status", "swb log"] as const
const mcp = "MCP"
const rowClass = "grid min-h-row grid-cols-settings items-center gap-x-3 border-b text-body-sm"
const headingClass = "text-heading-md"
const bytesPerMb = 1_048_576
const secondsPerDay = 86_400
const fileFields = [
  ["max_bundle_bytes", "settings.files.bundleSize", bytesPerMb],
  ["max_file_bytes", "settings.files.fileSize", bytesPerMb],
  ["max_files", "settings.files.count", 1],
  ["retention_days", "settings.files.retention", 1],
  ["url_ttl_seconds", "settings.files.linkLifetime", 1],
] as const
type FileField = (typeof fileFields)[number][0]
const deviceIcons = new Map([
  ["darwin", Apple], ["macos", Apple], ["linux", Terminal], ["windows", PanelsTopLeft], ["win32", PanelsTopLeft],
  ["ios", Smartphone], ["android", Smartphone],
])

function DeviceIcon({ platform }: { platform: string }) {
  const Icon = deviceIcons.get(platform.toLowerCase()) ?? Monitor
  return (
    <span role="img" aria-label={platform}
      className="inline-grid size-6 shrink-0 place-items-center rounded-md border border-border bg-surface text-foreground dark:border-border-strong dark:bg-surface-sunken">
      <Icon aria-hidden className="size-3/4" />
    </span>
  )
}

function FileSettings({ csrf }: { csrf: string | null }) {
  const t = useT()
  const client = useQueryClient()
  const settings = useQuery(fileSettingsQuery)
  const [draft, setDraft] = useState<Partial<Record<FileField, string>>>({})
  const save = useMutation({
    mutationFn: (limits: Partial<Record<FileField, number>>) => saveFileSettings(limits, csrf),
    onMutate: () => client.cancelQueries({ queryKey: fileSettingsQuery.queryKey }),
    onSuccess: limits => {
      client.setQueryData(fileSettingsQuery.queryKey, limits)
      setDraft({})
    },
    onError: error => {
      if (!(error instanceof SignedOutError)) toast.error(t("settings.files.saveFailed"))
    },
  })
  const limits = settings.data
  const changes: Partial<Record<FileField, number>> = {}
  let valid = true
  for (const [key, , scale] of fileFields) {
    const input = draft[key]
    if (input === undefined) continue
    const value = scale === 1 ? Number(input) : Math.round(Number(input) * scale)
    if (!Number.isSafeInteger(value) || value <= 0) valid = false
    else if (value !== limits?.[key]) changes[key] = value
  }
  const canSave = csrf && valid && !save.isPending && Object.keys(changes).length > 0

  return (
    <section aria-labelledby="settings-files">
      <h2 id="settings-files" className={headingClass}>{t("settings.files")}</h2>
      {limits ? (
        <form className="mt-2" onSubmit={event => {
          event.preventDefault()
          if (canSave) save.mutate(changes)
        }}>
          {fileFields.map(([key, label, scale]) => (
            <Field key={key} label={t(label)} className="grid-cols-fill-auto items-center gap-x-3 border-b py-2">
              <Input className="w-24 text-end" type="number" min={1 / scale} step={scale === 1 ? 1 : "any"} required
                disabled={!csrf || save.isPending} value={draft[key] ?? limits[key] / scale}
                onChange={event => setDraft({ ...draft, [key]: event.currentTarget.value })} />
            </Field>
          ))}
          <div className="mt-3 flex justify-end">
            <Button type="submit" variant="outline" size="sm" disabled={!canSave}>{t("console.save")}</Button>
          </div>
        </form>
      ) : settings.isPending ? <DataState kind="loading" />
        : <DataState kind="error" onRetry={() => void settings.refetch()} />}
    </section>
  )
}

function DeliverySettings({ csrf }: { csrf: string | null }) {
  const t = useT()
  const client = useQueryClient()
  const settings = useQuery(deliverySettingsQuery)
  const [draft, setDraft] = useState<string>()
  const save = useMutation({
    mutationFn: (body_seconds: number) => saveDeliverySettings({ body_seconds }, csrf),
    onMutate: () => client.cancelQueries({ queryKey: deliverySettingsQuery.queryKey }),
    onSuccess: saved => {
      client.setQueryData(deliverySettingsQuery.queryKey, saved)
      setDraft(undefined)
    },
    onError: error => {
      if (!(error instanceof SignedOutError)) toast.error(t("settings.deliveries.saveFailed"))
    },
  })
  const current = settings.data?.body_seconds
  const next = draft === undefined ? current : Math.round(Number(draft) * secondsPerDay)
  const canSave = csrf && !save.isPending && next !== undefined && next !== current && next >= 3600 && next <= 365 * secondsPerDay

  return (
    <section aria-labelledby="settings-deliveries">
      <h2 id="settings-deliveries" className={headingClass}>{t("settings.deliveries")}</h2>
      {current !== undefined ? (
        <form className="mt-2" onSubmit={event => {
          event.preventDefault()
          if (canSave) save.mutate(next)
        }}>
          <Field label={t("settings.deliveries.retention")} className="grid-cols-fill-auto items-center gap-x-3 border-b py-2">
            <Input className="w-24 text-end" type="number" min={3600 / secondsPerDay} max={365} step="any" required
              disabled={!csrf || save.isPending} value={draft ?? current / secondsPerDay}
              onChange={event => setDraft(event.currentTarget.value)} />
          </Field>
          <div className="mt-3 flex justify-end">
            <Button type="submit" variant="outline" size="sm" disabled={!canSave}>{t("console.save")}</Button>
          </div>
        </form>
      ) : settings.isPending ? <DataState kind="loading" />
        : <DataState kind="error" onRetry={() => void settings.refetch()} />}
    </section>
  )
}

export function SettingsPage() {
  const t = useT()
  const format = useFormat()
  const { locale } = useLocale()

  function uptime(seconds: number) {
    const unit = seconds >= 86_400 ? ["settings.hosts.uptimeDays", 86_400] as const
      : seconds >= 3_600 ? ["settings.hosts.uptimeHours", 3_600] as const
      : seconds >= 60 ? ["settings.hosts.uptimeMinutes", 60] as const
      : ["settings.hosts.uptimeSeconds", 1] as const
    const [key, divisor] = unit
    return t(key, { count: format.number(Math.floor(seconds / divisor), { useGrouping: false }) })
  }

  function date(value: string) {
    const timestamp = Date.parse(value)
    return Number.isNaN(timestamp) ? t("settings.unknown") : format.date(timestamp, { dateStyle: "medium" })
  }

  const client = useQueryClient()
  const reportIssue = useIssueReport()
  const [params, setParams] = useSearchParams()
  const reportDraft = params.get("report")
  useEffect(() => {
    if (!reportDraft || !reportIssue) return
    reportIssue({ draft: reportDraft })
    setParams(next => { next.delete("report"); return next }, { replace: true })
  }, [reportDraft, reportIssue, setParams])
  const { data: session } = useQuery(sessionQuery)
  const settings = useQuery(settingsQuery)
  const passkeys = useQuery(passkeysQuery)
  const connections = useQueries({ queries: connectionPlatforms.map(connectionQuery) })
  const companions = useQuery(companionsQuery)
  const devices = companions.data?.companions ?? []
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState("")
  const csrf = session?.csrf ?? null
  const passkeysSupported = supportsPasskeys()
  const endpoint = settings.data?.mcp_url && URL.canParse(settings.data.mcp_url, location.origin)
    ? new URL(settings.data.mcp_url, location.origin).href
    : null
  const docs = consoleDocs({ platform: settings.data?.deploy_platform, publicUrl: settings.data?.public_url, consoleLocale: locale })

  const refreshPasskeys = () => Promise.all([
    client.invalidateQueries({ queryKey: passkeysQuery.queryKey }),
    client.invalidateQueries({ queryKey: sessionQuery.queryKey }),
  ])
  const { data: pairing, isPending: pairingPending, mutate: pair, reset: clearPairing } = useMutation({
    gcTime: 0,
    mutationFn: () => pairCompanion(csrf),
    onError: (error) => {
      if (!(error instanceof SignedOutError)) toast.error(t("settings.pairing.unavailable"))
    },
  })
  const disconnect = useMutation({
    mutationFn: (id: string) => disconnectCompanion(id, csrf),
    onSuccess: () => client.invalidateQueries({ queryKey: companionsQuery.queryKey }),
    onError: (error) => {
      if (!(error instanceof SignedOutError)) toast.error(t("settings.devices.disconnectFailed"))
    },
  })
  useEffect(() => {
    if (!pairing) return
    const timeout = window.setTimeout(clearPairing, pairing.expires_in_s * 1_000)
    return () => window.clearTimeout(timeout)
  }, [pairing, clearPairing])

  const register = useMutation({
    mutationFn: () => addPasskey(csrf, name.trim() || t("settings.passkeys.defaultName")),
    onSuccess: async () => {
      setAdding(false)
      setName("")
      await refreshPasskeys()
    },
  })
  const remove = useMutation({
    mutationFn: (id: string) => removePasskey(csrf, id),
    onSuccess: refreshPasskeys,
  })
  const logout = useMutation({
    mutationFn: () => requestJson("/auth/logout", (value): value is undefined => value === undefined, { method: "POST", csrf }),
    onSuccess: () => markSignedOut(client),
    onError: (error) => {
      if (!(error instanceof SignedOutError)) toast.error(t("settings.passkeys.signOutFailed"))
    },
  })
  const pending = register.isPending || remove.isPending

  function registerPasskey(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    register.mutate()
  }

  return (
    <div className="w-full max-w-180 space-y-8 pt-2 text-body-sm">
      <section aria-labelledby="settings-appearance">
        <h2 id="settings-appearance" className={headingClass}>{t("settings.appearance")}</h2>
        <div className="mt-2 flex min-h-12 flex-wrap items-center justify-between gap-2 border-b py-2 sm:grid sm:grid-cols-settings-detail sm:justify-items-start sm:gap-x-0">
          <span className="text-body-sm text-muted-foreground">{t("settings.appearance.theme")}</span>
          <ThemePicker />
        </div>
      </section>

      <section aria-labelledby="settings-run">
        <h2 id="settings-run" className={headingClass}>{t("settings.commands")}</h2>
        <ul className="mt-5 rounded-lg bg-surface-sunken px-4 py-3">
          {commands.map(command => (
            <li key={command} className="grid grid-cols-fill-auto items-center gap-x-2">
              <code className="min-w-0 wrap-break-word text-mono-md">{command}</code>
              <CopyButton text={command} label={t("settings.commands.copy", { command })} />
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="settings-server">
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
          <h2 id="settings-server" className={headingClass}>{t("settings.server")}</h2>
          <div className="flex flex-wrap gap-x-4 gap-y-2">
            {[[t("settings.server.docs"), docs.deploy], [t("settings.server.operate"), docs.operate],
              ["Cloudflare Tunnel", docs.tunnel]].map(([label, href]) => href && (
              <a key={label} className="inline-flex items-center gap-1.5 text-body-sm text-muted-foreground hover:text-foreground hover:underline"
                href={href} target="_blank" rel="noreferrer">
                {label}<ExternalLink aria-hidden className="size-3" />
              </a>
            ))}
          </div>
        </div>
        {settings.isPending ? <DataState kind="loading" />
          : settings.isError ? <DataState kind="error" message={t("settings.server.unavailable")} onRetry={() => void settings.refetch()} />
            : (
              <dl className="mt-2">
                <div className={rowClass}>
                  <dt className="text-muted-foreground">{t("settings.server.endpoint", { mcp })}</dt>
                  <dd className="min-w-0 wrap-anywhere font-mono text-mono-sm">{endpoint}</dd>
                  {endpoint && <CopyButton text={endpoint} label={t("settings.server.copyEndpoint", { mcp })} />}
                </div>
                <div className={rowClass}>
                  <dt className="text-muted-foreground">{t("settings.server.version")}</dt>
                  <dd className="font-mono text-mono-sm">{settings.data.version ?? t("settings.unknown")}</dd>
                </div>
                <div className={rowClass}>
                  <dt className="text-muted-foreground">{t("settings.server.data")}</dt>
                  <dd className="min-w-0 wrap-anywhere font-mono text-mono-sm">{t("settings.server.dataLocation", { database: "sqlite", directory: settings.data.data_dir })}</dd>
                </div>
                {settings.data.owner_key_masked && (
                  <div className={rowClass}>
                    <dt className="text-muted-foreground">{t("settings.server.ownerKey")}</dt>
                    <dd className="font-mono text-mono-sm" aria-label={t("settings.server.ownerKeyConfigured")}>{settings.data.owner_key_masked}</dd>
                  </div>
                )}
              </dl>
            )}
      </section>

      <section aria-labelledby="settings-connections">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="settings-connections" className={headingClass}>{t("settings.connections")}</h2>
          <Button variant="outline" size="sm" disabled={!csrf || pairingPending || Boolean(pairing)} onClick={() => pair()}>
            {pairingPending ? t("settings.pairing.pending") : t("settings.pairing.start")}
          </Button>
        </div>
        {pairing && (
          <div className="flex flex-wrap items-center justify-end gap-2 border-b py-2">
            <output aria-label={t("settings.pairing.code")} className="wrap-anywhere font-mono text-mono-md">{pairing.code}</output>
            <CopyButton text={pairing.code} label={t("settings.pairing.copyCode")} />
            <Button variant="ghost" size="icon" className="size-6 text-muted-foreground" aria-label={t("settings.pairing.closeCode")} onClick={clearPairing}>
              <X aria-hidden />
            </Button>
          </div>
        )}
        {devices.length > 0 && <ul className="mt-2">
          {devices.map(companion => (
            <li key={companion.id}
              className="grid min-h-row grid-cols-fill-auto items-center gap-x-3 border-b py-2 text-body-sm sm:grid-cols-fill-fill-auto">
              <span className="flex min-w-0 items-center gap-2.5">
                <DeviceIcon platform={companion.platform} />
                <span className="min-w-0 wrap-anywhere">{companion.name}</span>
                <Lamp state={companion.online ? "on" : "off"} label={companion.online ? t("settings.devices.online") : t("settings.devices.offline")} />
              </span>
              <span className="order-last col-span-2 wrap-anywhere ps-8.5 text-muted-foreground sm:order-none sm:col-span-1 sm:ps-0">
                {format.list(companion.capabilities.map(capability => capability === "ade" ? t("appGroups.thirdPartyAgents") : capability), { style: "narrow" })}
              </span>
              <ConfirmAction title={t("settings.devices.confirmDisconnect", { name: companion.name })} action={t("settings.devices.disconnect")} onConfirm={() => disconnect.mutate(companion.id)}>
                <Button variant="ghost" size="sm" className="text-muted-foreground" disabled={!csrf || disconnect.isPending}
                  aria-label={t("settings.devices.disconnectNamed", { name: companion.name })}>
                  {disconnect.isPending && disconnect.variables === companion.id ? t("settings.devices.disconnecting") : t("settings.devices.disconnect")}
                </Button>
              </ConfirmAction>
            </li>
          ))}
        </ul>}
        {companions.isError && !companions.data && (
          <DataState kind="error" message={t("settings.devices.unavailable")} onRetry={() => void companions.refetch()} />
        )}
        {(["chatPlatformsEvents"] as const).map(group => (
          <section key={group} className="mt-4" aria-labelledby={`settings-${group}`}>
            <h3 id={`settings-${group}`} className="text-label-sm" >{t(`appGroups.${group}`)}</h3>
            <ul>
              {connectionPlatforms.map((platform, index) => {
                const connection = connections[index]
                const state = connection.data?.state ?? (connection.isPending ? "loading" : "unavailable")
                return (
                  <li key={platform}>
                    <Link to={`/connections/${platform}`} {...preloadOnTouch(`/connections/${platform}`)}
                      className="console-pressable group grid min-h-row grid-cols-fill-auto-auto items-center gap-3 rounded-sm border-b py-2 text-body-sm">
                      <span className="flex items-center gap-2.5">
                        <LogoTile kind={platform} />
                        <span className="group-hover:underline">{connectionName(platform, t)}</span>
                      </span>
                      <ConnectionStatus state={state} />
                      <ChevronRight aria-hidden className="size-3.5" />
                    </Link>
                  </li>
                )
              })}
            </ul>
          </section>
        ))}
      </section>

      {settings.data && (
        <section aria-labelledby="settings-hosts">
          <h2 id="settings-hosts" className={headingClass}>{t("settings.hosts")}</h2>
          <table className="mt-1 w-full table-fixed border-collapse text-left text-body-sm">
            <thead>
              <tr className="border-b text-label-sm text-muted-foreground">
                <th scope="col" className="w-39/50 py-2 font-normal">{t("settings.hosts.host")}</th>
                <th scope="col" className="py-2 font-normal">{t("settings.hosts.uptime")}</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-b">
                <td className="py-3 pe-2 wrap-anywhere font-mono text-mono-sm">{settings.data.host}</td>
                <td className="py-3 tabular-nums">
                  <div className="flex items-center justify-between gap-1">
                    {uptime(settings.data.uptime_seconds)}
                    <StatusDot state="on" label={t("settings.devices.online")} />
                  </div>
                </td>
              </tr>
            </tbody>
          </table>
        </section>
      )}

      <section aria-labelledby="settings-sign-in">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="settings-sign-in" className={headingClass}>{t("settings.passkeys.signIn")}</h2>
          {passkeys.data && !adding && (
            <Button size="sm" variant="outline" disabled={!passkeysSupported || !csrf || pending} onClick={() => {
              register.reset()
              remove.reset()
              setAdding(true)
            }}>
              <KeyRound aria-hidden />{" "}{t("settings.passkeys.add")}
            </Button>
          )}
        </div>
        {passkeys.isPending ? <DataState kind="loading" message={t("settings.passkeys.loading")} />
          : passkeys.isError ? <DataState kind="error" message={t("settings.passkeys.unavailable")} onRetry={() => void passkeys.refetch()} />
            : !passkeys.data?.length ? null
                : (
                  <ul className="mt-2">
                    {passkeys.data.map((passkey) => (
                      <li key={passkey.id} className="flex min-h-row flex-wrap items-center justify-between gap-2 border-b">
                        <div className="min-w-0">
                          <div className="wrap-anywhere font-medium">{passkey.name}</div>
                          <div className="text-label-sm text-muted-foreground">
                            {passkey.last_used_at ? t("settings.passkeys.lastUsed", { date: date(passkey.last_used_at) }) : t("settings.passkeys.added", { date: date(passkey.created_at) })}
                          </div>
                        </div>
                        <ConfirmAction title={t("settings.passkeys.confirmRemove", { name: passkey.name })} action={t("settings.passkeys.remove")} onConfirm={() => remove.mutate(passkey.id)}>
                          <Button size="sm" variant="ghost" className="text-muted-foreground"
                            disabled={!csrf || pending} aria-label={t("settings.passkeys.removeNamed", { name: passkey.name })}>
                            {remove.isPending && remove.variables === passkey.id ? t("settings.passkeys.removing") : t("settings.passkeys.remove")}
                          </Button>
                        </ConfirmAction>
                      </li>
                    ))}
                  </ul>
                )}
        {remove.isError && (
          <p role="alert" className="mt-3 text-body-sm text-destructive">
            {remove.error instanceof ApiError && remove.error.code === "last_method"
              ? t("settings.passkeys.removeLast")
              : t("settings.passkeys.removeFailed")}
          </p>
        )}
        {adding && (
          <form onSubmit={registerPasskey} className="mt-3 flex flex-wrap items-end gap-2">
            <Field label={t("settings.passkeys.name")} className="w-full sm:w-60">
              <Input value={name} onChange={(event) => setName(event.currentTarget.value)} placeholder={t("settings.passkeys.defaultName")} />
            </Field>
            <Button variant="ghost" disabled={pending} onClick={() => setAdding(false)}>{t("settings.passkeys.cancel")}</Button>
            <Button type="submit" disabled={pending || !csrf}>{register.isPending ? t("settings.passkeys.adding") : t("settings.passkeys.addSubmit")}</Button>
            {register.isError && <p role="alert" className="w-full text-body-sm text-destructive">{t("settings.passkeys.setupFailed")}</p>}
          </form>
        )}
        {session?.via === "access" ? (
          <Button asChild variant="ghost" size="sm" className="mt-2 -ml-3">
            <a href="/cdn-cgi/access/logout"><LogOut aria-hidden />{" "}{t("settings.passkeys.signOut")}</a>
          </Button>
        ) : session?.signed_in && (
          <Button variant="ghost" size="sm" className="mt-2 -ml-3" disabled={!csrf || logout.isPending} onClick={() => logout.mutate()}>
            <LogOut aria-hidden />{" "}{t("settings.passkeys.signOut")}
          </Button>
        )}
      </section>

      <FileSettings csrf={csrf} />

      <DeliverySettings csrf={csrf} />

      <section aria-labelledby="settings-about">
        <h2 id="settings-about" className={headingClass}>{t("settings.about")}</h2>
        <Link className="mt-2 flex min-h-row items-center justify-between gap-3 border-b py-2 text-body-sm hover:underline" to="/about">
          {t("settings.about.product", { product: PRODUCT_NAME })}
          <ChevronRight aria-hidden className="size-3.5 shrink-0" />
        </Link>
        {reportIssue && (
          <button type="button" onClick={() => reportIssue()}
            className="flex min-h-row w-full items-center justify-between gap-3 border-b py-2 text-left text-body-sm hover:underline">
            {t("issueReport.action")}
            <ChevronRight aria-hidden className="size-3.5 shrink-0" />
          </button>
        )}
      </section>
    </div>
  )
}

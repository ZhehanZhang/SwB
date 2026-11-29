import { useState, type FormEvent } from "react"
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { siteUrl } from "../../../../site/lib/urls"
import { ChatRouting } from "@/components/console/chat-routing"
import { ConnectionStatus } from "@/components/console/connection-status"
import { Input } from "@/components/field"
import { LogoTile } from "@/components/logo-tile"
import { Button } from "@/components/ui/button"
import { sessionQuery } from "@/lib/api"
import { connectionQuery, writeWeChatLogin, type WeChatLogin } from "@/lib/connections"

const query = connectionQuery("wechat")
const phaseLabels: Partial<Record<WeChatLogin["state"], string>> = {
  waiting: "Scan with WeChat",
  scanned: "Confirm in WeChat",
  pin_required: "Mobile PIN",
  confirmed: "Confirmed",
  refresh_failed: "QR refresh failed",
  error: "Login unavailable",
}

export function WeChatConnection() {
  const result = useQuery({ ...query, refetchInterval: 1500, refetchIntervalInBackground: true })
  const { data: session } = useQuery(sessionQuery)
  const client = useQueryClient()
  const [pending, setPending] = useState(false)
  const [failed, setFailed] = useState<string>()
  const data = result.data
  const login = data?.details?.login
  const phase = login?.state
  const connected = data?.state === "connected"
  const owner = connected ? data.details?.owner_id : null
  const status = result.isError ? "unavailable" : data?.state ?? "loading"
  const label = result.isError ? "Status unavailable" : !connected && phase
    ? phase === "waiting" && !login.has_qr ? "Preparing QR code" : phaseLabels[phase]
    : undefined
  const attempt = login && `${login.generation}-${phase}`
  const startLabel = phase === "idle" ? "Connect" : phase === "error" ? "Retry" : "Reconnect"
  const csrf = session?.csrf

  async function submit(pin?: string) {
    if (!csrf || pending || result.isError || !login || (pin === undefined ? !login.can_start : phase !== "pin_required")) return
    setPending(true)
    setFailed(undefined)
    try {
      await writeWeChatLogin(csrf, pin === undefined ? undefined : { pin, generation: login.generation })
    } catch {
      setFailed(attempt)
    } finally {
      await client.invalidateQueries({ queryKey: query.queryKey })
      setPending(false)
    }
  }

  function submitPin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const pin = new FormData(form).get("pin")
    form.reset()
    if (typeof pin === "string" && /^[0-9]{1,12}$/.test(pin)) void submit(pin)
  }

  return (
    <>
      <header className="flex items-center gap-3">
        <LogoTile kind="wechat" className="size-10" />
        <div role={result.isError ? "alert" : "status"}>
          <ConnectionStatus state={status} label={label} />
        </div>
        {result.isError && <Button variant="outline" onClick={() => void result.refetch()}>Retry</Button>}
      </header>
      {!result.isError && (
        <>
          {data?.state === "not_configured" && (
            <Button asChild><a href={`${siteUrl}/docs/setup/wechat`}>Set up WeChat</a></Button>
          )}
          {owner && (
            <dl className="max-w-120">
              <div className="grid min-h-row grid-cols-connection items-center gap-3 border-b py-2.5">
                <dt className="text-muted-foreground">Owner ID</dt>
                <dd className="wrap-anywhere font-mono text-mono-sm">{owner}</dd>
              </div>
            </dl>
          )}
          {login && (login.has_qr || phase === "pin_required" || login.can_start) && (
            <div className="space-y-4">
              {login.has_qr && (
                <img key={login.generation} src={`/api/connections/wechat/qr?generation=${login.generation}`}
                  alt="WeChat login QR code" referrerPolicy="no-referrer" className="size-48 max-w-full object-contain" />
              )}
              {phase === "pin_required" && (
                <form key={login.generation} aria-label="Mobile PIN" className="flex max-w-72 items-center gap-2" method="post" onSubmit={submitPin}>
                  <Input name="pin" aria-label="Mobile PIN" type="password" inputMode="numeric" autoComplete="off"
                    pattern="[0-9]{1,12}" maxLength={12} required disabled={pending || !csrf} />
                  <Button type="submit" disabled={pending || !csrf}>Submit PIN</Button>
                </form>
              )}
              {login.can_start && <Button disabled={pending || !csrf} onClick={() => void submit()}>{startLabel}</Button>}
              {failed !== undefined && failed === attempt && <p role="alert" className="text-destructive">Login request failed</p>}
            </div>
          )}
          {data?.block && <ChatRouting key={data.block} block={data.block} />}
        </>
      )}
    </>
  )
}

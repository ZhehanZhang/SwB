import { Lamp } from "@/components/console/lamp"
import type { ConnectionState } from "@/lib/connections"

const labels = {
  connected: "Connected",
  disconnected: "Disconnected",
  not_configured: "Setup pending",
  in_use_elsewhere: "Bot in use elsewhere",
  loading: "Loading…",
  unavailable: "Unavailable",
}

export function ConnectionStatus({ state, label }: { state: ConnectionState | "loading" | "unavailable"; label?: string }) {
  return (
    <span className="inline-flex items-center gap-2 text-body-sm text-muted-foreground">
      <Lamp state={state === "connected" ? "on" : "off"} />
      {label ?? labels[state]}
    </span>
  )
}

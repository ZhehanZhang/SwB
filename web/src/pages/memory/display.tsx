import { Actor } from "@/components/console/actor"
import { consoleIdentity } from "@/lib/console-identity"

export function scopeName(scope: string) {
  return scope.replace(/^(?:project|agent):/, "")
}

export function Author({ source, compact = false }: { source: string; compact?: boolean }) {
  return <Actor identity={consoleIdentity({ source })} compact={compact} />
}

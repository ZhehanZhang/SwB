import type { ReactNode } from "react"
import { Logo } from "@/components/logo"
import type { ConsoleIdentity } from "@/lib/console-identity"
import { cn } from "@/lib/utils"

export function Actor({ identity, children, className, compact, wrap }: {
  identity: ConsoleIdentity | null
  children?: ReactNode
  className?: string
  compact?: boolean
  wrap?: boolean
}) {
  if (!identity && !children) return null
  return (
    <span className={cn("inline-flex min-w-0 max-w-full items-center gap-2", className)}>
      {identity?.mark && <Logo kind={identity.mark} className={compact ? "size-4" : "size-5"} />}
      <span className={wrap ? "min-w-0 wrap-anywhere" : "truncate"} title={identity?.label}>{identity?.label}{children}</span>
    </span>
  )
}

import { BlockList, isIPv4 } from "node:net"
import type { OpenClawConfig } from "openclaw/plugin-sdk/channel-core"

type DmPolicy = "allowlist" | "open" | "disabled"

const plaintextIpv4 = new BlockList()
plaintextIpv4.addSubnet("127.0.0.0", 8)
plaintextIpv4.addSubnet("10.0.0.0", 8)
plaintextIpv4.addSubnet("172.16.0.0", 12)
plaintextIpv4.addSubnet("192.168.0.0", 16)
plaintextIpv4.addSubnet("100.64.0.0", 10)

type AccountConfig = {
  enabled?: boolean
  url?: string
  key?: string | { source: string; provider: string; id: string }
  dmPolicy?: DmPolicy
  allowFrom?: string[]
}

type ChannelConfig = AccountConfig & {
  accounts?: Record<string, AccountConfig>
  defaultAccount?: string
}

export type Account = {
  accountId: string
  enabled: boolean
  url?: string
  key?: string
  dmPolicy: DmPolicy
  allowFrom: string[]
}

function channel(cfg: OpenClawConfig): ChannelConfig | undefined {
  return cfg.channels?.swb as ChannelConfig | undefined
}

export function listAccountIds(cfg: OpenClawConfig): string[] {
  const section = channel(cfg)
  const ids = Object.keys(section?.accounts ?? {})
  if (!ids.length || section?.key !== undefined) ids.push("default")
  return [...new Set(ids)]
}

export function defaultAccountId(cfg: OpenClawConfig): string {
  const ids = listAccountIds(cfg)
  const preferred = channel(cfg)?.defaultAccount
  if (preferred && ids.includes(preferred)) return preferred
  return ids.includes("default") ? "default" : ids[0]
}

function accountConfig(cfg: OpenClawConfig, accountId?: string | null) {
  const section = channel(cfg)
  const id = accountId ?? defaultAccountId(cfg)
  const nested = Object.hasOwn(section?.accounts ?? {}, id) ? section?.accounts?.[id] : undefined
  const policy = nested?.dmPolicy ?? (nested?.allowFrom === undefined ? section?.dmPolicy : "allowlist")
  const allowed = nested?.allowFrom ?? section?.allowFrom
  const dmPolicy: DmPolicy = policy === "open" || policy === "disabled" ? policy
    : policy === undefined && allowed === undefined ? "open" : "allowlist"
  return {
    accountId: id,
    enabled: Boolean(section) && section?.enabled !== false && nested?.enabled !== false,
    url: normalizeUrl(nested?.url ?? section?.url),
    key: nested?.key ?? (id === "default" ? section?.key : undefined),
    dmPolicy,
    allowFrom: dmPolicy === "open" ? ["*"] : (allowed ?? []).map((sender) => sender.trim().toLowerCase()).filter((sender) => sender && sender !== "*"),
  }
}

function accountKey(key: AccountConfig["key"], accountId: string): string | undefined {
  if (typeof key === "string" && key.trim()) return key.trim()
  return accountId === "default" ? process.env.SWB_KEY?.trim() || undefined : undefined
}

export function resolveAccount(cfg: OpenClawConfig, accountId?: string | null): Account {
  const account = accountConfig(cfg, accountId)
  return { ...account, key: accountKey(account.key, account.accountId) }
}

export function inspectAccount(cfg: OpenClawConfig, accountId?: string | null) {
  const account = accountConfig(cfg, accountId)
  return {
    enabled: account.enabled,
    configured: Boolean(account.url && (typeof account.key === "object" || accountKey(account.key, account.accountId))),
  }
}

function normalizeUrl(value?: string): string | undefined {
  if (!value) return
  try {
    const url = new URL(value)
    const host = url.hostname
    const privateHost = host === "localhost" || host === "[::1]" || (isIPv4(host) && plaintextIpv4.check(host))
    if ((url.protocol !== "https:" && !(url.protocol === "http:" && privateHost)) || url.username || url.password || url.search || url.hash) return
    return url.href.replace(/\/+$/, "")
  } catch {
    return
  }
}

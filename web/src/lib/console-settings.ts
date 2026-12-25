import { queryOptions } from "@tanstack/react-query"
import { isObject, requestJson } from "./api"

type Settings = {
  version: string | null
  mcp_url: string | null
  deploy_platform?: string | null
  public_url?: string | null
  data_dir: string
  owner_key_masked: string | null
  host: string
  uptime_seconds: number
}

function isSettings(value: unknown): value is Settings {
  return isObject(value)
    && (value.version === null || typeof value.version === "string")
    && (value.mcp_url === null || typeof value.mcp_url === "string")
    && (value.deploy_platform == null || typeof value.deploy_platform === "string")
    && (value.public_url == null || typeof value.public_url === "string")
    && typeof value.data_dir === "string"
    && (value.owner_key_masked === null || typeof value.owner_key_masked === "string")
    && typeof value.host === "string"
    && typeof value.uptime_seconds === "number" && Number.isSafeInteger(value.uptime_seconds) && value.uptime_seconds >= 0
}

export const settingsQuery = queryOptions({
  queryKey: ["settings"],
  queryFn: ({ signal }) => requestJson("/api/settings", isSettings, { signal }),
})

export const fileSettingsKeys = [
  "max_bundle_bytes", "max_file_bytes", "max_files", "retention_days", "url_ttl_seconds",
] as const

type FileSettings = Record<(typeof fileSettingsKeys)[number], number>

function isFileSettings(value: unknown): value is FileSettings {
  return isObject(value) && fileSettingsKeys.every(key => {
    const limit = value[key]
    return typeof limit === "number" && Number.isSafeInteger(limit) && limit > 0
  })
}

export const fileSettingsQuery = queryOptions({
  queryKey: ["settings", "files"],
  queryFn: ({ signal }) => requestJson("/api/settings/files", isFileSettings, { signal }),
})

export function saveFileSettings(limits: Partial<FileSettings>, csrf: string | null) {
  return requestJson("/api/settings/files", isFileSettings, {
    method: "POST", csrf, headers: { "Content-Type": "application/json" }, body: JSON.stringify(limits),
  })
}

type DeliverySettings = { body_seconds: number }

function isDeliverySettings(value: unknown): value is DeliverySettings {
  return isObject(value) && typeof value.body_seconds === "number" && Number.isSafeInteger(value.body_seconds) && value.body_seconds >= 0
}

export const deliverySettingsQuery = queryOptions({
  queryKey: ["settings", "deliveries"],
  queryFn: ({ signal }) => requestJson("/api/settings/deliveries", isDeliverySettings, { signal }),
})

export function saveDeliverySettings(settings: DeliverySettings, csrf: string | null) {
  return requestJson("/api/settings/deliveries", isDeliverySettings, {
    method: "POST", csrf, headers: { "Content-Type": "application/json" }, body: JSON.stringify(settings),
  })
}

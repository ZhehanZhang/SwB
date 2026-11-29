import {
  collectConditionalChannelFieldAssignments,
  createChannelSecretContract,
  hasConfiguredSecretInputValue,
} from "openclaw/plugin-sdk/channel-secret-basic-runtime"
import { coerceSecretRef } from "openclaw/plugin-sdk/secret-input"

export const { secretTargetRegistryEntries, collectRuntimeConfigAssignments } =
  createChannelSecretContract({
    channelKey: "swb",
    channel: ["key"],
    account: ["key"],
    hasImplicitDefaultAccount: ({ channel, defaults }) => hasConfiguredSecretInputValue(channel.key, defaults),
    collect(params) {
      const env = params.context.env
      const useFallback = (key: unknown) => {
        const ref = coerceSecretRef(key, params.defaults)
        return Boolean(ref?.source === "env" && env.SWB_KEY?.trim() && !env[ref.id]?.trim())
      }
      const topFallback = useFallback(params.channel.key)
      const fallbackReason = "The default SwB account uses the SWB_KEY environment variable."
      collectConditionalChannelFieldAssignments({
        ...params,
        field: "key",
        topLevelActiveWithoutAccounts: !topFallback,
        topLevelInheritedAccountActive: ({ accountId, account, enabled }) =>
          enabled && accountId === "default" && !Object.hasOwn(account, "key") && !topFallback,
        accountActive: ({ accountId, account, enabled }) => enabled && (accountId !== "default" || !useFallback(account.key)),
        topInactiveReason: topFallback ? fallbackReason : "Enable the default SwB account.",
        accountInactiveReason: ({ accountId, account }) => accountId === "default" && useFallback(account.key)
          ? fallbackReason : "Enable the SwB account.",
      })
    },
  })

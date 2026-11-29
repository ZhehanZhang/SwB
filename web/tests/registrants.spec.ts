import { fileURLToPath } from "node:url"
import { expect, test, type Page } from "@playwright/test"

test.use({ viewport: { width: 1440, height: 1000 } })

const mark = "/avatars/claude-code.png"
const created_at = "2026-11-25T12:00:00Z"
const owner = { kind: "owner" }
const keys = Array.from({ length: 5 }, (_, index) => ({
  id: `ak_test${index + 1}`, agent: `local-client-${index + 1}`, created_by: "admin:Alex Rivera", created_at,
  registrant: owner,
}))
const captains = Array.from({ length: 5 }, (_, index) => ({
  id: `jam_EXAMPLE${index + 1}`, name: `Captain ${index + 1}`, block: "capy", online: true, created_by: "Alex Rivera", created_at,
  registrant: index === 0 ? { kind: "delegate", name: "Claude Code", mark: "claude-code" } : owner,
}))

async function fixture(page: Page, client?: string) {
  await page.route("**/auth/session", route => route.fulfill({
    json: { signed_in: true, via: "access", csrf: "fixture-csrf", methods: { passkeys: 1, oidc: null, access: true } },
  }))
  await page.route(/\/avatars\/[a-z-]+\.png$/, route => {
    const path = new URL(route.request().url()).pathname
    return route.fulfill({ path: fileURLToPath(new URL(`../../src/switchboard/slack${path}`, import.meta.url)) })
  })
  await page.route("**/api/**", route => {
    const { pathname, searchParams } = new URL(route.request().url())
    if (pathname === "/api/agents") return route.fulfill({
      json: {
        keys: client ? [...keys, { ...keys[0], id: "ak_extra", agent: "other-client", registrant: { kind: "agent", name: client } }] : keys,
        routines: [], captains, dots: [], pending_claims: [],
      },
    })
    if (pathname === "/api/agents/detail" && searchParams.get("id") === keys[0].id) return route.fulfill({
      json: { kind: "key", agent: keys[0], keys: [], routines: [], audit: [] },
    })
    return route.fulfill({ status: 404, json: { error: "not_found" } })
  })
  await page.goto("/agents")
  return page.getByRole("region", { name: "Registered", exact: true })
}

test("Agents omits a redundant registrant column and attributes delegation beside the row", async ({ page }) => {
  const registered = await fixture(page)
  await expect(registered.getByRole("row")).toHaveCount(11)
  await expect(registered.getByRole("columnheader", { name: "Registered by" })).toHaveCount(0)
  await expect(registered).not.toContainText("Alex Rivera")
  const delegated = registered.getByRole("row").filter({ hasText: "Captain 1" })
  await expect(delegated.getByText("Claude Code for you", { exact: true })).toBeVisible()
  const avatar = delegated.locator(`img[src="${mark}"]`)
  await expect(avatar).toBeVisible()
  await expect.poll(() => avatar.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBeGreaterThan(0)

  await registered.getByRole("link", { name: "local-client-1", exact: true }).click()
  const detail = page.getByRole("dialog", { name: "local-client-1" })
  await expect(detail.getByText("Registered by", { exact: true })).toBeVisible()
  await expect(detail.getByText(/^You,/)).toBeVisible()
})

test("Agents preserves a distinct client name without a generic mark", async ({ page }) => {
  const registered = await fixture(page, "Release Desk")
  await expect(registered.getByRole("columnheader", { name: "Registered by" })).toBeVisible()
  const independent = registered.getByRole("cell").filter({ hasText: "Release Desk" })
  await expect(independent).toBeVisible()
  await expect(independent.locator("svg, img")).toHaveCount(0)
  await expect(registered.getByRole("cell").filter({ hasText: /^You,/ })).toHaveCount(9)
})

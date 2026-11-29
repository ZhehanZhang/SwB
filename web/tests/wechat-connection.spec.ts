import { expect, test, type Page } from "@playwright/test"
import type { ConnectionState, WeChatLogin } from "../src/lib/connections"

const endpoint = "/api/connections/wechat"
const csrf = "fixture-csrf"
const owner = "fixture-owner"
const fixtureQr = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAMAAAADAAQAAAAB6p1GqAAACBUlEQVR42u2YQW7bMBBFH0WjbFY0ukpWNJAL9AKV0xt1W0Bu1LhAr9FljyHdoEeQV8mmAL2TAVm/C8WNG8RAgQKTLsIVyRH5R5o/nE858XQreDE8gwEJIEka0IhXP80aeRWkAVfwtdv5DCylzu6TtK4mjNshofl+gdzMOh5tWi0o4/A8ZNjWhBtzwgVpSGqzVxiBfil1NoT7zfYmDqihSoZsR1PrlxoITVR3P2EFPkLSiJ8CEJSv7cBDm691D5mvpTEaxlzKpDDGGsArNJDsCFfGtfpl9tIY69Qvs+Hx2rsMr+Hjwr3fDNCmtczyXGNc66H1Lns7wuE0pCP09l9Tbe8uiu3KLQ7j2aHjb9+8uru8PT9e8c7V0+AOpuHmMcbbU+CnDP0pdy+O+jOQCt8Bmv28+g67M+0vuwd3wQ3qTmzlPpzy6uqE4duf4BBnR68R9q56vOL8x5NbqTjrHm01Pc5I/bepNimZh4O2tks1NVTAdrXYufkX4ue5t0u10GYvllp3lHhZl9SoTiNACYTWrLAUoHZT4woqcNlru5rvneEJdxDMuFwlnEyrmjSVVEpIPaZVDUiUTJL9XtLJUkACFWqmAHg7wtG6mr6MQe4TEMa4WtjleUOVgjL0JV6TjpXppUFprXATd85dQTK+NEhDmmJexrWMLw3ScJBvZkrGvfwv+a8MvwBFQn3e7i1jaQAAAABJRU5ErkJggg==",
  "base64",
)
const setupPending = { platform: "wechat", state: "not_configured", block: null, details: null } as const
function configured(login: Partial<WeChatLogin> = {}, state: ConnectionState = "disconnected") {
  return {
    platform: "wechat", state, block: "fixture-wechat",
    details: { owner_id: state === "connected" ? owner : null, login: {
      state: "idle", generation: 0, has_qr: false, can_start: true, ...login,
    } satisfies WeChatLogin },
  }
}

const qr = (page: Page) => page.getByRole("img", { name: "WeChat login QR code" })
const status = (page: Page) => page.getByRole("status")

async function fixture(page: Page, initial: typeof setupPending | ReturnType<typeof configured>) {
  const requests = { posts: [] as object[], generations: [] as string[], unrelated: [] as string[] }
  let snapshot = initial
  await page.route("**/auth/session", route => route.fulfill({
    json: { signed_in: true, via: "access", csrf, methods: { passkeys: 0, oidc: null, access: true } },
  }))
  await page.route("**/auth/passkeys", route => route.fulfill({ json: [] }))
  await page.route("**/api/**", async route => {
    const request = route.request()
    const { pathname, searchParams } = new URL(request.url())
    if (pathname === endpoint) return route.fulfill({ json: snapshot })
    if (pathname === "/api/chat-routing" && request.method() === "GET") return route.fulfill({ json: { blocks: [], targets: [] } })
    if (pathname === `${endpoint}/qr`) {
      const generation = searchParams.get("generation")
      requests.generations.push(generation ?? "")
      expect(snapshot.details?.login.has_qr).toBe(true)
      expect(generation).toBe(String(snapshot.details?.login.generation))
      return route.fulfill({ contentType: "image/png", body: fixtureQr, headers: { "Cache-Control": "no-store" } })
    }
    if (pathname === `${endpoint}/login` || pathname === `${endpoint}/login/pin`) {
      expect(request.method()).toBe("POST")
      expect(request.headers()["x-csrf-token"]).toBe(csrf)
      const body = request.postDataJSON()
      requests.posts.push({ pathname, body })
      if (pathname.endsWith("/pin")) {
        expect(snapshot.details?.login.state).toBe("pin_required")
        expect(body.generation).toBe(snapshot.details?.login.generation)
        if (body.pin !== "1234") return route.fulfill({ status: 422, json: { error: "fixture-upstream-value" } })
        snapshot = configured({ state: "scanned", generation: snapshot.details?.login.generation, can_start: false })
      } else {
        expect(snapshot.details?.login.can_start).toBe(true)
        snapshot = configured({ state: "waiting", generation: snapshot.details?.login.generation, can_start: false })
      }
      return route.fulfill({ json: { ok: true } })
    }
    requests.unrelated.push(pathname)
    if (pathname === "/api/companions") return route.fulfill({ json: { companions: [] } })
    return route.fulfill({ status: 404, json: { error: "not_found" } })
  })
  return { ...requests, setSnapshot: (next: typeof snapshot) => { snapshot = next } }
}

test("Settings opens the WeChat ClawBot setup-pending screen", async ({ page }) => {
  const requests = await fixture(page, setupPending)
  await page.goto("/settings")
  await page.getByRole("link", { name: "WeChat ClawBot Setup pending" }).click()
  await expect(page).toHaveURL(/\/connections\/wechat$/)
  await expect(page.getByRole("heading", { name: "WeChat ClawBot" })).toBeVisible()
  await expect(status(page)).toHaveText("Setup pending")
  await expect(page.getByRole("link", { name: "Set up WeChat" })).toHaveAttribute("href", "https://swb.one/docs/setup/wechat")
  await expect(page.getByRole("button", { name: "Connect", exact: true })).toHaveCount(0)
  await expect(qr(page)).toHaveCount(0)
  expect(requests.posts).toEqual([])
  expect(requests.generations).toEqual([])
})

test("WeChat only starts on request and polls through scan, rotation, PIN, connection and reconnect", async ({ page }) => {
  const requests = await fixture(page, configured())
  await page.goto("/connections/wechat")
  await expect(status(page)).toHaveText("Disconnected")
  await expect(qr(page)).toHaveCount(0)
  await expect(page.getByRole("form", { name: "Mobile PIN" })).toHaveCount(0)
  expect(requests.posts).toEqual([])

  await page.getByRole("button", { name: "Connect", exact: true }).click()
  await expect(status(page)).toHaveText("Preparing QR code")
  await expect(qr(page)).toHaveCount(0)
  requests.setSnapshot(configured({ state: "waiting", generation: 1, has_qr: true, can_start: false }))
  await expect(status(page)).toHaveText("Scan with WeChat")
  await expect(qr(page)).toHaveAttribute("src", `${endpoint}/qr?generation=1`)
  await expect.poll(() => requests.generations).toEqual(["1"])

  requests.setSnapshot(configured({ state: "scanned", generation: 1, can_start: false }))
  await expect(status(page)).toHaveText("Confirm in WeChat")
  await expect(qr(page)).toHaveCount(0)
  const documentTime = await page.evaluate(() => performance.timeOrigin)
  requests.setSnapshot(configured({ state: "waiting", generation: 1, can_start: false }))
  await expect(status(page)).toHaveText("Preparing QR code")
  await expect(qr(page)).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Reconnect" })).toHaveCount(0)
  requests.setSnapshot(configured({ state: "waiting", generation: 2, has_qr: true, can_start: false }))
  await expect(qr(page)).toHaveAttribute("src", `${endpoint}/qr?generation=2`)
  await expect(status(page)).toHaveText("Scan with WeChat")
  expect(await page.evaluate(() => performance.timeOrigin)).toBe(documentTime)
  await expect.poll(() => requests.generations).toEqual(["1", "2"])
  expect(requests.posts).toEqual([{ pathname: `${endpoint}/login`, body: {} }])

  requests.setSnapshot(configured({ state: "pin_required", generation: 2, can_start: false }))
  const pin = page.getByLabel("Mobile PIN", { exact: true }).and(page.locator("input"))
  await expect(pin).toHaveAttribute("type", "password")
  await expect(qr(page)).toHaveCount(0)
  await pin.fill("12a")
  await page.getByRole("button", { name: "Submit PIN" }).click()
  expect(requests.posts).toHaveLength(1)
  await pin.fill("1111")
  await page.getByRole("button", { name: "Submit PIN" }).click()
  await expect(page.getByRole("alert")).toHaveText("Login request failed")
  await expect(pin).toHaveValue("")
  await expect(page.getByText("fixture-upstream-value")).toHaveCount(0)
  await pin.fill("1234")
  await page.getByRole("button", { name: "Submit PIN" }).click()
  await expect(status(page)).toHaveText("Confirm in WeChat")
  await expect(pin).toHaveCount(0)

  requests.setSnapshot(configured({ state: "confirmed", generation: 2, can_start: false }))
  await expect(status(page)).toHaveText("Confirmed")
  requests.setSnapshot(configured({ state: "confirmed", generation: 2, can_start: false }, "connected"))
  await expect(status(page)).toHaveText("Connected")
  await expect(page.getByText(owner, { exact: true })).toBeVisible()
  await expect(qr(page)).toHaveCount(0)

  requests.setSnapshot(configured({ state: "reconnect", generation: 2 }))
  await expect(status(page)).toHaveText("Disconnected")
  await expect(page.getByText(owner, { exact: true })).toHaveCount(0)
  await page.getByRole("button", { name: "Reconnect" }).click()
  await expect(status(page)).toHaveText("Preparing QR code")
  requests.setSnapshot(configured({ state: "waiting", generation: 3, has_qr: true, can_start: false }))
  await expect(qr(page)).toHaveAttribute("src", `${endpoint}/qr?generation=3`)
  expect(requests.posts).toEqual([
    { pathname: `${endpoint}/login`, body: {} },
    { pathname: `${endpoint}/login/pin`, body: { pin: "1111", generation: 2 } },
    { pathname: `${endpoint}/login/pin`, body: { pin: "1234", generation: 2 } },
    { pathname: `${endpoint}/login`, body: {} },
  ])
  expect(requests.unrelated).toEqual([])
})

test("WeChat offers Reconnect when automatic QR refresh fails", async ({ page }) => {
  const requests = await fixture(page, configured({ state: "waiting", generation: 1, has_qr: true, can_start: false }))
  await page.goto("/connections/wechat")
  await expect(qr(page)).toBeVisible()
  requests.setSnapshot(configured({ state: "refresh_failed", generation: 1 }))
  await expect(status(page)).toHaveText("QR refresh failed")
  await expect(qr(page)).toHaveCount(0)
  expect(requests.posts).toEqual([])
  await page.getByRole("button", { name: "Reconnect" }).click()
  await expect(status(page)).toHaveText("Preparing QR code")
  requests.setSnapshot(configured({ state: "waiting", generation: 2, has_qr: true, can_start: false }))
  await expect(qr(page)).toHaveAttribute("src", `${endpoint}/qr?generation=2`)
  expect(requests.posts).toEqual([{ pathname: `${endpoint}/login`, body: {} }])
})

for (const theme of ["light", "dark"] as const) {
  test(`WeChat connection renders in ${theme}`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 1280, height: 800 })
    await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" })
    const requests = await fixture(page, setupPending)
    const snapshots = [
      ["setup-pending", "Setup pending", setupPending],
      ["disconnected", "Disconnected", configured()],
      ["waiting", "Scan with WeChat", configured({ state: "waiting", generation: 1, has_qr: true, can_start: false })],
      ["scanned", "Confirm in WeChat", configured({ state: "scanned", generation: 1, can_start: false })],
      ["refreshing", "Preparing QR code", configured({ state: "waiting", generation: 1, can_start: false })],
      ["refresh-failed", "QR refresh failed", configured({ state: "refresh_failed", generation: 1 })],
      ["connected", "Connected", configured({ state: "confirmed", generation: 1, can_start: false }, "connected")],
      ["reconnect", "Disconnected", configured({ state: "reconnect", generation: 1 })],
      ["pin-required", "Mobile PIN", configured({ state: "pin_required", generation: 1, can_start: false })],
    ] as const
    for (const [name, label, snapshot] of snapshots) {
      requests.setSnapshot(snapshot)
      await page.goto("/connections/wechat")
      await expect(status(page)).toHaveText(label)
      if (name === "waiting") await expect.poll(() => qr(page).evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(192)
      await expect(page.locator("html")).toHaveCSS("background-color", theme === "dark" ? "rgb(9, 9, 11)" : "rgb(255, 255, 255)")
      await page.screenshot({ path: testInfo.outputPath(`wechat-${name}-${theme}.png`), animations: "disabled" })
    }
  })
}

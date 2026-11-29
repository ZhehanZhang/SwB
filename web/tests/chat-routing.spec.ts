import { expect, test, type Page } from "@playwright/test"
import type { ChatMain, ChatMainChange, ChatRoutingBlock } from "../src/lib/chat-routing"

const csrf = "fixture-csrf"
const atlas = { slug: "atlas", name: "Atlas", kind: "agent" }
const nova = { slug: "nova", name: "Nova", kind: "agent" }
const targets = [atlas, nova]
const main = (agent: typeof atlas, level: string): ChatMain => ({ target: agent.slug, name: agent.name, level })
const slack: ChatRoutingBlock = {
  block: "studio-chat", title: "Slack",
  caps: {
    dm: true, groups: true, threads: true, mentions: true, native_commands: "slack", edit: true, reactions: true,
    attachments_in: false, attachments_out: false, typing: false, persona: true, owner_only: false,
    max_text: 4000, direct_only: false,
  },
  spaces: [{
    space: "Studio",
    main: main(atlas, "project"),
    chats: [
      { chat: "C123", name: "Design", dm: false, use: "coordinator", main: main(atlas, "project") },
      { chat: "D456", name: null, dm: true, use: "assistant", main: main(atlas, "project") },
    ],
  }, { space: "Field", main: null, chats: [] }],
}
const wechat: ChatRoutingBlock = {
  block: "private-chat", title: "WeChat ClawBot",
  caps: {
    dm: true, groups: false, threads: false, mentions: false, native_commands: null, edit: false, reactions: false,
    attachments_in: false, attachments_out: false, typing: false, persona: false, owner_only: true,
    max_text: 2000, direct_only: true,
  },
  spaces: [{
    space: "owner", main: null,
    chats: [{ chat: "owner-contact", name: "Private chat", dm: true, use: "assistant", main: null }],
  }],
}

async function fixture(page: Page, platform: "slack" | "wechat", { failFirstWrite = false } = {}) {
  const block = platform === "slack" ? slack : wechat
  const routes: ChatMainChange[] = []
  const snapshot = structuredClone(block)
  await page.route("**/auth/session", route => route.fulfill({
    json: { signed_in: true, via: "access", csrf, methods: { passkeys: 0, oidc: null, access: true } },
  }))
  await page.route("**/api/**", async route => {
    const request = route.request()
    const pathname = new URL(request.url()).pathname
    if (pathname === "/api/chat-routing") {
      if (request.method() === "GET") return route.fulfill({ json: { blocks: [snapshot], targets } })
      expect(request.method()).toBe("PUT")
      expect(request.headers()["x-csrf-token"]).toBe(csrf)
      const change = request.postDataJSON() as ChatMainChange
      routes.push(change)
      if (failFirstWrite && routes.length === 1) return route.fulfill({ status: 400, json: { error: "chat_main_not_saved" } })
      expect(change.block).toBe(block.block)
      const space = snapshot.spaces.find(entry => entry.space === change.space)!
      const agent = targets.find(entry => entry.slug === change.target)
      if (change.chat === "") {
        const original = block.spaces.find(entry => entry.space === change.space)!
        space.main = agent ? main(agent, "space") : original.main
        for (const chat of space.chats) if (chat.main?.level !== "chat") chat.main = space.main
      } else {
        const chat = space.chats.find(entry => entry.chat === change.chat)!
        chat.main = agent ? main(agent, "chat") : space.main
      }
      return route.fulfill({ json: snapshot })
    }
    if (pathname === `/api/connections/${platform}`) return route.fulfill({
      json: { platform, block: block.block, state: "connected", details: platform === "slack" ? {
        workspaces: [{ name: "Studio", connected: true, intake: "socket" }],
      } : {
        owner_id: "fixture-owner",
        login: { state: "confirmed", generation: 1, has_qr: false, can_start: false },
      } },
    })
    if (pathname === `/api/bot-identities/${block.block}`) return route.fulfill({
      json: { block: block.block, platform, spaces: [], identity: {
        name: "SwB", icon_url: "/avatars/swb.png", can_edit: false, permissions_url: null, overridden: false,
      } },
    })
    if (pathname === "/api/modes") return route.fulfill({
      json: { schema: { modes: ["off"], dm_modes: ["off"], actions: [], default: "off" }, spaces: [], dm: [] },
    })
    return route.fulfill({ status: 404, json: { error: "not_found" } })
  })
  await page.goto(`/connections/${platform}`)
  return routes
}

test("chat routing updates the space and individual chats independently", async ({ page }, testInfo) => {
  const routes = await fixture(page, "slack")
  const studio = page.getByRole("button", { name: "Answers here in Studio", exact: true })
  const design = page.getByRole("button", { name: "Answers here in Design", exact: true })
  const direct = page.getByRole("button", { name: "Answers here in D456", exact: true })
  const field = page.getByRole("button", { name: "Answers here in Field", exact: true })
  await expect(design).toHaveText("Atlas")
  await expect(field).toHaveText("Default agent")
  await design.click()
  await expect(page.getByRole("menuitemradio", { name: "Space default" })).toBeChecked()
  await page.getByRole("menuitemradio", { name: "Nova" }).click()
  await expect(design).toHaveText("Nova")
  await expect(direct).toHaveText("Atlas")
  await studio.click()
  await page.getByRole("menuitemradio", { name: "Nova" }).click()
  await expect(studio).toHaveText("Nova")
  await expect(direct).toHaveText("Nova")
  await studio.click()
  await page.getByRole("menuitemradio", { name: "Default agent" }).click()
  await expect(studio).toHaveText("Atlas")
  await expect(design).toHaveText("Nova")
  await expect(direct).toHaveText("Atlas")
  await design.click()
  await page.getByRole("menuitemradio", { name: "Space default" }).click()
  await expect(design).toHaveText("Atlas")
  expect(routes).toEqual([
    { block: slack.block, space: "Studio", chat: "C123", target: "nova" },
    { block: slack.block, space: "Studio", chat: "", target: "nova" },
    { block: slack.block, space: "Studio", chat: "", target: "" },
    { block: slack.block, space: "Studio", chat: "C123", target: "" },
  ])
  await page.getByRole("region", { name: "Answers here" }).screenshot({ path: testInfo.outputPath("chat-routing-mobile.png") })
})

test("a direct-only block shows a single space selector", async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 1280, height: 800 })
  const routes = await fixture(page, "wechat", { failFirstWrite: true })
  const answer = page.getByRole("button", { name: "Answers here", exact: true })
  await expect(answer).toHaveText("Default agent")
  await expect(page.getByRole("button", { name: /Answers here/ })).toHaveCount(1)
  await expect(page.getByText("Private chat", { exact: true })).toHaveCount(0)
  await expect(page.getByRole("heading", { name: "Channel modes" })).toHaveCount(0)
  await answer.click()
  await page.getByRole("menuitemradio", { name: "Atlas" }).click()
  await expect(page.getByRole("alert")).toHaveText("Save failed. Try again.")
  await expect(answer).toHaveText("Default agent")
  await answer.click()
  await page.getByRole("menuitemradio", { name: "Atlas" }).click()
  await expect(answer).toHaveText("Atlas")
  await expect(page.getByRole("alert")).toHaveCount(0)
  expect(routes).toEqual(Array.from({ length: 2 }, () => ({ block: wechat.block, space: "owner", chat: "", target: "atlas" })))
  await page.screenshot({ path: testInfo.outputPath("chat-routing-direct.png") })
})

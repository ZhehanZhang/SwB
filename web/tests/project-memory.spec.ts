import { expect, test, type Page } from "@playwright/test"

async function openProject(page: Page, key: unknown) {
  const memory = ["plan", key, "status", "next"].map((key, index) => ({
    id: `note-${index}`, key, title: `Note ${index}`, updated_at: null, by: null,
  }))
  const project = {
    slug: "demo", scope: "project:demo", name: "Demo project", archived: false, created_at: null,
    turn_cap: null, memory_count: memory.length, open_count: 0,
  }
  await page.route("**/auth/session", route => route.fulfill({
    json: { signed_in: true, via: "access", csrf: null, methods: { passkeys: 0, oidc: null, access: true } },
  }))
  await page.route("**/api/**", route => {
    const { pathname } = new URL(route.request().url())
    if (pathname === "/api/board/projects/demo") return route.fulfill({
      json: { project, claude_project: null, routes: [], conversations: [], history: [], memory },
    })
    if (pathname === "/api/companions") return route.fulfill({ json: { companions: [] } })
    return route.fulfill({ status: 404, json: { error: "not_found" } })
  })
  await page.goto("/projects/demo")
}

test("project memory shows the ID for a null key and keeps the scoped link", async ({ page }) => {
  await openProject(page, null)
  const note = page.getByRole("link", { name: "note-1", exact: true })
  await expect(note).toBeVisible()
  await expect(note).toHaveAttribute("href", "/memory?scope=project%3Ademo&id=note-1")
  await expect(page.getByRole("link", { name: "plan", exact: true })).toBeVisible()
  await note.click()
  await expect(page).toHaveURL("/memory?scope=project%3Ademo&id=note-1")
})

test("project memory shows a string key instead of the ID", async ({ page }) => {
  await openProject(page, "decisions")
  await expect(page.getByRole("link", { name: "decisions", exact: true }))
    .toHaveAttribute("href", "/memory?scope=project%3Ademo&id=note-1")
})

for (const key of [42, false, {}, [], undefined]) {
  test(`project memory rejects key: ${JSON.stringify(key)}`, async ({ page }) => {
    await openProject(page, key)
    await expect(page.getByText("Project unavailable", { exact: true })).toBeVisible()
  })
}

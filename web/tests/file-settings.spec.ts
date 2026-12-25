import { expect, test } from "@playwright/test"

test("Settings loads and saves file limits", async ({ page }, testInfo) => {
  let limits = {
    max_bundle_bytes: 209_715_200,
    max_file_bytes: 104_857_600,
    max_files: 2000,
    retention_days: 30,
    url_ttl_seconds: 300,
  }
  const updates = {
    max_bundle_bytes: 262_144_000,
    max_file_bytes: 79_167_488,
    max_files: 1000,
    retention_days: 14,
    url_ttl_seconds: 120,
  }
  await page.route("**/auth/session", route => route.fulfill({
    json: { signed_in: true, via: "access", csrf: "fixture-csrf", methods: { passkeys: 0, oidc: null, access: true } },
  }))
  await page.route("**/auth/passkeys", route => route.fulfill({ json: [] }))
  await page.route("**/api/companions", route => route.fulfill({ json: { companions: [] } }))
  await page.route("**/api/connections/*", route => route.fulfill({ status: 404, json: { error: "not_found" } }))
  await page.route("**/api/settings", route => route.fulfill({
    json: { version: "1.1.12", mcp_url: "/mcp", data_dir: "/data", owner_key_masked: null, host: "test", uptime_seconds: 60 },
  }))
  await page.route("**/api/settings/files", route => {
    const request = route.request()
    if (request.method() === "POST") {
      expect(request.headers()["x-csrf-token"]).toBe("fixture-csrf")
      expect(request.postDataJSON()).toEqual(updates)
      limits = { ...limits, ...request.postDataJSON() }
    } else {
      expect(request.method()).toBe("GET")
    }
    return route.fulfill({ json: limits })
  })
  let deliveries = { body_seconds: 604_800 }
  await page.route("**/api/settings/deliveries", route => {
    const request = route.request()
    if (request.method() === "POST") {
      expect(request.headers()["x-csrf-token"]).toBe("fixture-csrf")
      expect(request.postDataJSON()).toEqual({ body_seconds: 1_209_600 })
      deliveries = request.postDataJSON()
    }
    return route.fulfill({ json: deliveries })
  })

  await page.goto("/settings")
  await expect(page.getByRole("region", { name: "Server", exact: true }).getByText("1.1.12")).toBeVisible()
  const files = page.getByRole("region", { name: "Files", exact: true })
  const save = files.getByRole("button", { name: "Save", exact: true })
  const fields = [
    ["Bundle size limit (MB)", "200", "250"],
    ["File size limit (MB)", "100", "75.5"],
    ["Files per message", "2000", "1000"],
    ["File retention (days)", "30", "14"],
    ["Link lifetime (seconds)", "300", "120"],
  ]
  await expect(save).toBeDisabled()
  for (const [label, initial, next] of fields) {
    const field = files.getByRole("spinbutton", { name: label, exact: true })
    await expect(field).toHaveValue(initial)
    await field.fill(next)
  }
  const retention = files.getByRole("spinbutton", { name: "File retention (days)", exact: true })
  await retention.fill("0")
  await expect(save).toBeDisabled()
  await retention.fill("14")
  const saved = page.waitForResponse(response => response.url().endsWith("/api/settings/files") && response.request().method() === "POST")
  await save.click()
  expect((await saved).ok()).toBe(true)
  await expect(save).toBeDisabled()

  await page.reload()
  for (const [label, , next] of fields) {
    await expect(files.getByRole("spinbutton", { name: label, exact: true })).toHaveValue(next)
  }
  const webhooks = page.getByRole("region", { name: "Webhooks", exact: true })
  const payloads = webhooks.getByRole("spinbutton", { name: "Payload retention (days)", exact: true })
  await expect(payloads).toHaveValue("7")
  await payloads.fill("0")
  await expect(webhooks.getByRole("button", { name: "Save", exact: true })).toBeDisabled()
  await payloads.fill("14")
  await webhooks.getByRole("button", { name: "Save", exact: true }).click()
  await expect(webhooks.getByRole("button", { name: "Save", exact: true })).toBeDisabled()
  await page.reload()
  await expect(payloads).toHaveValue("14")
  const path = testInfo.outputPath("file-settings.png")
  await files.evaluate(section => section.scrollIntoView({ block: "center" }))
  await files.screenshot({ path, animations: "disabled" })
  await testInfo.attach("File settings", { path, contentType: "image/png" })
})

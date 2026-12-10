import { once } from 'node:events';
import { readFileSync, readdirSync } from 'node:fs';
import { createServer, get, type ServerResponse } from 'node:http';
import { resolve } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { locales, localize } from '../../lib/i18n';
import { compactHeader, headerControl } from './header-controls';
import { observeLayoutShifts, readLayoutShifts } from './layout-shifts';

const origin = 'https://my-swb.example.net:9443';
const example = 'https://swb.example.com';
const start = '/docs/v1.1/get-started';
const claude = '/docs/setup/claude';
const install = '/docs/install';
const deploy = '/docs/deploy';
const cloudflare = '/docs/cloudflare';
const connect = '/docs/connect';
const addressKey = 'swb-address';
const label = 'Your SwB address';
const promptDirectory = resolve(__dirname, '../../../docs/prompts');
const archivedPromptDirectory = resolve(__dirname, '../../../docs/versions/1.1/prompts');

const docs = (page: Page) => page.locator('.swb-mdx');
const address = (page: Page) => page.locator('[data-get-started]').getByRole('textbox', { name: label });
const indicator = (page: Page) => headerControl(page, 'address');
const clipboard = (page: Page) => page.evaluate(() => navigator.clipboard.readText());
const stored = (page: Page) => page.evaluate((key) => localStorage.getItem(key), addressKey);

async function openGetStarted(page: Page) {
  await page.goto(`${start}?agents=claude`);
  await expect(page.locator('[data-get-started]')).toHaveAttribute('data-ready', 'true');
}

async function copyBlock(page: Page, value: string) {
  const code = docs(page).locator('figure.shiki').filter({ hasText: value });
  await expect(code.locator('pre')).toContainText(value);
  await code.getByRole('button', { name: 'Copy Text' }).click();
  expect(await clipboard(page)).toBe(value);
}

test('persists one address for Get started, docs, copy and Open in actions', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text());
  });

  await openGetStarted(page);
  await expect(await indicator(page)).toHaveAccessibleName(label);
  await address(page).fill(`${origin}/mcp`);
  await address(page).press('Enter');
  expect(await stored(page)).toBe(origin);
  await page.reload();
  await expect(address(page)).toHaveValue(origin);
  const prompt = readFileSync(resolve(archivedPromptDirectory, 'claude.md'), 'utf8').replaceAll(example, origin);
  const getStarted = page.getByRole('region', { name: 'Claude', exact: true });
  await expect(getStarted.locator('pre')).toHaveText(prompt);
  await getStarted.getByRole('button', { name: 'Copy prompt' }).click();
  expect(await clipboard(page)).toBe(prompt);
  const open = await getStarted.getByRole('link', { name: 'Open in Claude' }).getAttribute('href');
  expect(new URL(open!).searchParams.get('q')).toBe(prompt);

  await page.goto(claude);
  const setup = docs(page).locator('figure.swb-prompt');
  await expect(setup.locator('pre')).toContainText(`${origin}/mcp`);
  for (const app of ['Claude', 'ChatGPT']) {
    const url = await setup.getByRole('link', { name: `Open in ${app}` }).getAttribute('href');
    expect(new URL(url!).searchParams.get('q')).toBe(await setup.locator('pre').textContent());
  }
  await setup.getByRole('button', { name: 'Copy prompt' }).click();
  expect(await clipboard(page)).toBe(await setup.locator('pre').textContent());
  await copyBlock(page, `${origin}/mcp`);
  await docs(page).getByRole('tab', { name: 'Team or Enterprise' }).click();
  await docs(page).getByRole('tab', { name: 'Personal plan' }).click();
  await expect(docs(page).locator('figure.shiki code')).toHaveText(`${origin}/mcp`);

  await page.goto(install);
  await copyBlock(page, `curl -fsS ${origin}/healthz`);
  await expect(docs(page).locator('pre').filter({ hasText: 'http://127.0.0.1:8870/healthz' })).toBeVisible();
  await page.evaluate(() => Object.assign(window, { swbSoftNavigation: true }));
  await docs(page).getByRole('link', { name: 'Docker Compose' }).click();
  await expect(page).toHaveURL(`${deploy}#docker-compose`);
  expect(await page.evaluate(() => Reflect.get(window, 'swbSoftNavigation'))).toBe(true);
  await docs(page).getByRole('link', { name: 'Cloudflare', exact: true }).click();
  await expect(page).toHaveURL(cloudflare);
  await copyBlock(page, `SWB_PUBLIC_URL=${origin}`);
  await expect(docs(page).getByRole('link', { name: /^check the public address$/i })).toHaveAttribute('href', `${origin}/healthz`);

  await page.goto(connect);
  await expect(docs(page).getByText(`${origin}/mcp`, { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Copy Markdown' }).click();
  await expect.poll(() => clipboard(page)).toContain(`Use your public MCP address, for example \`${origin}/mcp\``);

  await page.goto('/docs/setup/claude-code');
  await page.getByRole('button', { name: 'Copy Markdown' }).click();
  await expect.poll(() => clipboard(page)).toContain(`claude mcp add --transport http --scope user swb ${origin}/mcp`);

  await page.goto('/docs/v1.1/setup/coding-agent');
  await docs(page).getByRole('tab', { name: 'Codex' }).click();
  await copyBlock(page, `[mcp_servers.swb]\nurl = "${origin}/mcp"`);

  await page.goto('/docs/setup/codex');
  await copyBlock(page, `[mcp_servers.swb]\nurl = "${origin}/mcp"`);
  expect(errors).toEqual([]);
});

test('copies a fragment link, edits from the popover and clears the address everywhere', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(`${cloudflare}?tab=remote#named-tunnel&swb=${encodeURIComponent(origin)}`);
  await expect(page).toHaveURL(`${cloudflare}?tab=remote#named-tunnel`);
  await (await indicator(page)).click();
  const popover = page.getByRole('dialog').last();
  await expect(popover.getByRole('textbox', { name: label })).toHaveValue(origin);
  await popover.getByRole('button', { name: 'Copy link' }).click();
  const share = new URL(await clipboard(page));
  expect(share.search).toBe('?tab=remote');
  expect(share.hash).toBe(`#named-tunnel&swb=${encodeURIComponent(origin)}`);

  const update = 'https://other-swb.example.org';
  await popover.getByRole('textbox', { name: label }).fill(update);
  await popover.getByRole('textbox', { name: label }).press('Enter');
  await expect(docs(page).getByRole('link', { name: /^check the public address$/i })).toHaveAttribute('href', `${update}/healthz`);
  const clear = popover.getByRole('button', { name: 'Clear address' });
  await clear.click();
  await expect(await indicator(page)).toHaveAccessibleName(label);
  await expect(popover.getByRole('textbox', { name: label })).toBeFocused();
  await expect(popover.getByRole('textbox', { name: label })).toHaveValue('');
  await expect(clear).toHaveCount(0);
  await expect(popover.getByRole('button', { name: 'Copy link' })).toBeDisabled();
  await page.keyboard.press('Escape');
  await expect(docs(page).getByRole('link', { name: /^check the public address$/i })).toHaveAttribute('href', `${example}/healthz`);
  await copyBlock(page, `SWB_PUBLIC_URL=${example}`);
  expect(await stored(page)).toBeNull();
  await openGetStarted(page);
  await expect(address(page)).toHaveValue('');
  await expect(docs(page).getByRole('region', { name: 'Claude', exact: true }).locator('pre')).toContainText(example);
});

test('a shared Deploy section link stores the address and scrolls to the heading', async ({ page }) => {
  await page.goto(`${deploy}#fly&swb=${encodeURIComponent(origin)}`);
  await expect(page).toHaveURL(`${deploy}#fly`);
  await expect.poll(() => stored(page)).toBe(origin);
  const heading = docs(page).locator('#fly');
  await expect(heading).toBeInViewport({ ratio: 1 });
  await expect.poll(() => heading.evaluate((node) =>
    Math.abs(node.getBoundingClientRect().top - parseFloat(getComputedStyle(node).scrollMarginTop))
  )).toBeLessThanOrEqual(1);
});

test('address trigger matches the language control and its aligned joined panel saves explicitly', async ({ page }) => {
  await page.goto(`${install}?swb=${encodeURIComponent(origin)}`);
  const trigger = await indicator(page);
  await expect(trigger).toHaveAccessibleName(`${label} ${new URL(origin).host}`);
  const dimensions = await page.locator(compactHeader(page) ? '[data-sheet-item="address"], [data-sheet-item="language"]' : '[data-header-item="address"], [data-header-item="language"]').evaluateAll((buttons) => buttons.map((button) => {
    const style = getComputedStyle(button);
    const svg = button.querySelector('svg')!;
    return {
      height: style.height, width: style.width, radius: style.borderRadius, padding: style.padding,
      icon: Math.round(svg.getBoundingClientRect().width * 100) / 100, stroke: getComputedStyle(svg).strokeWidth,
    };
  }));
  expect(dimensions).toHaveLength(2);
  expect(dimensions[0]).toEqual(dimensions[1]);
  await trigger.click();

  const popover = page.getByRole('dialog', { name: label });
  const input = popover.getByRole('textbox', { name: label });
  const save = popover.getByRole('button', { name: 'Save' });
  const clear = popover.getByRole('button', { name: 'Clear address' });
  const copy = popover.getByRole('button', { name: 'Copy link' });
  const field = popover.locator('[data-address-field]');
  const saved = field.locator('[data-address-saved]');
  await expect(copy).toHaveAttribute('title', 'Copy link');
  await expect(popover).toBeFocused();
  await expect(input).toHaveValue(origin);
  await popover.evaluate((panel) => Promise.all(panel.getAnimations().map((animation) => animation.finished)));
  const [buttonBox, panelBox, fieldBox, inputBox, clearBox, copyBox, saveBox] = await Promise.all(
    [trigger, popover, field, input, clear, copy, save].map((item) => item.boundingBox()),
  );
  const width = page.viewportSize()!.width;
  const panelRight = panelBox!.x + panelBox!.width;
  if (width === 390) {
    expect(Math.abs(panelBox!.x - 20)).toBeLessThanOrEqual(1);
    expect(Math.abs(panelRight - width + 20)).toBeLessThanOrEqual(1);
  } else {
    expect(panelBox!.width).toBe(320);
    expect(Math.abs(panelRight - buttonBox!.x - buttonBox!.width)).toBeLessThanOrEqual(1);
  }
  expect(copyBox!.y + copyBox!.height).toBeLessThanOrEqual(fieldBox!.y);
  expect(inputBox!.x + inputBox!.width).toBeLessThanOrEqual(clearBox!.x);
  expect(clearBox!.x + clearBox!.width).toBeLessThanOrEqual(saveBox!.x);
  expect(saveBox!.x + saveBox!.width).toBeLessThan(fieldBox!.x + fieldBox!.width);
  await expect(save).toHaveCSS('border-inline-start-width', '1px');
  expect(saveBox!.height).toBe(inputBox!.height);

  await page.keyboard.press('Tab');
  await expect(input).toBeFocused();
  await input.fill('example');
  await save.click();
  await expect(input).toHaveAttribute('aria-invalid', 'true');
  expect(await stored(page)).toBe(origin);
  const update = 'https://new-swb.example.org';
  await input.fill(`${update}/mcp`);
  await input.press('Tab');
  expect(await stored(page)).toBe(origin);
  await save.click();
  await expect(input).toHaveValue(update);
  expect(await stored(page)).toBe(update);
  await expect(saved).toBeVisible();
  await expect(saved).toBeHidden({ timeout: 2500 });
  await input.fill(origin);
  await input.press('Enter');
  await expect(saved).toBeVisible();
  await expect(popover.getByText('Address saved', { exact: true })).toHaveAttribute('role', 'status');
  expect(await stored(page)).toBe(origin);
  await input.fill(update);
  await expect(saved).toBeHidden();
  await page.keyboard.press('Escape');
  await expect(popover).toBeHidden();
  await expect(trigger).toBeFocused();
});

test('sets an address from the landing page and imports links on About', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto('/');
  await (await indicator(page)).click();
  const panel = page.getByRole('dialog', { name: label });
  const input = panel.getByRole('textbox', { name: label });
  await expect(input).toHaveValue('');
  await expect(panel.getByRole('button', { name: 'Clear address' })).toHaveCount(0);
  await expect(panel.getByRole('button', { name: 'Copy link' })).toBeDisabled();
  await input.fill(example);
  await input.press('Enter');
  await panel.getByRole('button', { name: 'Copy link' }).click();
  const shared = new URL(await clipboard(page));
  expect(shared.search).toBe('');
  expect(shared.hash).toBe(`#swb=${encodeURIComponent(example)}`);
  await page.goto(`/about${shared.hash.replace(encodeURIComponent(example), encodeURIComponent(origin))}`);
  await expect(page).toHaveURL('/about');
  await expect(await indicator(page)).toHaveAccessibleName(`${label} ${new URL(origin).host}`);
  await openGetStarted(page);
  await expect(address(page)).toHaveValue(origin);
});

test('accepts fragment and query prefill and preserves anchors and picker state', async ({ page }) => {
  await page.goto(`${claude}?swb=${encodeURIComponent(`${origin}/mcp`)}#copy-the-setup-prompt`);
  await expect(page).toHaveURL(`${claude}#copy-the-setup-prompt`);
  await expect(await indicator(page)).toHaveAttribute('title', 'my-swb.example.net:9443');
  expect(await stored(page)).toBe(origin);

  const second = 'https://next-swb.example.org';
  await page.goto(`${start}?agents=claude&run=server#swb=${encodeURIComponent(second)}&claude`);
  await expect(page).toHaveURL(`${start}?agents=claude&run=server#claude`);
  await expect(address(page)).toHaveValue(second);
  await expect(docs(page).getByRole('button', { name: 'On your server' })).toHaveAttribute('aria-pressed', 'true');
  await expect(docs(page).getByRole('button', { name: 'Claude', exact: true })).toHaveAttribute('aria-pressed', 'true');

  await page.evaluate((value) => { location.hash = `swb=${encodeURIComponent(value)}&claude`; }, origin);
  await expect(page).toHaveURL(`${start}?agents=claude&run=server#claude`);
  await expect(address(page)).toHaveValue(origin);
});

test('prefills and fits the joined address panel in all eight locales', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  for (const locale of locales) {
    const path = localize(locale, install);
    await page.goto(`${path}#swb=${encodeURIComponent(origin)}`);
    const trigger = await headerControl(page, 'address');
    await expect(trigger).toHaveAttribute('title', new URL(origin).host);
    await expect(page).toHaveURL(path);
    await trigger.click();
    const panel = page.getByRole('dialog').last();
    await expect(panel.getByRole('textbox')).toHaveValue(origin);
    const overflow = await panel.evaluate((element) => {
      const { left, right } = element.getBoundingClientRect();
      return Math.max(20 - left, right - innerWidth + 20, ...[...element.querySelectorAll('label, button')].map((control) => {
        const rect = control.getBoundingClientRect();
        return Math.max(left - rect.left, rect.right - right, control.scrollWidth - control.clientWidth);
      }));
    });
    expect(overflow, locale).toBeLessThanOrEqual(1);
    await expect(panel.getByRole('button')).toHaveCount(3);
  }
});

test('rejects hostile field, fragment and query input without changing the saved address', async ({ page }) => {
  const dialogs: string[] = [];
  page.on('dialog', async (dialog) => { dialogs.push(dialog.message()); await dialog.dismiss(); });
  await page.goto(`${start}?agents=claude#swb=${encodeURIComponent(origin)}`);
  await expect(address(page)).toHaveValue(origin);
  for (const value of ['javascript:alert(1)', 'https://user:pw@x.com', 'https://x.com"><script>alert(1)</script>', 'https://swb。example.net', 'http://example.com']) {
    await address(page).fill(value);
    await address(page).press('Enter');
    await expect(address(page)).toHaveAttribute('aria-invalid', 'true');
    expect(await stored(page)).toBe(origin);
    for (const location of [`${claude}#swb=${encodeURIComponent(value)}`, `${claude}?swb=${encodeURIComponent(value)}`]) {
      await page.goto(location);
      await expect(await indicator(page)).toHaveAttribute('title', 'my-swb.example.net:9443');
      await expect(page).toHaveURL(location);
      expect(await stored(page)).toBe(origin);
    }
    await openGetStarted(page);
  }
  await address(page).fill('');
  await address(page).press('Enter');
  expect(await stored(page)).toBe(origin);
  expect(dialogs).toEqual([]);
});

test('keeps server HTML, RSC, Markdown, llms text and all prompt files canonical', async ({ request }) => {
  const html = await request.get(`${claude}?swb=${encodeURIComponent(origin)}`);
  expect(html.ok()).toBe(true);
  expect(await html.text()).toContain(`${example}/mcp`);
  expect(await html.text()).not.toContain(origin);
  const rsc = await request.get(`${claude}?swb=${encodeURIComponent(origin)}`, { headers: { RSC: '1' } });
  expect(rsc.headers()['content-type']).toContain('text/x-component');
  expect(await rsc.text()).toContain(`${example}/mcp`);
  expect(await rsc.text()).not.toContain(origin);
  for (const path of [`${claude}.mdx`, '/llms-full.txt']) {
    const response = await request.get(`${path}?swb=${encodeURIComponent(origin)}`);
    expect(response.ok()).toBe(true);
    expect(await response.text()).toContain(`${example}/mcp`);
    expect(await response.text()).not.toContain(origin);
  }
  const index = await request.get('/llms.txt');
  const sharedIndex = await request.get(`/llms.txt?swb=${encodeURIComponent(origin)}`);
  const indexText = await index.text();
  expect(await sharedIndex.text()).toBe(indexText);
  expect(indexText).toContain('/prompts/claude.md');
  expect(indexText).toContain('/prompts/matrix.md');
  expect(indexText).toContain('/prompts/wechat.md');
  expect(indexText).toContain('/prompts/lark.md');
  expect(indexText).toContain('/prompts/imessage.md');
  expect(indexText).toContain('/prompts/github-copilot.md');
  expect(indexText).toContain('/prompts/cursor.md');
  const files = readdirSync(promptDirectory).filter((file) => file.endsWith('.md'));
  expect(files).toHaveLength(61);
  expect(files).toContain('antigravity-cloud.md');
  expect(files).toContain('cursor.md');
  expect(files).toContain('openclaw.md');
  expect(files).toContain('rex.md');
  expect(files).toContain('muse-code.md');
  expect(files).toContain('vibe-kanban.md');
  expect(files).toEqual(expect.arrayContaining(['cline.md', 'fx.md', 'kiro.md', 'omp.md', 'pi.md']));
  for (const file of files) {
    expect(indexText).toContain(`/prompts/${file}`);
    const response = await request.get(`/prompts/${file}?swb=${encodeURIComponent(origin)}`);
    expect(response.ok()).toBe(true);
    expect((await response.body()).equals(readFileSync(resolve(promptDirectory, file))), file).toBe(true);
  }
});

test('long saved addresses leave docs CLS below 0.01', async ({ page }) => {
  const long = `https://${'a'.repeat(50)}.${'b'.repeat(50)}.${'c'.repeat(50)}.example.org:9443`;
  await page.addInitScript(observeLayoutShifts);
  await page.addInitScript(({ key, address }) => localStorage.setItem(key, address), { key: addressKey, address: long });
  for (const path of [claude, deploy, cloudflare, connect]) {
    await page.goto(path);
    await expect(await indicator(page)).toHaveAttribute('title', new URL(long).host);
    if (path !== deploy) {
      await expect(docs(page).getByText(new RegExp(long.replaceAll('.', '\\.'))).first()).toBeVisible();
    }
    await page.evaluate(async () => {
      await document.fonts.ready;
      await new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
    });
    const shifts = await page.evaluate(readLayoutShifts);
    const total = shifts.reduce((sum, { value }) => sum + value, 0);
    console.info(`${path} CLS ${total}`);
    expect(total, `${path}\n${JSON.stringify(shifts)}`).toBeLessThan(0.01);
  }
});

test('reserves the desktop TOC column before its markup arrives', async ({ page }) => {
  const layout = () => page.locator('.swb-mdx').evaluate((article) => {
    const { x, width } = article.getBoundingClientRect();
    return { x, width };
  });
  await page.goto(claude);
  const complete = await layout();
  await page.route('**/docs/setup/claude', async (route) => {
    const response = await route.fetch();
    const html = await response.text();
    expect(html).toContain('xl:layout:[--fd-toc-width:268px]');
    await route.fulfill({ response, body: html.replaceAll('xl:layout:[--fd-toc-width:268px]', '') });
  });
  await page.route('**/_next/static/**/*.js', (route) => route.abort());
  await page.reload();
  expect(await layout()).toEqual(complete);
});

test('reserves the desktop sidebar column before its markup arrives', async ({ page, request, baseURL, viewport }) => {
  test.skip(!viewport || viewport.width < 768, 'The sidebar is a drawer on mobile.');
  const response = await request.get(claude);
  expect(response.ok()).toBe(true);
  const html = await response.text();
  const split = html.indexOf('<div data-sidebar-placeholder');
  expect(split).toBeGreaterThan(0);
  const upstream = new URL(baseURL!).origin;
  let documentResponse: ServerResponse | undefined;
  const server = createServer((incoming, outgoing) => {
    if (incoming.url === claude) {
      documentResponse = outgoing;
      outgoing.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' });
      outgoing.write(html.slice(0, split));
      return;
    }
    get(upstream + incoming.url, (asset) => {
      outgoing.writeHead(asset.statusCode!, asset.headers);
      asset.pipe(outgoing);
    }).on('error', () => outgoing.destroy());
  });
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  try {
    const address = server.address();
    if (!address || typeof address === 'string') throw new Error('Expected a TCP address');
    await page.goto(`http://127.0.0.1:${address.port}${claude}`, { waitUntil: 'commit' });
    await page.waitForFunction(() => performance.getEntriesByName('first-contentful-paint').length > 0);

    const sidebar = page.locator('#nd-sidebar');
    const column = () => page.locator('.swb-docs').evaluate((layout) =>
      getComputedStyle(layout).getPropertyValue('--fd-sidebar-col').trim(),
    );
    await expect(sidebar).toHaveCount(0);
    expect(await column()).toBe('268px');
    documentResponse!.end(html.slice(split));
    await expect(sidebar).toBeVisible();
    expect(await column()).toBe('268px');
  } finally {
    server.closeAllConnections();
    await new Promise<void>((resolve) => server.close(() => resolve()));
  }
});

test('adds the existing Webhooks prompt and guide to the picker', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(`${start}?agents=webhook`);
  await expect(docs(page).getByRole('button', { name: 'Webhooks' })).toHaveAttribute('aria-pressed', 'true');
  const section = docs(page).getByRole('region', { name: 'Webhooks' });
  await expect(section.getByRole('link', { name: 'Full guide' })).toHaveAttribute('href', '/docs/setup/webhooks');
  await section.getByRole('button', { name: 'Copy prompt' }).click();
  expect(await clipboard(page)).toBe(readFileSync(resolve(archivedPromptDirectory, 'webhook.md'), 'utf8'));
});

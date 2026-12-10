import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { locales, localize } from '../../lib/i18n';

const origin = 'https://my-swb.example.com';
const example = 'https://swb.example.com';
const fragment = `swb=${encodeURIComponent(origin)}`;
const docs = resolve(__dirname, '../../../docs');
const stored = (page: Page) => page.evaluate(() => localStorage.getItem('swb-address'));

test('Connect lists all 49 apps with a full row and a link to each guide in every language', async ({ page }) => {
  for (const lang of locales) {
    await page.goto(localize(lang, '/docs/connect'));
    const rows = page.locator('[data-app-row]');
    await expect(rows).toHaveCount(49);
    expect(await rows.evaluateAll((nodes) => new Set(nodes.map((node) => node.getAttribute('data-app-row'))).size)).toBe(49);
    for (const row of await rows.all()) {
      const id = (await row.getAttribute('data-app-row'))!;
      await expect(row.locator('a')).toHaveAttribute('href', localize(lang, `/docs/setup/${id}`));
      await expect(row.locator('.swb-mark-tile').first()).toBeVisible();
      const cells = await row.locator('td').allTextContents();
      expect(cells, `${lang} ${id}`).toHaveLength(3);
      cells.forEach((cell) => expect(cell.trim()).not.toBe(''));
    }
  }
});

test('Amp cloud setup links redirect to the single Amp guide', async ({ page }) => {
  for (const lang of locales) {
    const from = localize(lang, '/docs/setup/amp-cloud');
    const to = localize(lang, '/docs/setup/amp');
    expect((await page.goto(from))?.status()).toBe(200);
    await expect(page).toHaveURL(new RegExp(to + '$'));
    await expect(page.locator('#cloud-threads')).toBeVisible();
    await expect(page.locator('#local-threads')).toBeVisible();
  }
});

test('Connect stacks each app on a phone without horizontal overflow', async ({ page }) => {
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 800 });
    for (const lang of locales) {
      await page.goto(localize(lang, '/docs/connect'));
      await expect(page.locator('[data-app-row]').first()).toBeVisible();
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth), `${lang} ${width}`).toBe(true);
      expect(await page.locator('[data-app-row]').first().evaluate((row) => getComputedStyle(row).display)).toBe('block');
    }
  }
});

test('latest docs and prompts never contain the owner address or a Replace instruction', () => {
  const walk = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const path = resolve(dir, entry.name);
    return entry.isDirectory() ? walk(path) : [path];
  });
  for (const file of [...locales.flatMap((lang) => walk(resolve(docs, lang))), ...walk(resolve(docs, 'prompts'))].filter((path) => /\.mdx?$/.test(path))) {
    const text = readFileSync(file, 'utf8');
    expect(text, file).not.toContain('swb.zheha.nz');
    expect(text, file).not.toMatch(/Replace[^\n]{0,60}(example address|swb\.example\.com)|with (my|your) SwB (MCP )?address/i);
    expect(text, file).not.toMatch(/swb\.example\.com`?[^\n]{0,24}(替换|替換|Reemplaza|Remplacez|Ersetzen|바꾸|置き換)/);
  }
});

test('shows the example address as a fillable value until an address is set', async ({ page }) => {
  await page.goto('/docs/setup/claude-code');
  const fill = page.locator('.swb-mdx [data-swb-fill]').first();
  await expect(fill).toHaveText(example);
  await expect(page.getByRole('button', { name: 'Set your address' })).toBeVisible();
  expect(await stored(page)).toBeNull();
});

test('a fragment sets the address in every instance, persists across pages and keeps heading anchors', async ({ page }) => {
  await page.goto(`/docs/setup/claude-code#${fragment}`);
  await expect(page.locator('.swb-mdx')).toContainText(origin);
  await expect(page.locator('.swb-mdx [data-swb-fill]')).toHaveCount(0);
  await page.getByRole('button', { name: 'Set your address' }).click();
  await expect(page.getByRole('textbox', { name: 'Your SwB address' })).toHaveValue(origin);
  await page.keyboard.press('Escape');
  expect(await stored(page)).toBe(origin);
  await page.goto('/docs/cloudflare');
  await expect(page.locator('.swb-mdx')).toContainText(origin);
  await expect(page.locator('.swb-mdx')).not.toContainText(example);
  await page.goto(`/docs/connect#add-swb-to-an-agent&${fragment}`);
  await expect(page.getByRole('heading', { name: 'Add SwB to an agent' })).toBeInViewport();
  expect(await stored(page)).toBe(origin);
});

test('the Set address control validates, stores and updates the page and its copy buttons', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto('/docs/setup/claude-code');
  await page.getByRole('button', { name: 'Set your address' }).click();
  const field = page.getByRole('textbox', { name: 'Your SwB address' });
  await field.fill('not an address');
  await field.press('Enter');
  await expect(field).toHaveAttribute('aria-invalid', 'true');
  expect(await stored(page)).toBeNull();
  await field.fill(origin);
  await field.press('Enter');
  await expect.poll(() => stored(page)).toBe(origin);
  await page.keyboard.press('Escape');
  await expect(page.locator('.swb-mdx')).not.toContainText(example);
  const block = page.locator('.swb-mdx figure.shiki').filter({ hasText: origin }).first();
  await block.getByRole('button', { name: 'Copy Text' }).click();
  const copied = await page.evaluate(() => navigator.clipboard.readText());
  expect(copied).toContain(origin);
  expect(copied).not.toContain(example);
});

test('the copy button never covers an example address in a code block', async ({ page }) => {
  for (const path of ['/docs/setup/claude-code', '/docs/setup/codex', '/docs/setup/openclaw']) {
    await page.goto(path);
    await expect(page.locator('.swb-mdx [data-swb-fill]').first()).toBeVisible();
    const overlaps = await page.locator('.swb-mdx figure.shiki').evaluateAll((figures) => figures.flatMap((figure) => {
      const button = figure.querySelector('button')!.getBoundingClientRect();
      const scroller = figure.querySelector('.fd-scroll-container')!.getBoundingClientRect();
      return [...figure.querySelectorAll('[data-swb-fill]')].flatMap((fill) => Array.from(fill.getClientRects()).map((box) => {
        const right = Math.min(box.right, scroller.right);
        return right > button.left && box.left < button.right && box.bottom > button.top && box.top < button.bottom;
      }));
    }));
    expect(overlaps.length, path).toBeGreaterThan(0);
    expect(overlaps.some(Boolean), path).toBe(false);
  }
});

test('the copy button never covers the text of a plain code block', async ({ page }) => {
  for (const path of ['/docs/setup/cmux', '/docs/setup/claude-code']) {
    await page.goto(path);
    const overlaps = await page.locator('.swb-mdx figure.shiki').evaluateAll((figures) => figures.flatMap((figure) => {
      const button = figure.querySelector('button')!.getBoundingClientRect();
      const scroller = figure.querySelector('.fd-scroll-container')!.getBoundingClientRect();
      const range = document.createRange();
      range.selectNodeContents(figure.querySelector('pre')!);
      return Array.from(range.getClientRects()).map((box) => {
        const right = Math.min(box.right, scroller.right);
        return right > button.left && box.left < button.right && box.bottom > button.top && box.top < button.bottom;
      });
    }));
    expect(overlaps.length, path).toBeGreaterThan(0);
    expect(overlaps.some(Boolean), path).toBe(false);
  }
});

test('keeps the Connect headings that other pages link to', async ({ page }) => {
  await page.goto('/docs/connect');
  for (const id of ['add-swb-to-an-agent', 'agent-guidance', 'connect-with-a-pairing-code', 'inbox-event-stream', 'setup-prompts']) {
    await expect(page.locator(`#${id}`), id).toHaveCount(1);
  }
  await page.goto('about:blank');
  await page.goto(`/docs/connect#inbox-event-stream&${fragment}`);
  await expect(page.locator('#inbox-event-stream')).toBeInViewport();
});

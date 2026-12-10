import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { locales, localize, type Locale } from '../../lib/i18n';

async function openSidebar(page: Page) {
  const mobile = page.viewportSize()!.width < 768;
  if (mobile) await page.locator('[data-docs-actions] button[aria-controls="nd-sidebar-mobile"]').click();
  return page.locator(mobile ? '#nd-sidebar-mobile' : '#nd-sidebar');
}

const visibleItems = (sidebar: Locator) => sidebar.locator('[data-radix-scroll-area-viewport]').locator('p, hr, a, button').filter({ visible: true });
test('nests the docs in folders and opens only the active branch', async ({ page }) => {
  await page.goto('/docs/deploy');
  const sidebar = await openSidebar(page);
  await expect(visibleItems(sidebar)).toHaveText([
    'Get started', 'Apps', 'How it works', 'Deploy', 'Self-hosting', 'Cloudflare', 'Updating', 'Reference', '', 'FAQ', 'About',
  ]);
  await expect(sidebar.getByRole('link', { name: 'Deploy', exact: true })).toHaveAttribute('aria-current', 'page');
  await expect(sidebar.getByRole('link', { name: 'Updating', exact: true })).toHaveAttribute('href', '/docs/updating');
  await expect(sidebar.getByRole('link', { name: 'Cloudflare', exact: true })).toHaveAttribute('href', '/docs/cloudflare');
  await expect(sidebar.getByRole('link', { name: 'Install', exact: true })).toBeHidden();
  await expect(sidebar.getByRole('link', { name: 'Muse', exact: true })).toBeHidden();
  await expect(sidebar.getByRole('link', { name: 'Tools', exact: true })).toBeHidden();
});

test('lists every app inside Apps in three groups', async ({ page }) => {
  await page.goto('/docs/setup/claude');
  const sidebar = await openSidebar(page);
  await expect(visibleItems(sidebar)).toHaveText([
    'Get started', 'Apps', 'First-Party Agents', 'Claude Projects', 'Claude', 'Claude Code', 'ChatGPT', 'ChatGPT dots', 'Codex', 'Grok', 'Grok Bot', 'Antigravity', 'Antigravity CLI', 'Muse', 'Muse Code',
    'Third Party Agents & ADEs', 'Chat Platforms & Events',
    'How it works', 'Deploy', 'Reference', '', 'FAQ', 'About',
  ]);
  await expect(sidebar.getByRole('link', { name: 'Claude', exact: true })).toHaveAttribute('aria-current', 'page');
  await expect(sidebar.getByRole('link', { name: 'Antigravity', exact: true })).toHaveAttribute('href', '/docs/setup/antigravity-cloud');
  for (const folder of ['Third Party Agents & ADEs', 'Chat Platforms & Events']) {
    await expect(sidebar.getByRole('button', { name: folder, exact: true })).toHaveAttribute('aria-expanded', 'false');
  }
  await sidebar.getByRole('button', { name: 'Chat Platforms & Events', exact: true }).click();
  await expect(visibleItems(sidebar).filter({ hasText: /^(Slack|GitHub|Webhooks)$/ })).toHaveText(['Slack', 'GitHub', 'Webhooks']);
  await sidebar.getByRole('button', { name: 'Third Party Agents & ADEs', exact: true }).click();
  await expect(sidebar.getByRole('link', { name: 'Amp', exact: true })).toHaveAttribute('href', '/docs/setup/amp');
  await expect(sidebar.getByRole('link', { name: 'Vibe Kanban', exact: true })).toHaveAttribute('href', '/docs/setup/vibe-kanban');
  await expect(sidebar.getByRole('link', { name: 'MCP client', exact: true })).toHaveAttribute('href', '/docs/setup/mcp-client');
});

test('lists the inbox and notice pages after Local sessions inside How it works in every locale', async ({ page }) => {
  const slugs = ['local-sessions', 'inbox-and-wakes', 'notices-and-recovery'];
  for (const locale of locales) {
    const names = slugs.map((slug) => readFileSync(join(process.cwd(), '..', 'docs', locale, `${slug}.mdx`), 'utf8').match(/^title: (.+)$/m)![1]);
    await page.goto(localize(locale, '/docs/memory'));
    const sidebar = await openSidebar(page);
    const texts = await visibleItems(sidebar).allTextContents();
    expect(texts.slice(texts.indexOf(names[0]), texts.indexOf(names[0]) + 3), locale).toEqual(names);
    for (const [index, slug] of slugs.entries()) {
      await expect(sidebar.getByRole('link', { name: names[index], exact: true }), locale).toHaveAttribute('href', localize(locale, `/docs/${slug}`));
    }
  }
});

test('collapses every folder except the active branch', async ({ page }) => {
  const probes = { 'Get started': 'First run', Apps: 'Muse', 'How it works': 'Companion', Deploy: 'Updating', Reference: 'Tools' };
  for (const [path, active] of [
    ['/docs', 'Get started'], ['/docs/get-started', 'Get started'], ['/docs/install', 'Get started'], ['/docs/setup/slack', 'Apps'],
    ['/docs/memory', 'How it works'], ['/docs/cloudflare', 'Deploy'], ['/docs/config', 'Reference'],
  ] as const) {
    await page.goto(path);
    const sidebar = await openSidebar(page);
    const viewport = sidebar.locator('[data-radix-scroll-area-viewport]');
    for (const [folder, child] of Object.entries(probes)) {
      const link = viewport.getByRole('link', { name: child, exact: true });
      if (folder === active && folder !== 'Apps') await expect(link, `${path} opens ${folder}`).toBeVisible();
      else if (folder !== active) await expect(link, `${path} collapses ${folder}`).toBeHidden();
    }
  }
});

test('opens the docs at the top of the sidebar with Get started active', async ({ page }) => {
  for (const path of ['/docs', '/de/docs']) {
    await page.goto(path);
    const sidebar = await openSidebar(page);
    const viewport = sidebar.locator('[data-radix-scroll-area-viewport]');
    await expect(viewport).toHaveJSProperty('scrollTop', 0);
    await expect(sidebar.locator('a[aria-current="page"]')).toHaveText(path === '/docs' ? 'Get started' : 'Erste Schritte');
    await expect(page.locator('#nd-page h1')).toHaveText(path === '/docs' ? 'Get started' : 'Erste Schritte');
  }
});

test('hides the whole sidebar when it is collapsed', async ({ page }) => {
  test.skip(page.viewportSize()!.width < 768, 'the collapse toggle belongs to the desktop sidebar');
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme });
    await page.goto('/docs/install');
    const sidebar = page.locator('#nd-sidebar');
    const content = page.locator('#nd-page');
    const before = (await content.boundingBox())!;
    await expect(sidebar).toBeVisible();
    await page.getByRole('button', { name: 'Collapse Sidebar' }).click();
    await expect(sidebar).toHaveAttribute('data-collapsed', 'true');
    await expect(sidebar).toBeHidden();
    await expect(sidebar).toHaveCSS('visibility', 'hidden');
    const painted = await page.evaluate(() => {
      const hits: string[] = [];
      for (let x = 0; x < 140; x += 4) for (let y = 70; y < innerHeight; y += 40) {
        const hit = document.elementsFromPoint(x, y).find((node) => node.closest('#nd-sidebar'));
        if (hit) hits.push(`${x},${y}`);
      }
      return hits;
    });
    expect(painted).toEqual([]);
    await expect.poll(async () => (await content.boundingBox())!.width).toBeGreaterThan(before.width);
    await expect(page.getByRole('button', { name: /Sidebar/ }).filter({ visible: true })).toHaveCount(1);
    await page.getByRole('button', { name: /Sidebar/ }).filter({ visible: true }).click();
    await expect(sidebar).toBeVisible();
  }
});

test('the 1.1 snapshot still localizes the Blocks overview label only in its sidebar', async ({ page }) => {
  const labels = [
    ['en', 'Overview'], ['zh-Hans', '概览'], ['zh-Hant', '總覽'], ['es', 'Vista general'],
    ['fr', 'Vue d’ensemble'], ['de', 'Übersicht'], ['ko', '개요'], ['ja', '概要'],
  ] as const satisfies ReadonlyArray<readonly [Locale, string]>;
  for (const [lang, label] of labels) {
    const path = localize(lang, '/docs/v1.1/blocks');
    await page.goto(path);
    const heading = page.locator('#nd-page h1');
    const sidebar = await openSidebar(page);
    const overview = sidebar.getByRole('link', { name: label, exact: true });
    await expect(overview).toHaveAttribute('href', path);
    await expect(overview).toHaveAttribute('aria-current', 'page');
    await expect(heading).not.toHaveText(label);
    if (lang === 'en') await expect(heading).toHaveText('Blocks');
  }
});

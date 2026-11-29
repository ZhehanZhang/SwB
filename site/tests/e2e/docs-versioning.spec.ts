import { expect, test, type Page } from '@playwright/test';
import { latestDocsVersion } from '../../lib/docs-version';

const fixture = '0.9.0';
const archive = `/docs/v${fixture}`;
const fixtureEnabled = process.env.SWB_TEST_DOCS_VERSION === '1';
const trigger = (page: Page) => page.locator('[data-header-item="version"]');
const versions = (page: Page) => page.getByRole('dialog', { name: 'Docs version' });

test('latest docs show a compact version control with a working current entry', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.addInitScript(() => localStorage.setItem('swb-address', 'https://swb.example.net'));
  await page.goto('/docs/install?source=versions');
  const button = trigger(page);
  const header = page.locator('#nd-nav');
  await expect(button).toHaveAccessibleName(`Docs version ${latestDocsVersion}`);
  await expect(header.locator('[data-header-item="address"]')).toBeVisible();
  const before = await header.boundingBox();
  const dimension = await button.evaluate((node) => {
    const { left, right, height } = node.getBoundingClientRect();
    const address = document.querySelector('[data-header-item="address"]')!.getBoundingClientRect();
    const search = [...document.querySelectorAll('[data-header-item="search"], [data-header-item="search-icon"]')]
      .find((control) => control.getClientRects().length)!.getBoundingClientRect();
    const text = node.querySelector('span > span')!.getBoundingClientRect();
    const icon = node.querySelector('svg')!.getBoundingClientRect();
    const glyphOffset = Math.abs(text.top + text.height / 2 - icon.top - icon.height / 2);
    return {
      left, right, height, addressHeight: address.height,
      searchGap: left - search.right, addressGap: address.left - right,
      glyphOffset, viewport: window.innerWidth,
    };
  });
  expect(dimension.left).toBeGreaterThanOrEqual(20);
  expect(dimension.right).toBeLessThanOrEqual(dimension.viewport - 20);
  expect(dimension.height).toBe(dimension.addressHeight);
  expect(dimension.searchGap).toBe(dimension.viewport < 640 ? 0 : 8);
  expect(dimension.addressGap).toBe(dimension.searchGap);
  expect(dimension.glyphOffset).toBeLessThanOrEqual(1);
  await button.click();
  const panel = versions(page);
  await expect(panel).toBeVisible();
  expect((await panel.boundingBox())!.width).toBeLessThanOrEqual(160);
  const current = panel.getByRole('button', { name: `${latestDocsVersion} latest` });
  await expect(current).toHaveAttribute('aria-current', 'true');
  if (!fixtureEnabled) await expect(panel.getByRole('link', { name: fixture, exact: true })).toHaveCount(0);
  await current.click();
  await expect(panel).toBeHidden();
  await expect(page).toHaveURL('/docs/install?source=versions');
  expect(await header.boundingBox()).toEqual(before);
  await button.focus();
  await page.keyboard.press('Enter');
  await expect(panel).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(button).toBeFocused();
});

test('latest build excludes the fixture and keeps its Markdown and LLM routes', async ({ request }) => {
  test.skip(fixtureEnabled, 'Run against a normal build');
  expect((await request.get(archive)).status()).toBe(404);
  expect((await request.get('/api/search', { params: { query: 'SwB', version: fixture } })).status()).toBe(404);
  expect(await (await request.get('/sitemap.xml')).text()).not.toContain(archive);
  expect(await (await request.get('/llms.txt')).text()).toContain('https://swb.one/docs/install');
  const response = await request.get('/docs/install.mdx');
  expect(response.ok()).toBe(true);
  expect(response.headers()['content-type']).toContain('text/markdown');
});

test.describe('archived docs fixture', () => {
  test.skip(!fixtureEnabled, 'Set SWB_TEST_DOCS_VERSION=1');

  test('prerenders localized routes with self canonicals and a latest hreflang default', async ({ page, request }) => {
    const languages = { en: '', 'zh-Hans': '/zh-Hans', 'zh-Hant': '/zh-Hant' };
    for (const [lang, prefix] of Object.entries(languages)) {
      expect((await page.goto(`${prefix}${archive}/install`))?.status()).toBe(200);
      await expect(page.locator('html')).toHaveAttribute('lang', lang);
      await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `https://swb.one${prefix}${archive}/install`);
      await expect(page.locator('link[rel="alternate"][hreflang]')).toHaveCount(4);
      for (const [translation, path] of Object.entries({ ...languages, 'x-default': '' })) {
        await expect(page.locator(`link[rel="alternate"][hreflang="${translation}"]`))
          .toHaveAttribute('href', `https://swb.one${path}${translation === 'x-default' ? '/docs' : archive}/install`);
      }
      await expect(page.locator('link[type="text/markdown"]')).toHaveCount(0);
    }
    const negotiated = await request.get(archive, { maxRedirects: 0, headers: { 'Accept-Language': 'zh-TW', 'User-Agent': 'Mozilla/5.0' } });
    expect(negotiated.status()).toBe(307);
    expect(new URL(negotiated.headers().location, negotiated.url()).pathname).toBe(`/zh-Hant${archive}`);
    for (const path of [`${archive}/missing`, `${archive}/install.mdx`, '/docs/v8.6.4',
      `${archive}/self-hosting`, `${archive}/setup/cloudflare`]) {
      expect((await request.get(path, { maxRedirects: 0 })).status(), path).toBe(404);
    }
    expect(await (await request.get('/llms.txt')).text()).not.toContain(archive);
  });

  test('switches to the same page or the target index and keeps snapshot links scoped', async ({ page }) => {
    await page.goto('/docs/install');
    await trigger(page).click();
    await versions(page).getByRole('link', { name: fixture, exact: true }).click();
    await expect(page).toHaveURL(`${archive}/install`);
    await expect(page.getByRole('heading', { name: 'Archived install' })).toBeVisible();
    await expect(trigger(page)).toHaveText(fixture);
    await trigger(page).click();
    await versions(page).getByRole('link', { name: `${latestDocsVersion} latest` }).click();
    await expect(page).toHaveURL('/docs/install');

    await page.goto('/docs/setup/claude');
    await trigger(page).click();
    await versions(page).getByRole('link', { name: fixture, exact: true }).click();
    await expect(page).toHaveURL(archive);
    const article = page.locator('.swb-mdx');
    await expect(article.getByRole('link', { name: 'install page' })).toHaveAttribute('href', `${archive}/install#start-swb`);
    await article.getByRole('link', { name: 'Archive records' }).click();
    await expect(page).toHaveURL(`${archive}/archived-only`);
    await trigger(page).click();
    await versions(page).getByRole('link', { name: `${latestDocsVersion} latest` }).click();
    await expect(page).toHaveURL('/docs');

    await page.goto('/zh-Hant/docs/install');
    await trigger(page).click();
    await page.getByRole('dialog', { name: '文件版本' }).getByRole('link', { name: fixture, exact: true }).click();
    await expect(page).toHaveURL(`/zh-Hant${archive}/install`);
  });

  test('search uses the viewed version and defaults to latest', async ({ page, request }) => {
    const query = 'amber rhomboid';
    const latest = await request.get('/api/search', { params: { query } });
    const snapshot = await request.get('/api/search', { params: { query, version: fixture } });
    expect(latest.ok()).toBe(true);
    expect(snapshot.ok()).toBe(true);
    expect(await latest.json()).toEqual([]);
    expect(await snapshot.json()).toContainEqual(expect.objectContaining({ type: 'page', url: `${archive}/install` }));

    await page.goto(`${archive}/install`);
    const searchDialog = page.getByRole('dialog', { name: 'Search' });
    await page.locator('[data-search-full]:visible, [data-search]:visible').click();
    await searchDialog.getByRole('combobox').fill(query);
    await expect(page.getByRole('option', { name: /Archived install/ })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(searchDialog).toBeHidden();
    for (const shortcut of ['Control+k', 'Meta+k']) {
      await page.keyboard.press(shortcut);
      await expect(searchDialog.getByRole('combobox')).toBeFocused();
      await page.keyboard.press('Escape');
      await expect(searchDialog).toBeHidden();
    }
  });
});

test('pinned latest paths serve the latest docs in every locale', async ({ page, request }) => {
  for (const lang of ['', '/zh-Hans', '/zh-Hant', '/es', '/fr', '/de', '/ko', '/ja']) {
    for (const slug of ['', '/install', '/deploy', '/setup/muse']) {
      const pinned = `${lang}/docs/v${latestDocsVersion}${slug}`;
      const response = await request.get(pinned, { maxRedirects: 0, headers: { 'User-Agent': 'Python-urllib/3.12' } });
      expect(response.status(), pinned).toBe(200);
    }
    await page.goto(`${lang}/docs/v${latestDocsVersion}/install`);
    await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `https://swb.one${lang}/docs/install`);
    await expect(trigger(page)).toHaveText(latestDocsVersion);
  }
});

test('SwB 1.1 release notes are latest in all eight languages', async ({ request }) => {
  expect(latestDocsVersion).toBe('1.1');
  for (const lang of ['', '/zh-Hans', '/zh-Hant', '/es', '/fr', '/de', '/ko', '/ja']) {
    const path = `${lang}/docs/release-notes`;
    const options = { maxRedirects: 0, headers: { 'Accept-Language': 'en' } };
    const latest = await request.get(path, options);
    const pinned = await request.get(`${lang}/docs/v1.1/release-notes`, options);
    const frozen = await request.get(`${lang}/docs/v1.0/release-notes`, options);
    expect(latest.status(), path).toBe(200);
    expect(pinned.status(), path).toBe(200);
    expect(await pinned.text(), path).toBe(await latest.text());
    expect(frozen.status(), path).toBe(404);
  }
});

test('SwB 1.0 keeps its install content and links scoped to the archive', async ({ page }) => {
  const frozen = '/docs/v1.0/install';
  expect((await page.goto('/docs/v1.1/install'))?.status()).toBe(200);
  await expect(page.locator('.swb-mdx')).toContainText('1.1.0');
  await trigger(page).click();
  await expect(versions(page).getByRole('button', { name: '1.1 latest' })).toHaveAttribute('aria-current', 'true');
  const archived = versions(page).getByRole('link', { name: '1.0', exact: true });
  await expect(archived).toHaveAttribute('href', frozen);
  await archived.click();
  await expect(page).toHaveURL(frozen);
  await expect(page.locator('link[rel="canonical"]')).toHaveAttribute('href', `https://swb.one${frozen}`);
  const content = page.locator('.swb-mdx');
  await expect(content).toContainText('1.0.0');
  await expect(content).not.toContainText('1.1.0');
  await expect(content.getByRole('link', { name: 'Updating' })).toHaveAttribute('href', '/docs/v1.0/updating');
  await trigger(page).click();
  await expect(versions(page).getByRole('button', { name: '1.0', exact: true })).toHaveAttribute('aria-current', 'true');
  const current = versions(page).getByRole('link', { name: '1.1 latest' });
  await expect(current).toHaveAttribute('href', '/docs/install');
  await current.click();
  await expect(page).toHaveURL('/docs/install');
  await expect(page.locator('.swb-mdx')).toContainText('1.1.0');
});

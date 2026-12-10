import { expect, test } from '@playwright/test';
import { locales, localize } from '../../lib/i18n';

const site = 'https://swb.one';
const bookmarks = {
  '/docs/deploy': ['run-on-your-computer', 'docker-compose', 'cloudflare-tunnel', 'one-click-deploy', 'fly', 'render', 'railway'],
  '/docs/cloudflare': ['quick-tunnel', 'named-tunnel', 'trusted-proxies', 'cloudflare-access'],
  '/docs/operate': ['backups-and-upgrades', 'export-memory'],
};
const movedPaths = [...Object.keys(bookmarks), '/docs/connect', '/docs/local-sessions', '/docs/inbox-and-wakes', '/docs/notices-and-recovery', '/docs/setup/claude-code', '/docs/setup/codex', '/docs/setup/antigravity-cli', '/docs/setup/webhooks', '/docs/setup/herdr', '/docs/setup/connect-another-app', '/docs/setup/pi', '/docs/setup/fx', '/docs/setup/omp', '/docs/setup/kiro', '/docs/setup/cline'];
const retiredPath = /\/docs\/(?:self-hosting|setup\/cloudflare|setup\/connect-another-agent-app)(?=[#?)\s<]|\.mdx?\b|$)/;

test('the sitemap and llms index advertise the new routes in every locale', async ({ request }) => {
  const [sitemap, index] = await Promise.all(['/sitemap.xml', '/llms.txt'].map((path) => request.get(path)));
  expect(sitemap.ok()).toBe(true);
  expect(index.ok()).toBe(true);
  const [xml, text] = await Promise.all([sitemap.text(), index.text()]);
  for (const locale of locales) {
    for (const path of movedPaths) {
      const url = `${site}${localize(locale, path)}`;
      expect(xml).toContain(`<loc>${url}</loc>`);
      expect(text).toContain(`](${url})`);
    }
  }
  expect(xml).not.toMatch(retiredPath);
  expect(xml).not.toMatch(/<loc>https:\/\/swb\.one(?:\/[^/<]+)?\/docs\/blocks(?:\/|<)/);
  expect(text).not.toMatch(retiredPath);
  expect(text).not.toMatch(/\]\(https:\/\/swb\.one(?:\/[^/]+)?\/docs\/blocks(?:\/|\))/);
});

for (const locale of locales) {
  test(`docs headings expose stable bookmarks in ${locale}`, async ({ page }) => {
    for (const [path, ids] of Object.entries(bookmarks)) {
      const url = localize(locale, path);
      await page.goto(url);
      for (const id of ids) {
        await expect(page.locator(`[id="${id}"]`), `${url}#${id}`).toHaveRole('heading');
      }
    }
  });

  test(`Markdown and llms-full serve the new routes in ${locale}`, async ({ request }) => {
    const response = await request.get(localize(locale, '/llms-full.txt'));
    expect(response.ok()).toBe(true);
    const full = await response.text();
    expect(full).not.toMatch(retiredPath);
    for (const path of movedPaths) {
      const url = localize(locale, path);
      const markdown = await request.get(`${url}.mdx`, { maxRedirects: 0 });
      expect(markdown.status(), url).toBe(200);
      expect(markdown.headers()['content-type'], url).toContain('text/markdown');
      const text = await markdown.text();
      expect(text).toContain(`\nURL: ${site}${url}\n`);
      expect(full).toContain(text);
    }
  });
}

test('the previous Cloudflare console bookmarks still resolve', async ({ page }) => {
  for (const [path, id] of [['/docs/cloudflare', 'protect-the-console'], ['/es/docs/cloudflare', 'proteger-la-consola']]) {
    await page.goto(`${path}#${id}`);
    await expect(page.locator(`span[id="${id}"]`)).toHaveCount(1);
    await expect(page.locator('#cloudflare-access')).toBeInViewport({ ratio: 1 });
  }
});

test('long docs headings and their copy links fit at 320px', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 844 });

  for (const [path, id] of [
    ['/ja/docs/install', 'インストールして起動する'],
    ['/ja/docs/setup/github', 'セットアップ用プロンプトをコピーする'],
    ['/zh-Hans/docs/overview', '每个智能体都在自己的应用里工作'],
    ['/zh-Hant/docs/faq', '其他人可以使用我的代理嗎'],
    ['/de/docs/memory', 'gedächtnissynchronisierung'],
  ]) {
    expect((await page.goto(path))?.ok(), path).toBe(true);
    await page.evaluate(() => document.fonts.ready);
    const heading = page.locator(`[id="${id}"]`);
    await expect(heading).toHaveRole('heading');
    await expect(heading).toHaveCSS('hyphens', 'manual');
    await expect(heading.getByRole('button')).toHaveCount(1);
    const layout = await heading.evaluate((node) => {
      const { right } = node.getBoundingClientRect();
      return {
        headingFits: [...node.children].every((child) => child.getBoundingClientRect().right <= right),
        documentWidth: document.documentElement.scrollWidth,
      };
    });
    expect(layout, path).toEqual({ headingFits: true, documentWidth: 320 });
  }
});

import assert from 'node:assert/strict';
import { test } from 'node:test';
import { sitemapPaths, summarizeRows } from '../../scripts/live-route-gate.mjs';

const expected = [
  '/', '/about', '/docs', '/docs/get-started',
  ...['zh-Hans', 'zh-Hant', 'es', 'fr', 'de', 'ko', 'ja'].flatMap((locale) => [
    `/${locale}`, `/${locale}/about`, `/${locale}/docs/get-started`, `/${locale}/docs/v1.1/setup/slack`,
  ]),
  '/docs/v1.0/setup/slack',
];
const sitemap = `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">
  ${[...expected, '/docs', '/docsite', '/about/team', '/it/docs', '/pricing'].map((path) =>
    `<url><loc> https://swb.one${path} </loc></url>`).join('\n  ')}
  <url><loc>https://swb.one/docs</loc><xhtml:link rel="alternate" href="https://swb.one/ja/docs/alternate" /></url>
</urlset>`;

test('takes unique public route paths from sitemap loc entries', () => {
  assert.deepEqual(sitemapPaths(sitemap), expected);
});

test('summarizes every result other than HTTP 200 as a failure', () => {
  const ok = { path: '/', status: 200, ms: 1 };
  const failures = [
    { path: '/about', status: 308, ms: 2 },
    { path: '/docs', status: 204, ms: 3 },
    { path: '/ko/docs/v1.1/setup/slack', status: 404, ms: 4 },
    { path: '/ja/docs/get-started', status: null, ms: 40_000 },
  ];
  assert.deepEqual(summarizeRows([ok, ...failures]), { summary: 'routes 5, non-200 4', failures });
  assert.deepEqual(summarizeRows([ok]), { summary: 'routes 1, non-200 0', failures: [] });
});

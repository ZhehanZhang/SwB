#!/usr/bin/env node
import { writeFileSync } from 'node:fs';

const route = /^\/(?:(?:zh-Hans|zh-Hant|es|fr|de|ko|ja)(?:\/|$))?(?:docs(?:\/.*)?|about\/?)?$/;

export function sitemapPaths(xml) {
  const paths = new Set();
  for (const [, loc] of xml.matchAll(/<loc>\s*([^<]+?)\s*<\/loc>/g)) {
    const path = new URL(loc).pathname;
    if (route.test(path)) paths.add(path);
  }
  return [...paths];
}

export function summarizeRows(rows) {
  const failures = rows.filter(({ status }) => status !== 200);
  return { summary: `routes ${rows.length}, non-200 ${failures.length}`, failures };
}

async function request(url, readXml = false) {
  for (let attempt = 0; ; attempt += 1) {
    try {
      const response = await fetch(url, {
        redirect: 'manual',
        headers: { 'accept-language': 'en' },
        signal: AbortSignal.timeout(20_000),
      });
      const { status } = response;
      if (readXml && status === 200) return { status, xml: await response.text() };
      await response.body?.cancel().catch(() => {});
      if (attempt || status < 500 || status >= 600) return { status };
    } catch (error) {
      if (attempt) throw error;
    }
  }
}

async function main([base, out, ...extra]) {
  const url = URL.parse(base ?? '');
  if (!url || !['http:', 'https:'].includes(url.protocol) || url.username || url.password || extra.length) {
    throw new Error('Usage: node site/scripts/live-route-gate.mjs <base-url> [out.json]');
  }
  const { status, xml } = await request(`${url.origin}/sitemap.xml`, true);
  if (status !== 200) throw new Error(`/sitemap.xml: HTTP ${status}`);
  const paths = sitemapPaths(xml);
  if (!paths.length) throw new Error('/sitemap.xml: no matching routes');

  const rows = new Array(paths.length);
  let next = 0;
  await Promise.all(Array.from({ length: 8 }, async () => {
    while (next < paths.length) {
      const index = next++;
      const path = paths[index];
      const start = performance.now();
      const { status } = await request(url.origin + path).catch(() => ({ status: null }));
      rows[index] = { path, status, ms: Math.round(performance.now() - start) };
    }
  }));

  if (out) writeFileSync(out, `${JSON.stringify(rows, null, 2)}\n`);
  const { summary, failures } = summarizeRows(rows);
  console.log(summary);
  for (const { path, status, ms } of failures) {
    console.error(`${path}: ${status === null ? 'network error' : `HTTP ${status}`} (${ms} ms)`);
  }
  if (failures.length) process.exitCode = 1;
}

if (import.meta.main) {
  await main(process.argv.slice(2)).catch((error) => {
    console.error(error.message);
    process.exitCode = 1;
  });
}

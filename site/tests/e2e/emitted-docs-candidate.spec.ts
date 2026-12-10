import { execFile } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { promisify } from 'node:util';
import { expect, test } from '@playwright/test';
import { defaultTreeAdapter, parse, type DefaultTreeAdapterTypes } from 'parse5';
import { i18n, isLocale } from '../../lib/i18n';

function* elements(node: DefaultTreeAdapterTypes.Node): Generator<DefaultTreeAdapterTypes.Element> {
  if (defaultTreeAdapter.isElementNode(node)) yield node;
  if ('childNodes' in node) for (const child of node.childNodes) yield* elements(child);
}

test('SwB 1.1 source emits direct docs URLs with existing anchors', async ({ request }) => {
  test.setTimeout(60_000);
  const root = resolve('..');
  const environment = await mkdtemp(join(tmpdir(), 'swb-docs-1.1-'));
  const env = { ...process.env, UV_PROJECT_ENVIRONMENT: environment, PYTHONPATH: join(root, 'src') };
  let emitted: string[];
  try {
    const run = promisify(execFile);
    await run('uv', ['sync', '--project', root, '--python', '3.13', '--locked', '--no-dev', '--no-install-project'],
      { env, timeout: 45_000 });
    const { stdout } = await run('uv', [
      'run', '--project', root, '--no-sync', 'python', resolve('tests/fixtures/emitted-docs-candidate.py'),
    ], { env, timeout: 45_000 });
    emitted = JSON.parse(stdout);
  } finally {
    await rm(environment, { recursive: true, force: true });
  }
  expect(emitted).toContain('https://swb.one/docs/v1.1/updating');
  expect(emitted).toContain('https://swb.one/docs/v1.1/blocks/coding-agents#claude-code-channel');
  expect(emitted.some((link) => link.startsWith('https://swb.one/prompts/'))).toBe(true);
  const currentAppGuides = new Set(['maestro', 'muse-code', 'orca', 'vibe-kanban']);
  for (const app of currentAppGuides) expect(emitted).toContain(`https://swb.one/docs/setup/${app}`);

  const pages = new Map<string, Set<string>>();
  for (const link of emitted) {
    const { origin, pathname, search, hash } = new URL(link);
    expect(origin, link).toBe('https://swb.one');
    const versioned = pathname.match(/^\/(?:([^/]+)\/)?docs\/v1\.1(?:\/|$)/);
    const current = pathname.match(/^\/(?:([^/]+)\/)?docs\/setup\/([^/]+)$/);
    const route = versioned ?? (current && currentAppGuides.has(current[2]) ? current : null);
    const prompt = pathname.startsWith('/prompts/');
    expect(Boolean(route || prompt), link).toBe(true);
    const lang = route?.[1] ?? i18n.defaultLanguage;
    expect(isLocale(lang), link).toBe(true);
    const path = pathname + search;
    if (!pages.has(path)) {
      const headers = { 'Accept-Language': 'en' };
      let response = await request.get(path, { maxRedirects: 0, headers });
      let served = pathname;
      if (response.status() === 308) {
        served = new URL(response.headers().location, 'https://swb.one').pathname;
        expect(served, link).toBe(pathname.replace('/docs/v1.1/', '/docs/'));
        expect(served, link).toMatch(/\/docs\/setup\/[^/]+$/);
        response = await request.get(served, { maxRedirects: 0, headers });
      }
      expect(response.status(), link).toBe(200);
      expect(new URL(response.url()).pathname, link).toBe(served);
      expect(response.headers()['content-type'], link).toContain(prompt ? 'text/markdown' : 'text/html');
      const tags = prompt ? [] : [...elements(parse(await response.text()))];
      if (!prompt) {
        expect(tags.find(({ tagName }) => tagName === 'html')?.attrs.find(({ name }) => name === 'lang')?.value, link)
          .toBe(lang);
      }
      pages.set(path, new Set(tags.flatMap(({ attrs }) => attrs.filter(({ name }) => name === 'id').map(({ value }) => value))));
    }
    if (hash) expect.soft(pages.get(path)?.has(decodeURIComponent(hash.slice(1))), link).toBe(true);
  }
});

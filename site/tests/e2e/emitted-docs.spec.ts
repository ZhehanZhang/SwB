import { execFile } from 'node:child_process';
import { resolve } from 'node:path';
import { promisify } from 'node:util';
import { expect, test } from '@playwright/test';
import { defaultTreeAdapter, parse, type DefaultTreeAdapterTypes } from 'parse5';
import { i18n, isLocale } from '../../lib/i18n';

const release = '1.0.0';
const version = `v${release.split('.').slice(0, 2).join('.')}`;

function* elements(node: DefaultTreeAdapterTypes.Node): Generator<DefaultTreeAdapterTypes.Element> {
  if (defaultTreeAdapter.isElementNode(node)) yield node;
  if ('childNodes' in node) {
    for (const child of node.childNodes) yield* elements(child);
  }
}

test('released server docs links resolve with their emitted anchors', async ({ baseURL, request }) => {
  test.setTimeout(60_000);
  const { stdout } = await promisify(execFile)('uv', [
    'run', '--no-project', '--python', '3.13', '--with', `swb-one==${release}`,
    'python', resolve('../scripts/upgrade/emitted_docs.py'),
  ], { timeout: 45_000 });
  const emitted: string[] = JSON.parse(stdout);
  expect(emitted.length).toBeGreaterThan(0);
  const origin = new URL(baseURL!).origin;
  const pages = new Map<string, Set<string>>();

  for (const link of emitted) {
    const { pathname, hash } = new URL(link);
    if (pathname.startsWith('/prompts/')) {
      const response = await request.get(pathname);
      expect.soft(response.status(), link).toBe(200);
      expect.soft(new URL(response.url()).origin, link).toBe(origin);
      expect.soft(response.headers()['content-type'], link).toContain('text/markdown');
      expect.soft(hash, link).toBe('');
      continue;
    }

    const route = pathname.match(/^\/(?:([^/]+)\/)?docs(\/.*)?$/);
    if (!route) throw new Error(`Unexpected emitted docs path: ${pathname}`);
    const [, lang, tail = ''] = route;
    if (lang && !isLocale(lang)) throw new Error(`Unexpected emitted docs locale: ${lang}`);
    const prefix = lang ? `/${lang}` : '';
    const pinned = `/${version}`;
    const slug = tail === pinned || tail.startsWith(`${pinned}/`) ? tail.slice(pinned.length) : tail;
    for (const path of [`${prefix}/docs${slug}`, `${prefix}/docs${pinned}${slug}`]) {
      let ids = pages.get(path);
      if (!ids) {
        const response = await request.get(path);
        expect.soft(response.status(), path).toBe(200);
        expect.soft(new URL(response.url()).origin, path).toBe(origin);
        expect.soft(response.headers()['content-type'], path).toContain('text/html');
        ids = new Set();
        const tags = [...elements(parse(await response.text()))];
        expect.soft(tags.find((tag) => tag.tagName === 'html')?.attrs.find(({ name }) => name === 'lang')?.value, path)
          .toBe(lang ?? i18n.defaultLanguage);
        for (const tag of tags) {
          for (const { name, value } of tag.attrs) {
            if (name === 'id') ids.add(value);
          }
        }
        pages.set(path, ids);
      }
      if (hash) {
        expect.soft(ids.has(decodeURIComponent(hash.slice(1))), `Missing anchor at ${path}${hash}`).toBe(true);
      }
    }
  }
});

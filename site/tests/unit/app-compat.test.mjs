import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import { appFacts, factLabels } from '../../lib/app-facts.ts';
import { locales } from '../../lib/i18n.ts';

const groups = readFileSync(new URL('../../lib/app-groups.ts', import.meta.url), 'utf8');
const slugs = [...groups.matchAll(/^\s+\['[^']+', '([a-z0-9-]+)', '[a-z0-9-]+', '[a-z0-9-]+'\],$/gm)].map(([, slug]) => slug);

test('lists all 51 apps once', () => {
  assert.equal(slugs.length, 51);
  assert.equal(new Set(slugs).size, 51);
});

test('gives every app a full row of facts', () => {
  assert.deepEqual(Object.keys(appFacts).sort(), [...slugs].sort());
  for (const [slug, facts] of Object.entries(appFacts)) {
    assert.equal(facts.length, 3, slug);
    facts.forEach((fact, column) => {
      const key = ['connection', 'delivery', 'runs'][column];
      for (const locale of locales) assert.ok(factLabels[locale][key][fact], `${slug} ${key} ${locale}`);
    });
  }
});

test('links every app to its setup guide in every language', () => {
  for (const slug of slugs) for (const locale of locales) {
    assert.ok(existsSync(new URL(`../../../docs/${locale}/setup/${slug}.mdx`, import.meta.url)), `${locale} ${slug}`);
  }
});

test('places the table on every Connect page', () => {
  for (const locale of locales) {
    const page = readFileSync(new URL(`../../../docs/${locale}/connect.mdx`, import.meta.url), 'utf8');
    assert.equal(page.split(`<AppCompat lang="${locale}" />`).length - 1, 1, locale);
  }
});

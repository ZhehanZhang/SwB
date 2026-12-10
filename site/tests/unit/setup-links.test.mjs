import assert from 'node:assert/strict';
import { existsSync } from 'node:fs';
import { registerHooks } from 'node:module';
import { test } from 'node:test';
import { fileURLToPath } from 'node:url';

const site = new URL('../../', import.meta.url);
registerHooks({
  resolve(specifier, context, next) {
    const base = specifier.startsWith('@/') ? new URL(specifier.slice(2), site).href
      : specifier.startsWith('.') && context.parentURL ? new URL(specifier, context.parentURL).href : undefined;
    if (base && !/\.[cm]?[jt]sx?$/.test(base) && existsSync(fileURLToPath(base + '.ts'))) return next(base + '.ts', context);
    return next(specifier, context);
  },
});

const { appChoices } = await import('../../lib/app-groups.ts');
const { getStartedHref, setupHref, setupId, setupIdsFrom } = await import('../../lib/setup-links.ts');
const { heroApps, heroHref } = await import('../../lib/live.ts');

test('every app id is canonical and every alias lands on a known app', () => {
  for (const { id } of appChoices) assert.equal(setupId(id), id);
  for (const [alias, id] of [['chatgpt-dots', 'dots'], ['capy', 'capy-captain'], ['gemini-cli', 'antigravity-cli'], ['antigravity', 'antigravity-cli'], ['mcp', 'mcp-client'], ['webhook', 'webhooks']]) {
    assert.equal(setupId(alias), id);
  }
  assert.equal(setupId('nope'), undefined);
});

test('Get started links keep known ids in order, drop unknown ids and repeats', () => {
  assert.equal(getStartedHref('en'), '/docs/get-started');
  assert.equal(getStartedHref('en', ['slack']), '/docs/get-started?agents=slack');
  assert.equal(getStartedHref('en', ['claude', 'nope', 'slack', 'capy', 'capy-captain']), '/docs/get-started?agents=claude,slack,capy-captain');
  assert.equal(getStartedHref('en', ['nope']), '/docs/get-started');
  assert.equal(getStartedHref('zh-Hant', ['webhook', 'dots']), '/zh-Hant/docs/get-started?agents=webhooks,dots');
  assert.deepEqual(setupIdsFrom(['gemini', 'antigravity-cli']), ['antigravity-cli']);
});

test('per-app links use the docs setup page in every locale', () => {
  assert.equal(setupHref('en', 'capy'), '/docs/setup/capy-captain');
  assert.equal(setupHref('en', 'amp-cloud'), '/docs/setup/amp');
  assert.equal(setupHref('de', 'slack'), '/de/docs/setup/slack');
});

test('every landing hero app links to Get started with exactly that app selected', () => {
  for (const { kind } of heroApps) {
    const href = heroHref('/ja', kind);
    const id = setupId(kind);
    assert.ok(id, kind);
    assert.equal(href, `/ja/docs/get-started?agents=${id}`);
  }
});

test('the agents query reads known ids and the deploy prompt names those apps', async () => {
  const { agentsQuery, deployPromptFor } = await import('../../lib/setup-links.ts');
  assert.deepEqual(agentsQuery('?agents=claude-project,nope,capy,,claude-project'), ['claude-project', 'capy-captain']);
  assert.deepEqual(agentsQuery(''), []);
  assert.equal(deployPromptFor('Deploy.', []), 'Deploy.');
  assert.equal(deployPromptFor('Deploy.', ['grok-bot']), 'Deploy.\n\n## My apps\n\nI use Grok Bot. Offer these apps first when you find which app connects first. After the first app connects, give me https://swb.one/docs?agents=grok-bot to connect each app.');
  assert.match(deployPromptFor('Deploy.', ['muse', 'factory', 'orca']), /I use Muse, Factory and Orca\. .* https:\/\/swb\.one\/docs\?agents=muse,factory,orca to connect each app\.$/);
});

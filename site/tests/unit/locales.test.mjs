import { test } from 'node:test';
import assert from 'node:assert/strict';
import { existsSync, readFileSync, readdirSync, statSync } from 'node:fs';
import { join, relative } from 'node:path';
import GithubSlugger from 'github-slugger';

const site = new URL('../../', import.meta.url).pathname;
const docs = join(site, '..', 'docs');
const locales = [...readFileSync(join(site, 'lib/i18n.ts'), 'utf8').match(/locales = \[([^\]]*)\]/)[1].matchAll(/'([^']+)'/g)].map((match) => match[1]);

function files(dir) {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [relative(docs, path).split('/').slice(1).join('/')];
  });
}

const english = files(join(docs, 'en')).sort();
const read = (lang, file) => readFileSync(join(docs, lang, file), 'utf8');
const prose = (text) => text.replace(/^(```|~~~)[\s\S]*?^\1/gm, '');
const prompts = (text) => [...text.matchAll(/<SetupPrompt name="([^"]+)"/g)].map((match) => match[1]);
const images = (text) => [...text.matchAll(/!\[[^\]]*\]\(([^)\s]+)/g)].map((match) => match[1]);

function anchors(text) {
  const slugger = new GithubSlugger();
  return new Set([...prose(text).matchAll(/^#{1,6}\s+(.+?)\s*$/gm)].map(([, heading]) => {
    const custom = heading.match(/\[#([^\]]+)\]$/);
    return custom ? custom[1] : slugger.slug(heading.replace(/`/g, '').replace(/\[([^\]]*)\]\([^)]*\)/g, '$1'));
  }));
}

function target(lang, path) {
  const prefix = lang === 'en' ? '' : `/${lang}`;
  const page = path === `${prefix}/about` ? 'about' : path === `${prefix}/docs` || path.startsWith(`${prefix}/docs/`) ? path.slice(`${prefix}/docs`.length).replace(/^\//, '') : undefined;
  if (page === undefined) return undefined;
  return [`${page || 'get-started'}.mdx`, `${page}/index.mdx`].find((file) => existsSync(join(docs, lang, file))) ?? null;
}

test('every locale has every English docs file', () => {
  for (const lang of locales) {
    assert.ok(existsSync(join(docs, lang)), `docs/${lang} exists`);
    assert.deepEqual(files(join(docs, lang)).sort(), english, `${lang} has the English file set`);
  }
});

test('locale sidebars keep the English pages and section breaks in order', () => {
  const structure = (pages) => pages.map((entry) => {
    const label = /^---(.*)---$/.exec(entry)?.[1];
    if (label === undefined) {
      const link = /^\[([^\]]+)\]\((.*)\)$/.exec(entry);
      if (!link) return entry;
      assert.ok(link[1].trim(), 'inline sidebar links have a label');
      return link[2].replace(/^\/[^/]+(?=\/docs\/)/, '');
    }
    assert.ok(label.trim(), 'named sidebar separators have a label');
    return '------';
  });
  for (const lang of locales) {
    for (const file of english.filter((name) => name.endsWith('meta.json'))) {
      assert.deepEqual(structure(JSON.parse(read(lang, file)).pages), structure(JSON.parse(read('en', file)).pages), `${lang}/${file}`);
    }
  }
});

test('Deploy, Operate, and Cloudflare pages pin their bookmark anchors', () => {
  const bookmarks = {
    deploy: ['run-on-your-computer', 'docker-compose', 'cloudflare-tunnel', 'one-click-deploy', 'fly', 'render', 'railway'],
    operate: ['backups-and-upgrades', 'export-memory'],
    cloudflare: ['quick-tunnel', 'named-tunnel', 'trusted-proxies', 'cloudflare-access'],
  };
  for (const lang of locales) {
    for (const [name, ids] of Object.entries(bookmarks)) {
      const file = `${name}.mdx`;
      const pinned = [...prose(read(lang, file)).matchAll(/^#{1,6}\s+.+ \[#([^\]]+)\]$/gm)].map(([, id]) => id);
      for (const id of ids) {
        assert.equal(pinned.filter((anchor) => anchor === id).length, 1, `${lang}/${file} must pin #${id} once`);
      }
    }
  }
});

test('locale pages keep the English prompts and images', () => {
  for (const lang of locales) {
    for (const file of english.filter((name) => name.endsWith('.mdx'))) {
      assert.deepEqual(prompts(read(lang, file)), prompts(read('en', file)), `${lang}/${file} setup prompts`);
      assert.deepEqual(images(read(lang, file)), images(read('en', file)), `${lang}/${file} images`);
    }
  }
});

test('CJK Conductor setup keeps the English connection paths and calls', () => {
  const setup = 'setup/conductor.mdx';
  const flow = (text) => [...text.matchAll(
    /`(connect\(what="conductor"\)|targets\(block="conductor"\)|result)`|\]\((?:\/[^/]+)?\/docs\/(setup\/coding-agent|local-sessions|config#conductor)(?:#[^)]+)?\)/g,
  )].map(([, command, path]) => command ?? path);
  const expected = flow(read('en', setup));
  assert.deepEqual(expected, [
    'connect(what="conductor")', 'setup/coding-agent', 'local-sessions',
    'config#conductor', 'connect(what="conductor")', 'targets(block="conductor")', 'result',
  ]);
  for (const lang of ['zh-Hans', 'zh-Hant', 'ja', 'ko']) {
    const page = read(lang, setup);
    assert.deepEqual(flow(page), expected, lang);
    assert.doesNotMatch(page, /Conductor Pro/, lang);
  }
});

test('English Agent Tool setup separates paired operations into sentences', () => {
  const page = read('en', 'setup/agent-tool.mdx');
  assert.ok(page.includes('Ask the agent to read it with `inbox`. Ask the agent to answer with `reply`.'));
  assert.ok(page.includes('To pass the text as an argument, put `{text}` immediately after the literal `--` argument.'));
  assert.ok(page.includes('To pass the text on standard input, set `"stdin": "text"`.'));
  assert.ok(page.includes('For a separate command, set `read` to that command. Set `read.reply` to the answer field.'));
});

test('agent tool setup documents private driver permissions in every locale and the prompt', () => {
  for (const [source, name] of [
    ...locales.map((lang) => [read(lang, 'setup/agent-tool.mdx'), 'example-agent']),
    [read('prompts', 'agent-tool.md'), 'my-tool'],
  ]) {
    assert.ok(source.includes('chmod 00700 "${XDG_CONFIG_HOME:-$HOME/.config}/swb/ade"'));
    assert.ok(source.includes('chmod 0600 "${XDG_CONFIG_HOME:-$HOME/.config}/swb/ade/' + name + '.json"'));
  }
});

test('personal agent setup keeps the same delivery settings in every locale', () => {
  const openclaw = 'setup/openclaw.mdx';
  const expected = [...anchors(read('en', openclaw))];
  const settings = [
    [openclaw, 'existing-channels', ['openclaw channels status', 'Telegram', 'ClawBot', '/docs/setup/telegram']],
    [openclaw, 'setup-prompt', ['connect(what="openclaw")']],
    [openclaw, 'channel-plugin', ['dmPolicy', 'allowFrom', 'https://swb.example.com', 'http://127.0.0.1:8870']],
    [openclaw, 'mcp-events', ['callbackOrigin', '/plugins/mcp-events/callback/', 'channels.swb.enabled', 'false', 'webhook-id', 'event_get']],
    ['setup/agent-tool.mdx', 'existing-channels', ['Telegram', 'ClawBot', 'MCP Events', '/docs/setup/telegram']],
    ['setup/agent-tool.mdx', 'personal-agents', ['HTTPS', 'webhook-id', 'event_get', 'event_verify', 'v1a', '/.well-known/swb-webhook-keys', '#local-webhook']],
    ['companion.mdx', 'local-webhook', ['--cap webhook', '100.64.0.0/10', 'secret_env', 'whsec_', 'bearer', 'inbox']],
  ];
  for (const lang of locales) {
    assert.deepEqual([...anchors(read(lang, openclaw))], expected, `${lang}/${openclaw} section anchors`);
    for (const [file, heading, terms] of settings) {
      const section = read(lang, file).split(`[#${heading}]\n`)[1]?.split('\n## ')[0] ?? '';
      const location = `${lang}/${file}#${heading}`;
      for (const term of terms) assert.ok(section.includes(term), `${location} documents ${term}`);
      if (terms.includes('whsec_')) assert.match(section, /24[^.\n]{0,8}64/, `${location} documents the decoded length`);
      if (heading === 'personal-agents') {
        assert.doesNotMatch(section, /whsec_/, location);
        assert.doesNotMatch(section, /\bdelivery\.(mode|url|secret)\b/, location);
        assert.match(section, /#local-webhook\)[^\n]*\n\n```sh\nswb companion connect https:\/\/swb\.example\.com --cap webhook\n```/, location);
        assert.match(section, /^### .+ \[#existing-channels\]$/m, location);
      }
    }
  }
  assert.doesNotMatch(read('prompts', 'agent-tool.md'), /\bdelivery\.(mode|url|secret)\b/);
  const openclawPrompt = read('prompts', 'openclaw.md').split('## Channel plugin')[0];
  const agentPrompt = read('prompts', 'agent-tool.md').split('## Messages')[0];
  assert.match(openclawPrompt, /`openclaw channels status`[\s\S]*?`connect\(what="openclaw"\)`/);
  assert.match(agentPrompt, /Ask me which chat apps already reach my agent\.[\s\S]*?`connect\(what="agent-tool",/);
  for (const prompt of [openclawPrompt, agentPrompt]) {
    assert.match(prompt, /Tell me that my existing chat connections stay the same\./);
    assert.match(prompt, /Keep the existing WeChat ClawBot settings and binding\./);
    assert.match(prompt, /Use one active receiver per Telegram bot token\.\nRun one WeChat ClawBot instance per binding\./);
    assert.match(prompt, /use a separate bot with a new token\.[\s\S]*?https:\/\/swb\.one\/docs\/setup\/telegram/);
  }
});

test('Amp local setup and its prompt use the packaged plugin installer', () => {
  for (const lang of locales) {
    const page = read(lang, 'setup/amp.mdx');
    const local = page.split('[#local-threads]')[1] ?? '';
    assert.match(local, /^swb hook amp --install-plugin$/m, lang);
    assert.match(read(lang, 'local-sessions.mdx'), /^swb hook amp --install-plugin$/m, lang);
  }
  assert.match(read('prompts', 'amp.md'), /^swb hook amp --install-plugin$/m);
});

test('locale docs links stay in their locale and resolve', () => {
  const localized = new RegExp(`^/(${locales.filter((lang) => lang !== 'en').join('|')})(/|$)`);
  for (const lang of locales) {
    for (const file of english.filter((name) => name.endsWith('.mdx'))) {
      for (const [, path, hash] of prose(read(lang, file)).matchAll(/\]\((\/[^)#\s]*)(?:#([^)\s]+))?\)/g)) {
        if (path === `/${lang}`) continue;
        const page = target(lang, path);
        if (page === undefined) {
          assert.ok(!/^\/(docs|about)(\/|$)/.test(path) && !localized.test(path), `${lang}/${file} links to ${path} outside its locale`);
          continue;
        }
        assert.ok(page, `${lang}/${file} links to missing page ${path}`);
        if (hash) assert.ok(anchors(read(lang, page)).has(decodeURIComponent(hash)), `${lang}/${file} links to missing anchor ${path}#${hash}`);
      }
    }
  }
});

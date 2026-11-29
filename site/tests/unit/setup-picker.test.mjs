import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { combineSetupPrompts, setupChoices, setupSourceIds } from '../../lib/setup-picker.ts';

const sources = Object.fromEntries(setupSourceIds.map((id) =>
  [id, readFileSync(new URL(`../../../docs/prompts/${id}.md`, import.meta.url), 'utf8')],
));

function count(text, phrase) {
  return text.split(phrase).length - 1;
}

test('puts deploy first and orders choices independently of selection order', () => {
  const prompt = combineSetupPrompts(sources, ['telegram', 'claude-project', 'slack', 'telegram']);
  assert.equal(prompt, combineSetupPrompts(sources, ['claude-project', 'slack', 'telegram']));
  const sections = [...prompt.matchAll(/^### (.+)$/gm)].map(([, name]) => name);
  assert.deepEqual(sections, ['Claude Project', 'Slack', 'Telegram']);
  assert.ok(prompt.indexOf('Help me run SwB.') < prompt.indexOf('### Claude Project'));
  assert.equal(count(prompt, 'https://swb.one/prompts/coordinator.md'), 1);
  assert.equal(combineSetupPrompts(sources, []), '');
});

test('deduplicates shared steps while keeping each platform’s instructions', () => {
  const prompt = combineSetupPrompts(sources, ['chatgpt', 'dots', 'grok', 'codex', 'slack', 'discord', 'telegram', 'github']);
  for (const shared of [
    'Read the setup guide',
    'If the SwB tools are missing, ask me to add SwB as a custom MCP server.',
    'ask me to open https://chatgpt.com/plugins in a browser',
    'Keep tokens out of this chat',
    'Do each step marked "you" yourself.',
    'Give me each step marked "person" one at a time.',
    'Otherwise, call wait or inbox to collect new messages.',
  ]) assert.equal(count(prompt, shared), 1, shared);
  for (const specific of [
    'https://swb.one/docs/setup/chatgpt',
    'https://swb.one/docs/setup/dots',
    'Subscribe to switchboard.message.created for the chatgpt mailbox',
    'Subscribe to switchboard.message.created for the grok mailbox',
    'Call `swb_guide(trigger="setup")` in the dot.',
    'Call `swb_guide(trigger="setup")` in the new client.',
    'SwB checks your callback address before it sends events.',
    'Create New App > From a manifest',
    'Message Content Intent',
    'https://t.me/BotFather',
    'Developer settings > GitHub Apps > New GitHub App',
  ]) assert.ok(prompt.includes(specific), specific);
});

test('shows one coding-agent section with commands for each selected app', () => {
  const prompt = combineSetupPrompts(sources, ['codex', 'claude-code']);
  assert.equal(count(prompt, '### Claude Code, Codex'), 1);
  assert.equal(count(prompt, 'Call connect(what="coding-agent").'), 1);
  assert.equal(count(prompt, 'claude mcp add --transport http --scope user swb'), 1);
  assert.equal(count(prompt, 'codex mcp add swb'), 1);
  assert.equal(count(prompt, 'gemini mcp add --scope user'), 0);

  const gemini = combineSetupPrompts(sources, ['gemini-cli']);
  assert.equal(count(gemini, 'gemini mcp add --scope user --transport http swb'), 1);
  assert.equal(count(gemini, '/mcp auth swb'), 1);
});

test('uses the Muse OAuth connector, sets up the Muse hook and checks its guide access', () => {
  const prompt = combineSetupPrompts(sources, ['muse']);
  assert.match(prompt, /^### Muse$/m);
  assert.ok(prompt.includes('https://agent.meta.ai/api/hatch/oauth/callback'));
  assert.ok(prompt.includes('send(to="agent:muse"'));
  assert.ok(prompt.includes('Call `swb_guide(trigger="setup")` to check access to SwB guidance.'));
  assert.ok(prompt.includes('connect(what="muse"'));
  assert.ok(prompt.includes('Call `muse_hook_setup`'));
  assert.ok(prompt.includes('Call `muse_hook_test`'));
  assert.ok(!prompt.includes('switchboard.message.created'));
});

test('adds one WeChat ClawBot section with the owner setup and reply check', () => {
  const prompt = combineSetupPrompts(sources, ['wechat', 'telegram', 'wechat']);
  assert.equal(count(prompt, '### WeChat ClawBot'), 1);
  assert.equal(count(prompt, 'https://swb.one/docs/setup/wechat'), 1);
  const wechat = prompt.split('### WeChat ClawBot')[1].split('## Events')[0];
  for (const text of ['connect(what="wechat")', '/connections/wechat', 'enter the code in the SwB console', 'one-to-one chat', '**Reconnect**']) {
    assert.ok(wechat.includes(text), text);
  }
});

test('omits Companion from the choices and preserves its standalone prompt', () => {
  assert.ok(setupChoices.every(({ id }) => id !== 'companion'));
  assert.ok(!setupSourceIds.includes('companion'));
  const prompt = combineSetupPrompts(sources, ['muse', 'companion']);
  assert.ok(!prompt.includes('### Companion'));
  const standalone = readFileSync(new URL('../../../docs/prompts/companion.md', import.meta.url), 'utf8');
  assert.ok(standalone.includes('https://swb.one/docs/companion'));
  assert.ok(standalone.includes('uvx swb.one companion connect https://swb.example.com'));
  assert.ok(standalone.includes('swb companion service install'));
  assert.ok(standalone.includes('Call `companion_list`'));
});

test('adds the OpenClaw channel and tool settings to the setup prompt', () => {
  const prompt = combineSetupPrompts(sources, ['openclaw']);
  assert.match(prompt, /^### OpenClaw$/m);
  assert.ok(prompt.includes('https://swb.one/docs/setup/openclaw'));
  assert.ok(prompt.includes('connect(what="openclaw")'));
  assert.ok(prompt.includes('openclaw plugins install --link --force --accept-capabilities'));
  assert.ok(prompt.includes('openclaw mcp set swb'));
  assert.equal(count(prompt, 'switchboard.message.created'), 1);
});

export const setupChoices = [
  { id: 'claude-project', prompt: 'claude-project', name: 'Claude Projects', mark: 'claude' },
  { id: 'claude', prompt: 'claude', name: 'Claude', mark: 'claude' },
  { id: 'chatgpt', prompt: 'chatgpt', name: 'ChatGPT', mark: 'chatgpt' },
  { id: 'dots', prompt: 'dots', name: 'ChatGPT dots', mark: 'dots' },
  { id: 'muse', prompt: 'muse', name: 'Muse', mark: 'muse' },
  { id: 'grok', prompt: 'grok', name: 'Grok', mark: 'grok' },
  { id: 'grok-bot', prompt: 'grok-bot', name: 'Grok Bot', mark: 'grok-bot' },
  { id: 'openclaw', prompt: 'openclaw', name: 'OpenClaw', mark: 'openclaw' },
  { id: 'claude-code', prompt: 'coding-agent', name: 'Claude Code', mark: 'claude-code' },
  { id: 'codex', prompt: 'coding-agent', name: 'Codex', mark: 'codex' },
  { id: 'antigravity-cli', prompt: 'coding-agent', name: 'Antigravity CLI', mark: 'antigravity' },
  { id: 'capy-captain', prompt: 'capy-captain', name: 'Capy Captain', mark: 'capy' },
  { id: 'slack', prompt: 'slack', name: 'Slack', mark: 'slack' },
  { id: 'discord', prompt: 'discord', name: 'Discord', mark: 'discord' },
  { id: 'telegram', prompt: 'telegram', name: 'Telegram', mark: 'telegram' },
  { id: 'lark', prompt: 'lark', name: 'Feishu / Lark', mark: 'lark' },
  { id: 'matrix', prompt: 'matrix', name: 'Matrix', mark: 'matrix' },
  { id: 'wechat', prompt: 'wechat', name: 'WeChat ClawBot', mark: 'wechat' },
  { id: 'imessage', prompt: 'imessage', name: 'iMessage', mark: 'imessage' },
  { id: 'github', prompt: 'github', name: 'GitHub', mark: 'github' },
  { id: 'webhook', prompt: 'webhook', name: 'Webhooks', mark: 'webhook' },
] as const;

type Choice = (typeof setupChoices)[number];
export type SetupChoice = Choice['id'];
export type SetupSources = Record<'deploy' | Choice['prompt'], string>;
export const setupSourceIds = [...new Set(['deploy', ...setupChoices.map(({ prompt }) => prompt)] as const)];

const guideLine = /^Read the (?:setup|deploy) guide at (https:\/\/\S+?)( for reference)?\.\n+/;
const safetyLines = [/^Connect to my SwB server first\.[^\n]*\n+/m];
const genericConnector = /^If the SwB tools are missing, ask me to add SwB as a custom MCP server\.[^\n]*(?:\n\nFor Claude,[^\n]*)?/m;
const chatgptConnector = /^Check your tools first\. If the SwB tools are missing, ask me to open https:\/\/chatgpt\.com\/plugins[^\n]*?Ask me to sign in to SwB as the owner\. ?/m;
const claimLine = /^Ask me to enter (?:a token only through the SwB claim link that connect returns|tokens only through the claim link that (?:connect|`connect`) returns|tokens through the claim links from `connect`)\. Keep tokens out of this chat(?: and tool arguments)?\. ?/m;
const agentStep = /Do each step marked "you" yourself\. ?/;
const personStep = /Give me each step marked "person" (?:one at a time with the exact click path(?: and links)?|one at a time\. Include the exact click path, config and links|separately\. Include its exact click path and links)\. Wait for me to say done after each step\. ?/;
const genericEvents = 'Subscribe to switchboard.message.created if this app supports MCP events. Otherwise, call wait or inbox to collect new messages.';
const eventWake = 'Treat the webhook as a wake signal. Call `event_get` with the `webhook-id` header from your signed-in SwB client.';

type PickerChoice = { id: string; name: string; prompt: string };

type IntroCopy = { intro: string; list: (names: string[]) => string };

const introCopy = {
  en: { intro: 'Help me connect {list} to my SwB server at https://swb.example.com/mcp.', list: (names) => joinNames(names, ', ', ' and ') },
  'zh-Hans': { intro: '请帮我把 {list} 连接到我在 https://swb.example.com/mcp 的 SwB 服务器。', list: (names) => joinNames(names, '、', ' 和 ') },
  'zh-Hant': { intro: '請幫我把 {list} 連接到我在 https://swb.example.com/mcp 的 SwB 伺服器。', list: (names) => joinNames(names, '、', ' 和 ') },
  es: { intro: 'Ayúdame a conectar {list} a mi servidor de SwB en https://swb.example.com/mcp.', list: (names) => joinNames(names, ', ', ' y ') },
  fr: { intro: 'Aidez-moi à connecter {list} à mon serveur SwB à l’adresse https://swb.example.com/mcp.', list: (names) => joinNames(names, ', ', ' et ') },
  de: { intro: 'Helfen Sie mir, {list} mit meinem SwB-Server unter https://swb.example.com/mcp zu verbinden.', list: (names) => joinNames(names, ', ', ' und ') },
  ko: { intro: '{list} 앱을 https://swb.example.com/mcp 에 있는 내 SwB 서버에 연결하도록 도와주세요.', list: (names) => joinNames(names, ', ', ' 및 ') },
  ja: { intro: '{list} を https://swb.example.com/mcp の SwB サーバーに接続するのを手伝ってください。', list: (names) => joinNames(names, '、', '、') },
} satisfies Record<string, IntroCopy>;

function joinNames(names: string[], separator: string, last: string) {
  return names.length < 2 ? names.join('') : names.slice(0, -1).join(separator) + last + names[names.length - 1];
}

export function selectCodingAgents(text: string, selection: Iterable<string>, choices: readonly PickerChoice[] = setupChoices) {
  const selected = new Set(selection);
  const names = choices.filter(({ id, prompt }) => selected.has(id) && prompt === 'coding-agent').map(({ name }) => name);
  return text.split('\n\n').filter((paragraph) => !choices.some(({ id, name, prompt }) =>
    prompt === 'coding-agent' && !selected.has(id) && paragraph.startsWith(`For ${name}, `),
  )).join('\n\n')
    .replace('my terminal agent', names.join(', '))
    .replace('Ask me to name the agent I use.', 'Use the name of each selected terminal agent in turn.');
}

export function combineSetupPrompts(
  sources: Readonly<Record<string, string>>, selection: Iterable<string>, available: readonly PickerChoice[] = setupChoices,
  lang?: keyof typeof introCopy,
) {
  const selected = new Set(selection);
  const choices = available.filter(({ id }) => selected.has(id));
  if (!choices.length) return '';

  const guides = new Set<string>();
  let reference = '';
  function read(id: string) {
    return sources[id].trim().replace(guideLine, (_, url: string, suffix?: string) => {
      guides.add(url);
      reference = suffix ?? reference;
      return '';
    });
  }

  const deploy = lang ? '' : read('deploy');
  let trust = '';
  const shared = new Map<RegExp, string>();
  let events = false;
  let wakes = false;
  const sections: string[] = [];

  for (const choice of choices) {
    const { prompt } = choice;
    const sharing = choices.filter((other) => other.prompt === prompt);
    if (choice !== sharing[0]) continue;
    let section = safetyLines.reduce((text, line) => text.replace(line, (found) => {
      trust ||= found.trim();
      return '';
    }), read(prompt));
    for (const pattern of [genericConnector, chatgptConnector, claimLine, agentStep, personStep]) {
      section = section.replace(pattern, (text) => {
        if (!shared.has(pattern)) shared.set(pattern, text.trim());
        return '';
      });
    }
    if (prompt !== 'openclaw' && section.includes(genericEvents)) {
      events = true;
      section = section.replace(genericEvents, '');
    }
    if ((events || choices.length > 1) && section.includes(eventWake)) {
      wakes = true;
      section = section.replace(eventWake, '');
    }

    const names = sharing.map(({ name }) => name).join(', ');
    if (prompt === 'coding-agent') section = selectCodingAgents(section, selected, available);
    sections.push(`### ${names}\n\n${section.replace(/\n{3,}/g, '\n\n').trim()}`);
  }

  const sharedSteps = [
    shared.get(genericConnector),
    shared.get(chatgptConnector) && `Use the following steps in ChatGPT. ${shared.get(chatgptConnector)}`,
    shared.get(claimLine) && 'Ask me to enter each token only through the claim link that connect returns. Keep tokens out of this chat and tool arguments.',
    [
      shared.get(agentStep),
      shared.get(personStep) && 'Give me each step marked "person" one at a time. Include each exact click path, link and config entry. Wait for me to say done after each step.',
    ].filter(Boolean).join(' '),
  ].filter(Boolean);
  return [
    `Read the setup guides at ${[...guides].join(', ')}${reference}.`,
    ...(lang ? [introCopy[lang].intro.replace('{list}', introCopy[lang].list(choices.map(({ name }) => name))), trust] : [deploy]),
    '## Connect my apps\n\nUse the steps for each selected app in order. Tell me which app to use when a step belongs in a different app.',
    ...sharedSteps,
    ...sections,
    ...(events || wakes ? [`## Events\n\n${[events && genericEvents, wakes && eventWake].filter(Boolean).join('\n\n')}`] : []),
  ].join('\n\n');
}

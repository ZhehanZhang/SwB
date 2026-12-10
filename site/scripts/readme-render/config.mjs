export const locales = ['en', 'de', 'es', 'fr', 'ja', 'ko', 'zh-Hans', 'zh-Hant'];
export const themes = ['light', 'dark'];

export const animation = { hold: 2500, fade: 300, steps: 3 };

export const canvas = { width: 896, scale: 2, trim: false };

export const background = { light: '#ffffff', dark: '#0d1117' };

export const type = {
  latin: 'Inter',
  cjk: { ja: 'Noto Sans JP', ko: 'Noto Sans KR', 'zh-Hans': 'Noto Sans SC', 'zh-Hant': 'Noto Sans TC' },
  mono: 'JetBrains Mono',
};

export const palette = {
  light: {
    foreground: '#18181b', muted: '#52525b', subtle: '#a1a1aa', border: '#e4e4e7', borderStrong: '#d4d4d8',
    surface: '#ffffff', sunken: '#f4f4f5', spoke: '#e4e4e7', hub: '#333338', hubText: '#ffffff',
    intake: '#2f5bd3', route: '#2e7d4f', sink: '#c8372d', slack: '#4a154b', shadow: '0 4px 16px rgb(0 0 0 / 8%)',
  },
  dark: {
    foreground: '#fafafa', muted: '#a1a1aa', subtle: '#71717a', border: '#27272a', borderStrong: '#3f3f46',
    surface: '#09090b', sunken: '#18181b', spoke: '#3f3f46', hub: '#e4e4e7', hubText: '#18181b',
    intake: '#6b8ff0', route: '#4fae78', sink: '#e5675c', slack: '#e9d8ea', shadow: 'none',
  },
};

export const hero = {
  height: 360,
  headline: { size: 66, weight: 700, tracking: -0.035, lineHeight: 74, cjkSize: 58, gap: 18, top: 106 },
  inlineMark: { tile: 58, avatar: 60, radius: 12 },
  hub: { x: 725, y: 180, size: 48 },
  cords: [
    { line: 0, color: 'intake', width: 2.25, end: -8, bend: [0.38, 0.62], beads: [0.55] },
    { line: 1, color: 'route', width: 2.25, end: 7, bend: [0.4, 0.6], beads: [] },
  ],
  jack: { radius: 4, gap: 6 },
  ring: {
    spokeWidth: 1,
    inner: { radius: 83, size: 28 },
    outer: { radius: 152, size: 30 },
    nodes: [
      { kind: 'chatgpt', ring: 'outer', angle: -94.5 },
      { kind: 'codex', ring: 'outer', angle: -63 },
      { kind: 'claude-code', ring: 'outer', angle: -126 },
      { kind: 'discord', ring: 'inner', angle: -84 },
      { kind: 'dots', ring: 'outer', angle: -32 },
      { kind: 'gemini', ring: 'outer', angle: 0 },
      { kind: 'grok', ring: 'outer', angle: 32 },
      { kind: 'telegram', ring: 'inner', angle: 84 },
      { kind: 'capy', ring: 'outer', angle: 126 },
      { kind: 'grok-bot', ring: 'outer', angle: 63 },
    ],
    decorations: [
      { type: 'bubble', angle: -63, radius: 110 },
      { type: 'bubble', angle: -30.7, radius: 112 },
      { type: 'doc', angle: 31, radius: 112 },
      { type: 'check', angle: 94.6, radius: 111 },
    ],
    active: [],
  },
};

export const ring = { light: 'rgb(0 0 0 / 0.22)', dark: 'rgb(255 255 255 / 0.28)' };

export const tiles = { zoom: { orca: 1.3 }, radius: 0.25, avatar: 0.8, glyph: 0.62, icon: 0.55 };

export const banner = {
  pair: ['claude', 'chatgpt'],
  rosette: {
    mark: 52, gap: 10,
    marks: [
      'slack', 'amp', 'codex', 'discord', 'herdr', 'antigravity-cli', 'orca', 'telegram', 'matrix', 'dots', 'github', 'rex',
      'grok', 'paseo', 'claude-code', 'wechat', 'muse', 'imessage', 'conductor', 'capy', 'webhook', 'grok-bot', 'lark', 'openclaw',
    ],
  },
  padding: 24,
  text: {
    width: 500, base: 16,
    lead: { size: 1.25, gap: 0.5 },
    headline: { size: 3.2, cjkSize: 2.9, weight: 800, leading: 1.05, tracking: -0.03, mark: 0.96, gap: 0.28 },
    sub: { size: 1.3, weight: 700, leading: 1.3, tracking: -0.015, gap: 1.25, tones: [82, 82, 70, 60, 50] },
    controls: { gap: 2, button: 2.5, buttonText: 0.875, icon: 1, command: 0.875, license: 0.75, rowGap: 0.75 },
  },
};

export const apps = {
  padding: [8, 0, 8, 0],
  mark: 40,
  columns: 8,
  columnGap: 8,
  labelSize: 13,
  labelGap: 10.5,
  nameSize: 12,
  nameGap: 9,
  rowGap: 20,
  groupGap: 20.5,
  names: { 'claude-project': 'Claude Projects', capy: 'Capy Captain', mcp: 'MCP client', pi: 'Pi', fx: 'fx', omp: 'omp', kiro: 'Kiro', cline: 'Cline' },
  groups: {
    'apps-first-party': [
      { id: 'firstPartyAgents', items: ['claude-project', 'claude', 'claude-code', 'chatgpt', 'dots', 'codex', 'grok', 'grok-bot', 'antigravity-cloud', 'antigravity-cli', 'muse', 'muse-code'] },
    ],
    'apps-third-party': [
      { id: 'thirdPartyAgents', items: ['amp', 'factory', 'github-copilot', 'devin', 'cursor', 'capy', 'openclaw', 'conductor', 'orca', 'paseo', 'herdr', 'rex', 'paradev', 'happy', 'orchestrator', 'tembo', 'hoplite', 'agent-of-empires', 'bb', 'boxes', 'claude-squad', 'cmux', 'emdash', 'maestro', 'vibe-kanban', 'monocode', 'multica', 'openchamber', 'traycer', 'pi', 'fx', 'omp', 'kiro', 'cline', 'mcp'] },
    ],
    'apps-chat': [
      { id: 'chatPlatformsEvents', items: ['slack', 'discord', 'telegram', 'lark', 'matrix', 'wechat', 'imessage', 'github', 'webhook'] },
    ],
  },
};

export const seeItWork = {
  gap: 17, radius: 8, bar: 46, barMark: 19, avatar: 29, name: 13, text: 14, lineHeight: 20,
  padding: [15, 28, 16, 17.5], messageGap: 14, badge: 13,
  cards: [
    { app: 'slack', title: '#launch', messages: [['you', 'ask'], ['dots', 'saved', 'badge']] },
    { app: 'claude', title: 'notes', messages: [['claude', 'read'], ['you', 'add'], ['claude', 'done']] },
  ],
};

export const howItWorks = {
  column: 232, header: 44.5, row: 44, mark: 22, text: 14, title: 13, group: 12, label: 11.5, radius: 8,
  agents: [
    { id: 'firstPartyAgents', items: ['claude', 'chatgpt'] },
    { id: 'thirdPartyAgents', items: ['capy', 'conductor'] },
  ],
  channels: [
    { id: 'chatPlatformsEvents', items: ['slack', 'discord', 'telegram', 'github', 'webhook'] },
  ],
};

export const exchange = { scenes: ['grok-bot', 'slack'], gap: 16, bar: 44, avatar: 32, text: 14, radius: 8 };

export const hosting = {
  radius: 12,
  tile: { gap: 17, height: 127, radius: 8, padding: 19, mark: 24, label: 16, plan: 15, detail: 13, details: true },
  local: { command: 'uvx swb.one up --tunnel cloudflare', mark: 'cloudflare' },
  compose: { command: 'docker compose up -d --build --wait', mark: 'docker' },
  hosts: [
    { id: 'fly', label: 'Fly.io', mark: 'fly', href: '/docs/deploy#fly' },
    { id: 'render', label: 'Render', mark: 'render', href: '/docs/deploy#render' },
    { id: 'railway', label: 'Railway', mark: 'railway', href: '/docs/deploy#railway' },
  ],
};

export const lanes = {
  height: 300,
  laneGap: 52,
  mark: 32,
  shape: 'circle',
  hub: 64,
  in: ['slack', 'github', 'telegram', 'webhook'],
  out: ['claude', 'chatgpt', 'capy', 'claude-code'],
  routes: [
    { from: 'slack', to: 'chatgpt', color: 'route' },
    { from: 'github', to: 'capy', color: 'route' },
  ],
  reply: { from: 'claude', to: 'slack' },
};

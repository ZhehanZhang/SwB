export const locales = ['en', 'de', 'es', 'fr', 'ja', 'ko', 'zh-Hans', 'zh-Hant'];
export const themes = ['light', 'dark'];

export const canvas = { width: 896, scale: 2 };

export const background = { light: '#ffffff', dark: '#09090b' };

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
      { kind: 'github', ring: 'inner', angle: 0 },
      { kind: 'gemini', ring: 'outer', angle: 0 },
      { kind: 'grok', ring: 'outer', angle: 32 },
      { kind: 'telegram', ring: 'inner', angle: 84 },
      { kind: 'capy', ring: 'outer', angle: 126 },
      { kind: 'grok-bot', ring: 'outer', angle: 63 },
      { kind: 'muse', ring: 'outer', angle: 94.5 },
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

export const apps = {
  mark: 40,
  shape: 'circle',
  columns: 8,
  rowGap: 20,
  groupGap: 28,
  labelGap: 12,
  nameGap: 8,
  nameSize: 12,
  labelSize: 13,
  groups: [
    { id: 'agents', items: ['claude-project', 'claude', 'chatgpt', 'dots', 'muse', 'grok', 'grok-bot', 'capy'] },
    { id: 'coding', items: ['claude-code', 'codex', 'gemini-cli'] },
    { id: 'channels', items: ['slack', 'discord', 'telegram', 'github', 'webhook'] },
  ],
};

export const exchange = { scenes: ['grok-bot', 'slack'], gap: 16, bar: 44, avatar: 32, text: 14, radius: 8 };

export const hosting = {
  radius: 12,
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

export const locales = ['en', 'de', 'es', 'fr', 'ja', 'ko', 'zh-Hans', 'zh-Hant'];
export const themes = ['light', 'dark'];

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

export const darkRing = { kinds: ['chatgpt', 'grok', 'grok-bot'], color: 'borderStrong' };

export const tiles = { radius: 0.25, avatar: 0.8, glyph: 0.62, icon: 0.55 };

export const banner = {
  height: 360,
  text: {
    width: 420,
    eyebrow: { size: 16.3, lineHeight: 22 },
    title: { size: 42.6, cjkSize: 38, weight: 700, tracking: -0.045, lineHeight: 44.5, gap: 7.5 },
    between: { size: 12.8, lineHeight: 20, gap: 13.5 },
    chips: { height: 23, size: 11.5, mark: 13, gap: 4.5, kinds: ['github', 'muse'] },
    cta: { height: 34, size: 11.75, gap: 14.5, radius: 6 },
    command: { text: 'uvx swb.one up', size: 10.5 },
    footnote: { size: 10.5, lineHeight: 16, gap: 13 },
  },
  plugs: {
    right: 544, height: 31, size: 16, mark: 14,
    items: [
      { kind: 'github', y: 143.5, color: 'intake', end: -8, beads: [0.5] },
      { kind: 'muse', y: 217.5, color: 'route', end: 7, beads: [] },
    ],
  },
};

export const apps = {
  padding: [8, 0, 0, 0],
  mark: 40,
  columns: 8,
  columnGap: 8,
  labelSize: 13,
  labelGap: 10.5,
  nameSize: 12,
  nameGap: 9,
  rowGap: 20,
  groupGap: 20.5,
  groups: [
    { id: 'agents', items: ['claude-project', 'claude', 'chatgpt', 'dots', 'muse', 'grok', 'grok-bot', 'capy'] },
    { id: 'coding', items: ['claude-code', 'codex', 'gemini-cli', 'amp', 'orca', 'paseo', 'conductor', 'openclaw'] },
    { id: 'channels', items: ['slack', 'discord', 'telegram', 'wechat', 'github', 'webhook'] },
  ],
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
  column: 255.5, header: 44.5, row: 41, featureRow: 39, mark: 22, text: 14, title: 13, label: 11.5, radius: 8, height: 291,
  agents: ['claude-project', 'chatgpt', 'grok', 'muse', 'capy', 'claude-code'],
  channels: ['slack', 'discord', 'telegram', 'wechat', 'github', 'webhook'],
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

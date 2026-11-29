import { existsSync, readFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { fileURLToPath } from 'node:url';
import * as config from './config.mjs';
import * as copy from './copy.mjs';
import { agentNames, exchangeCopy, exchangeScenes } from '../../lib/exchange-copy.ts';

const repo = fileURLToPath(new URL('../../../', import.meta.url));
const ringed = (kind, theme) => theme === 'dark' && config.darkRing.kinds.includes(kind);
const swbFace = (theme) => theme === 'dark' ? 'site/public/brand/swb-reversed.svg' : 'site/public/avatars/swb.png';
const file = (path) => {
  if (!existsSync(repo + path)) throw new Error('Missing canonical mark ' + path);
  return pathToFileURL(repo + path).href;
};
const inline = (path) => file(path) && 'data:image/svg+xml;base64,' + readFileSync(repo + path).toString('base64');

const avatars = {
  claude: 'site/public/avatars/claude.png', 'claude-code': 'site/public/avatars/claude-code.png',
  chatgpt: 'site/public/avatars/chatgpt.png', dots: 'site/public/avatars/dots.png', codex: 'site/public/avatars/codex.png',
  gemini: 'site/public/avatars/gemini.png', grok: 'site/public/avatars/grok.png', 'grok-bot': 'site/public/avatars/grok-bot.png',
  muse: 'site/public/avatars/muse.png', capy: 'site/public/marks/captain.webp', 'claude-routine': 'site/public/avatars/claude.png',
  dsh: 'src/switchboard/slack/avatars/dsh.png', conductor: 'src/switchboard/slack/avatars/default.png',
  'claude-project': 'site/public/avatars/claude.png', 'gemini-cli': 'site/public/avatars/gemini.png',
  openclaw: 'site/public/avatars/openclaw.png', amp: 'site/public/avatars/amp.png', orca: 'site/public/avatars/orca.png', paseo: 'site/public/avatars/paseo.png',
};
const masked = { slack: ['site/public/marks/slack.svg', 'slack'], github: ['site/public/marks/github.svg', 'foreground'] };
const glyphs = {
  discord: () => 'site/public/marks/discord.svg', telegram: () => 'site/public/marks/telegram.svg',
  wechat: () => 'web/src/assets/wechat.svg', goose: () => 'web/src/assets/goose.svg',
  opencode: (theme) => theme === 'dark' ? 'web/src/assets/opencode-dark.svg' : 'web/src/assets/opencode.svg',
  cloudflare: (theme) => 'site/public/marks/cloudflare-on-' + theme + '.svg',
  fly: (theme) => 'site/public/marks/fly-on-' + theme + '.svg',
  render: (theme) => 'site/public/marks/render-on-' + theme + '.svg',
  railway: (theme) => 'site/public/marks/railway-on-' + theme + '.svg',
};
const lucide = {
  webhook: '<path d="M18 16.98h-5.99c-1.1 0-1.95.94-2.48 1.9A4 4 0 0 1 2 17c.01-.7.2-1.4.57-2"/><path d="m6 17 3.13-5.78c.53-.97.1-2.18-.5-3.1a4 4 0 1 1 6.89-4.06"/><path d="m12 6 3.13 5.73C15.66 12.7 16.9 13 18 13a4 4 0 0 1 0 8"/>',
  local: '<path d="M18 5a2 2 0 0 1 2 2v8.526a2 2 0 0 0 .212.897l1.068 2.127a1 1 0 0 1-.9 1.45H3.62a1 1 0 0 1-.9-1.45l1.068-2.127A2 2 0 0 0 4 15.526V7a2 2 0 0 1 2-2z"/><path d="M20.054 15.987H3.946"/>',
  docker: '<path d="M22 7.7c0-.6-.4-1.2-.8-1.5l-6.3-3.9a1.72 1.72 0 0 0-1.7 0l-10.3 6c-.5.2-.9.8-.9 1.4v6.6c0 .5.4 1.2.8 1.5l6.3 3.9a1.72 1.72 0 0 0 1.7 0l10.3-6c.5-.3.9-1 .9-1.5Z"/><path d="M10 21.9V14L2.1 9.1"/><path d="m10 14 11.9-6.9"/><path d="M14 19.8v-8.1"/><path d="M18 17.5V9.4"/>',
  user: '<circle cx="12" cy="8" r="5"/><path d="M20 21a8 8 0 0 0-16 0"/>',
  settings: '<path d="M14 17H5"/><path d="M19 7h-9"/><circle cx="17" cy="17" r="3"/><circle cx="7" cy="7" r="3"/>',
  arrow: '<path d="M7 7h10v10"/><path d="M7 17 17 7"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
};
const icon = (name, size, color, stroke = 2) =>
  '<svg width="' + size + '" height="' + size + '" viewBox="0 0 24 24" fill="none" stroke="' + color + '" stroke-width="' + stroke + '" stroke-linecap="round" stroke-linejoin="round">' + lucide[name] + '</svg>';

export function mark(kind, size, theme, { radius = Math.round(size * 0.22), bare = false, shape } = {}) {
  const p = config.palette[theme];
  if (shape === 'circle') radius = size / 2;
  const box = 'width:' + size + 'px;height:' + size + 'px;';
  if (kind === 'swb') {
    return '<span class="hub" style="' + box + 'font-size:' + Math.round(size * 0.34) + 'px">SwB</span>';
  }
  if (avatars[kind]) {
    return '<span class="tile round" style="' + box + (ringed(kind, theme) ? 'border-color:' + p[config.darkRing.color] + ';' : '') + '"><img src="' + file(avatars[kind]) + '" alt=""></span>';
  }
  const shell = bare ? 'tile bare' : 'tile';
  const style = box + 'border-radius:' + radius + 'px';
  if (masked[kind]) {
    const [src, color] = masked[kind];
    return '<span class="' + shell + '" style="' + style + '"><span class="glyph" style="background:' + p[color] + ';mask-image:url(' + inline(src) + ')"></span></span>';
  }
  if (glyphs[kind]) {
    return '<span class="' + shell + '" style="' + style + '"><img class="glyph" src="' + file(glyphs[kind](theme)) + '" alt=""></span>';
  }
  if (!['webhook', 'local', 'docker'].includes(kind)) throw new Error('No canonical mark for ' + kind);
  return '<span class="' + shell + '" style="' + style + '">' + icon(kind, Math.round(size * 0.5), p.foreground) + '</span>';
}

export function shell(locale, theme) {
  const p = config.palette[theme];
  const cjk = config.type.cjk[locale];
  const fonts = process.env.SWB_README_FONTS;
  const face = (family, path, weight) => '@font-face{font-family:"' + family + '";src:url("' + pathToFileURL(path).href + '");font-weight:' + weight + ';}';
  return '<!doctype html><html lang="' + locale + '"><head><meta charset="utf-8"><style>' +
    face(config.type.latin, repo + 'site/node_modules/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2', '100 900') +
    face(config.type.latin, repo + 'site/node_modules/@fontsource-variable/inter/files/inter-latin-ext-wght-normal.woff2', '100 900') +
    face(config.type.mono, repo + 'site/node_modules/@fontsource-variable/jetbrains-mono/files/jetbrains-mono-latin-wght-normal.woff2', '100 800') +
    (cjk ? face(cjk, fonts + '/' + cjk.replaceAll(' ', '') + '-VF.otf', '100 900') : '') +
    ':root{--fg:' + p.foreground + ';--muted:' + p.muted + ';--subtle:' + p.subtle + ';--border:' + p.border + ';--border-strong:' + p.borderStrong +
    ';--surface:' + p.surface + ';--sunken:' + p.sunken + ';--spoke:' + p.spoke + ';--hub:' + p.hub + ';--hub-text:' + p.hubText + ';}' +
    'html,body{margin:0;background:transparent;color:var(--fg);-webkit-font-smoothing:antialiased;}' +
    'body{font-family:"' + config.type.latin + '"' + (cjk ? ',"' + cjk + '"' : '') + ',sans-serif;font-feature-settings:"cv11","ss01";}' +
    '#c{position:relative;width:' + config.canvas.width + 'px;}' +
    '.tile{display:inline-grid;place-items:center;flex:none;box-sizing:border-box;overflow:hidden;border:1px solid var(--border);background:var(--surface);}' +
    '.tile.round{border-radius:9999px;}.tile.round img{width:100%;height:100%;object-fit:cover;}' +
    '.tile.bare{border-color:transparent;background:transparent;}.tile.bare .glyph{width:100%;height:100%;}' +
    '.glyph{width:62%;height:62%;object-fit:contain;mask-size:contain;mask-repeat:no-repeat;mask-position:center;}' +
    '.hub{display:inline-grid;place-items:center;flex:none;border-radius:9999px;background:var(--hub);color:var(--hub-text);font-weight:800;letter-spacing:-.02em;}' +
    '.mono{font-family:"' + config.type.mono + '",monospace;}' +
    '</style></head><body><div id="c"></div></body></html>';
}


const place = (x, y, w, hh, inner) => '<div style="position:absolute;left:' + (x - w / 2) + 'px;top:' + (y - hh / 2) + 'px;width:' + w + 'px;height:' + hh + 'px;display:grid;place-items:center">' + inner + '</div>';

export function tile(kind, size, theme) {
  const p = config.palette[theme];
  const k = config.tiles;
  const inner = (fraction) => Math.round(size * fraction);
  let face;
  if (kind === 'swb') face = '<img src="' + file(swbFace(theme)) + '" alt="" style="width:' + inner(k.avatar) + 'px;height:' + inner(k.avatar) + 'px;border-radius:50%">';
  else if (avatars[kind]) face = '<img src="' + file(avatars[kind]) + '" alt="" style="width:' + inner(k.avatar) + 'px;height:' + inner(k.avatar) + 'px;border-radius:50%;object-fit:cover' + (ringed(kind, theme) ? ';box-shadow:0 0 0 1px ' + p[config.darkRing.color] : '') + '">';
  else if (masked[kind]) face = '<span style="width:' + inner(k.glyph) + 'px;height:' + inner(k.glyph) + 'px;background:' + p[masked[kind][1]] + ';mask:url(' + inline(masked[kind][0]) + ') center/contain no-repeat"></span>';
  else if (glyphs[kind]) face = '<img src="' + file(glyphs[kind](theme)) + '" alt="" style="width:' + inner(k.glyph) + 'px;height:' + inner(k.glyph) + 'px;object-fit:contain">';
  else if (['webhook', 'local'].includes(kind)) face = icon(kind, inner(k.icon), p.foreground);
  else throw new Error('No canonical mark for ' + kind);
  return '<span style="display:inline-grid;place-items:center;flex:none;box-sizing:border-box;width:' + size + 'px;height:' + size + 'px;border:1px solid var(--border);border-radius:' + Math.round(size * k.radius) + 'px;background:var(--surface)">' + face + '</span>';
}

function ring(theme, h) {
  const p = config.palette[theme];
  const nodes = h.ring.nodes.map(({ kind, ring: which, angle }) => {
    const r = h.ring[which];
    const rad = angle * Math.PI / 180;
    return { kind, size: r.size, x: h.hub.x + r.radius * Math.cos(rad), y: h.hub.y + r.radius * Math.sin(rad) };
  });
  const spokes = nodes.map(({ kind, x, y }) => {
    const active = h.ring.active.includes(kind);
    return '<line x1="' + h.hub.x + '" y1="' + h.hub.y + '" x2="' + x + '" y2="' + y + '" stroke="' + (active ? p.foreground : p.spoke) + '" stroke-width="' + (active ? 1.5 : h.ring.spokeWidth) + '"/>';
  }).join('');
  const decorations = h.ring.decorations.map(({ type, angle, radius }) => {
    const rad = angle * Math.PI / 180;
    const x = h.hub.x + radius * Math.cos(rad);
    const y = h.hub.y + radius * Math.sin(rad);
    if (type === 'check') return place(x, y, 18, 18, '<span style="display:grid;place-items:center;width:18px;height:18px;border-radius:50%;background:' + p.route + '">' + icon('check', 11, '#fff', 3) + '</span>');
    if (type === 'doc') return place(x, y, 22, 28, '<span class="tile" style="width:22px;height:28px;border-radius:4px;display:flex;flex-direction:column;gap:3px;align-items:flex-start;justify-content:center;padding:0 5px"><i style="width:11px;height:2px;background:' + p.intake + '"></i><i style="width:9px;height:2px;background:' + p.subtle + '"></i><i style="width:11px;height:2px;background:' + p.subtle + '"></i><i style="width:7px;height:2px;background:' + p.subtle + '"></i></span>');
    return place(x, y, 36, 20, '<span class="tile" style="width:36px;height:20px;border-radius:4px;display:flex;flex-direction:column;gap:3px;align-items:flex-start;justify-content:center;padding:0 7px"><i style="width:20px;height:2px;background:' + p.subtle + '"></i><i style="width:13px;height:2px;background:' + p.subtle + '"></i></span>');
  }).join('');
  const marks = nodes.map(({ kind, size: s, x, y }) => place(x, y, s, s, mark(kind, s, theme))).join('');
  return '<svg width="' + config.canvas.width + '" height="' + h.height + '" style="position:absolute;inset:0">' + spokes + '</svg>' +
    decorations + marks + place(h.hub.x, h.hub.y, h.hub.size, h.hub.size, mark('swb', h.hub.size, theme));
}

function cordSvg(p, x0, y0, x3, y3, { color, width = 2.25, beads = [], jack = 0, bend = [0.38, 0.62] }) {
  const { d, at } = cordPath(x0, y0, x3, y3, bend);
  let out = '<path d="' + d + '" fill="none" stroke="' + p[color] + '" stroke-width="' + width + '" stroke-linecap="round"/>';
  if (jack) out += '<circle cx="' + x0 + '" cy="' + y0 + '" r="' + jack + '" fill="' + p[color] + '"/>';
  for (const t of beads) {
    const [x, y] = at(t);
    out += '<circle cx="' + x + '" cy="' + y + '" r="6.5" fill="' + p.surfaceBg + '"/><circle cx="' + x + '" cy="' + y + '" r="5" fill="' + p[color] + '"/>';
  }
  return out;
}

export function banner(locale, theme) {
  const b = config.banner;
  const h = { ...config.hero, height: b.height };
  const p = { ...config.palette[theme], surfaceBg: config.background[theme] };
  const c = copy.banner[locale];
  const x = b.text;
  const cjk = Boolean(config.type.cjk[locale]);
  const chip = (kind, height, size, markSize) => '<span style="display:inline-flex;align-items:center;gap:' + Math.round(markSize * 0.5) + 'px;height:' + height + 'px;box-sizing:border-box;padding:0 ' + Math.round(height * 0.4) + 'px 0 ' + Math.round(height * 0.3) + 'px;border:1px solid var(--border);border-radius:9999px;font-size:' + size + 'px;font-weight:500;white-space:nowrap">' + mark(kind, markSize, theme, { shape: 'circle', bare: kind === 'github' }) + copy.names[kind] + '</span>';
  const [lead, mid, tail] = c.between;
  const word = (text) => text ? '<span style="color:var(--muted)">' + text + '</span>' : '';
  const button = (label, primary, kind) => '<span style="display:inline-flex;align-items:center;gap:7px;height:' + x.cta.height + 'px;box-sizing:border-box;padding:0 13px;border-radius:' + x.cta.radius + 'px;font-size:' + x.cta.size + 'px;font-weight:500;white-space:nowrap;' +
    (primary ? 'background:' + p.foreground + ';color:' + config.background[theme] : 'border:1px solid var(--border)') + '">' + (kind ? mark(kind, 12, theme, { bare: true }) : '') + label + '</span>';
  const text = '<div style="position:absolute;left:0;top:0;height:' + b.height + 'px;width:' + x.width + 'px;display:flex;flex-direction:column;justify-content:center;align-items:flex-start">' +
    (c.eyebrow ? '<div style="font-size:' + x.eyebrow.size + 'px;line-height:' + x.eyebrow.lineHeight + 'px;color:var(--muted)">' + c.eyebrow + '</div>' : '') +
    '<div style="margin-top:' + (c.eyebrow ? x.title.gap : 0) + 'px;font-size:' + (cjk ? x.title.cjkSize : x.title.size) + 'px;line-height:' + x.title.lineHeight + 'px;font-weight:' + x.title.weight + ';letter-spacing:' + (cjk ? 0 : x.title.tracking) + 'em">' + c.title + '</div>' +
    (lead ? '<div style="margin-top:' + x.between.gap + 'px;font-size:' + x.between.size + 'px;line-height:' + x.between.lineHeight + 'px;color:var(--muted)">' + lead + '</div>' : '') +
    '<div style="margin-top:' + (lead ? x.chips.gap : x.between.gap) + 'px;display:flex;align-items:center;gap:7px;font-size:' + x.between.size + 'px">' + chip(x.chips.kinds[0], x.chips.height, x.chips.size, x.chips.mark) + word(mid) + chip(x.chips.kinds[1], x.chips.height, x.chips.size, x.chips.mark) + word(tail) + '</div>' +
    '<div style="margin-top:' + x.cta.gap + 'px;display:flex;align-items:center;gap:6px">' + button(c.setup, true) + button('GitHub', false, 'github') +
    '<span class="mono" style="font-size:' + x.command.size + 'px;white-space:nowrap">$ ' + x.command.text + '</span></div>' +
    '<div style="margin-top:' + x.footnote.gap + 'px;font-size:' + x.footnote.size + 'px;line-height:' + x.footnote.lineHeight + 'px;color:var(--muted)">' + c.footnote + '</div></div>';
  const g = b.plugs;
  const plugs = g.items.map(({ kind, y }) => '<div style="position:absolute;right:' + (config.canvas.width - g.right) + 'px;top:' + (y - g.height / 2) + 'px">' + chip(kind, g.height, g.size, g.mark) + '</div>').join('');
  const cords = '<svg width="' + config.canvas.width + '" height="' + b.height + '" style="position:absolute;inset:0;overflow:visible">' + g.items.map(({ y, color, end, beads }) =>
    '<path d="M' + (g.right - 1) + ' ' + (y - 4) + ' a4 4 0 0 1 0 8" fill="' + p[color] + '"/>' +
    cordSvg(p, g.right + 3, y, h.hub.x - h.hub.size / 2, h.hub.y + end, { color, beads, bend: [0.45, 0.55] })).join('') + '</svg>';
  return '<div style="position:relative;height:' + b.height + 'px">' + ring(theme, h) + cords + plugs + text + '</div>';
}

export function appsGrid(locale, theme) {
  const a = config.apps;
  const cell = (config.canvas.width - a.columnGap * (a.columns - 1)) / a.columns;
  return '<div style="display:flex;flex-direction:column;gap:' + a.groupGap + 'px;padding:' + a.padding.map((v) => v + 'px').join(' ') + '">' + a.groups.map(({ id, items }) =>
    '<div style="display:flex;flex-direction:column;gap:' + a.labelGap + 'px">' +
    '<div style="font-size:' + a.labelSize + 'px;line-height:18px;font-weight:600;color:var(--muted)">' + copy.groups[locale][id] + '</div>' +
    '<div style="display:grid;grid-template-columns:repeat(' + a.columns + ',' + cell + 'px);column-gap:' + a.columnGap + 'px;row-gap:' + a.rowGap + 'px">' + items.map((kind) =>
      '<span style="display:flex;flex-direction:column;align-items:center;gap:' + a.nameGap + 'px;font-size:' + a.nameSize + 'px;line-height:16px;font-weight:500;white-space:nowrap">' + tile(kind, a.mark, theme) + copy.names[kind] + '</span>').join('') +
    '</div></div>').join('') + '</div>';
}

export function seeItWork(locale, theme) {
  const s = config.seeItWork;
  const p = config.palette[theme];
  const c = copy.seeItWork[locale];
  const you = exchangeCopy[locale].you;
  const avatar = (speaker) => speaker === 'you'
    ? '<span style="display:inline-grid;place-items:center;flex:none;box-sizing:border-box;width:' + s.avatar + 'px;height:' + s.avatar + 'px;border-radius:50%;border:1px solid var(--border-strong)">' + icon('user', 15, p.muted, 1.75) + '</span>'
    : mark(speaker, s.avatar, theme, { shape: 'circle' });
  const label = (speaker) => speaker === 'you' ? you : speaker === 'dots' ? 'Dots' : copy.names[speaker];
  const card = ({ app, title, messages }) =>
    '<div style="display:flex;flex-direction:column;border:1px solid var(--border);border-radius:' + s.radius + 'px;overflow:hidden;background:var(--surface)">' +
    '<div style="flex:none;height:' + s.bar + 'px;box-sizing:border-box;display:flex;align-items:center;gap:10.5px;padding:0 17.5px;background:var(--sunken);border-bottom:1px solid var(--border);font-size:14px;font-weight:600">' + tile(app, s.barMark, theme) + (title.startsWith('#') ? title : c[title]) + '</div>' +
    '<div style="flex:1;display:flex;flex-direction:column;gap:' + s.messageGap + 'px;padding:' + s.padding.map((v) => v + 'px').join(' ') + '">' + messages.map(([speaker, key, badge]) =>
      '<div style="display:flex;gap:10.5px;align-items:flex-start">' + avatar(speaker) +
      '<div style="min-width:0"><div style="display:flex;align-items:center;gap:6px;font-size:' + s.name + 'px;line-height:21px;font-weight:600">' + label(speaker) +
      (badge ? '<img src="' + file(swbFace(theme)) + '" alt="" style="width:' + s.badge + 'px;height:' + s.badge + 'px;border-radius:50%">' : '') + '</div>' +
      '<div style="font-size:' + s.text + 'px;line-height:' + s.lineHeight + 'px">' + c[key] + '</div></div></div>').join('') + '</div></div>';
  return '<div style="display:grid;grid-template-columns:1fr 1fr;gap:' + s.gap + 'px">' + s.cards.map(card).join('') + '</div>';
}

function hostTile(locale, theme, id) {
  const t = config.hosting.tile;
  const h = config.hosting.hosts.find((x) => x.id === id);
  const width = (config.canvas.width - t.gap * 2) / 3;
  return '<div style="width:' + width + 'px;height:' + t.height + 'px;box-sizing:border-box;border:1px solid var(--border);border-radius:' + t.radius + 'px;padding:0 ' + t.padding + 'px;display:flex;flex-direction:column;justify-content:center;gap:10px;background:var(--surface)">' +
    '<div style="display:flex;align-items:center;gap:10px;font-size:' + t.label + 'px;line-height:24px;font-weight:600"><img src="' + file(glyphs[h.mark](theme)) + '" alt="" style="width:' + t.mark + 'px;height:' + t.mark + 'px">' + h.label + '</div>' +
    '<div style="font-size:' + t.plan + 'px;line-height:20px;font-weight:500">' + copy.hosting[locale][id] + '</div>' +
    (t.details ? '<div style="font-size:' + t.detail + 'px;line-height:18px;color:var(--muted)">' + copy.hostDetails[locale][id] + '</div>' : '') + '</div>';
}

export function hostingRow(locale, theme) {
  return '<div style="display:flex;gap:' + config.hosting.tile.gap + 'px">' + config.hosting.hosts.map(({ id }) => hostTile(locale, theme, id)).join('') + '</div>';
}

export function howItWorks(locale, theme) {
  const w = config.howItWorks;
  const c = copy.howItWorks[locale];
  const gap = (config.canvas.width - w.column * 3) / 2;
  const header = (inner) => '<div style="height:' + w.header + 'px;box-sizing:border-box;display:flex;align-items:center;gap:8px;padding:0 17px;background:var(--sunken);border-bottom:1px solid var(--border);font-size:' + w.title + 'px;font-weight:600;color:var(--muted)">' + inner + '</div>';
  const column = (head, rows, rowHeight) => '<div style="width:' + w.column + 'px;height:' + w.height + 'px;box-sizing:border-box;border:1px solid var(--border);border-radius:' + w.radius + 'px;overflow:hidden;background:var(--surface)">' + head +
    rows.map((row, i) => '<div style="height:' + rowHeight + 'px;box-sizing:border-box;display:flex;align-items:center;gap:10px;padding:0 17px;font-size:' + w.text + 'px;' + (i < rows.length - 1 ? 'border-bottom:1px solid var(--border)' : '') + '">' + row + '</div>').join('') + '</div>';
  const named = (kind) => tile(kind, w.mark, theme) + copy.names[kind];
  const connector = (label) => '<div style="position:relative;width:' + gap + 'px;height:' + w.height + 'px"><div style="position:absolute;left:0;right:0;top:' + (w.height / 2 - 4.5) + 'px;border-top:1px solid var(--border-strong)"></div>' +
    '<div style="position:absolute;left:-2px;right:-2px;top:' + (w.height / 2 + 7) + 'px;text-align:center;text-wrap:balance;word-break:keep-all;font-size:' + w.label + 'px;line-height:14px;color:var(--muted)">' + label + '</div></div>';
  return '<div style="display:flex">' + column(header(c.agents), w.agents.map(named), w.row) + connector(c.in) +
    column(header(mark('swb', 19, theme, { shape: 'circle' }).replace('class="tile round"', 'class="tile round" ') + '<span style="color:var(--fg)">SwB</span>'), c.features, w.featureRow) + connector(c.out) +
    column(header(c.channels), w.channels.map(named), w.row) + '</div>';
}

function cubic(a, b, c, d, t) {
  const u = 1 - t;
  return u * u * u * a + 3 * u * u * t * b + 3 * u * t * t * c + t * t * t * d;
}

function cordPath(x0, y0, x3, y3, [b1, b2]) {
  const x1 = x0 + (x3 - x0) * b1;
  const x2 = x0 + (x3 - x0) * b2;
  return { d: 'M' + x0 + ' ' + y0 + ' C' + x1 + ' ' + y0 + ' ' + x2 + ' ' + y3 + ' ' + x3 + ' ' + y3,
    at: (t) => [cubic(x0, x1, x2, x3, t), cubic(y0, y0, y3, y3, t)] };
}

export function hero(locale, theme) {
  const h = config.hero;
  const p = config.palette[theme];
  const cjk = Boolean(config.type.cjk[locale]);
  const size = cjk ? h.headline.cjkSize : h.headline.size;
  const lines = copy.heroLines[locale].map((tokens, i) =>
    '<div class="line" data-line="' + i + '">' + tokens.map((token) => typeof token === 'string'
      ? '<span class="word">' + token + '</span>'
      : '<span class="anchor">' + mark(token.mark, token.mark === 'claude' ? h.inlineMark.avatar : h.inlineMark.tile, theme, { radius: h.inlineMark.radius }) + '</span>').join('') + '</div>').join('');
  const nodes = h.ring.nodes.map(({ kind, ring, angle }) => {
    const r = h.ring[ring];
    const rad = angle * Math.PI / 180;
    return { kind, size: r.size, x: h.hub.x + r.radius * Math.cos(rad), y: h.hub.y + r.radius * Math.sin(rad) };
  });
  const spokes = nodes.map(({ kind, x, y }) => {
    const active = h.ring.active.includes(kind);
    return '<line x1="' + h.hub.x + '" y1="' + h.hub.y + '" x2="' + x + '" y2="' + y + '" stroke="' + (active ? p.foreground : p.spoke) + '" stroke-width="' + (active ? 1.5 : h.ring.spokeWidth) + '"/>';
  }).join('');
  const place = (x, y, w, hh, inner) => '<div style="position:absolute;left:' + (x - w / 2) + 'px;top:' + (y - hh / 2) + 'px;width:' + w + 'px;height:' + hh + 'px;display:grid;place-items:center">' + inner + '</div>';
  const decorations = h.ring.decorations.map(({ type, angle, radius }) => {
    const rad = angle * Math.PI / 180;
    const x = h.hub.x + radius * Math.cos(rad);
    const y = h.hub.y + radius * Math.sin(rad);
    if (type === 'check') return place(x, y, 18, 18, '<span style="display:grid;place-items:center;width:18px;height:18px;border-radius:50%;background:' + p.route + '">' + icon('check', 11, '#fff', 3) + '</span>');
    if (type === 'doc') return place(x, y, 22, 28, '<span class="tile" style="width:22px;height:28px;border-radius:4px;display:flex;flex-direction:column;gap:3px;align-items:flex-start;justify-content:center;padding:0 5px"><i style="width:11px;height:2px;background:' + p.intake + '"></i><i style="width:9px;height:2px;background:' + p.subtle + '"></i><i style="width:11px;height:2px;background:' + p.subtle + '"></i><i style="width:7px;height:2px;background:' + p.subtle + '"></i></span>');
    return place(x, y, 36, 20, '<span class="tile" style="width:36px;height:20px;border-radius:4px;display:flex;flex-direction:column;gap:3px;align-items:flex-start;justify-content:center;padding:0 7px"><i style="width:20px;height:2px;background:' + p.subtle + '"></i><i style="width:13px;height:2px;background:' + p.subtle + '"></i></span>');
  }).join('');
  const marks = nodes.map(({ kind, size: s, x, y }) => place(x, y, s, s, mark(kind, s, theme))).join('');
  const script = '<script>(' + String(function layout(h, palette, beadsFn) {
    const root = document.getElementById('c');
    const box = root.getBoundingClientRect();
    const svg = document.getElementById('cords');
    for (const cord of h.cords) {
      const line = root.querySelector('[data-line="' + cord.line + '"]');
      const last = line.lastElementChild.getBoundingClientRect();
      const x0 = last.right - box.left + h.jack.gap;
      const y0 = last.top - box.top + last.height / 2;
      const x3 = h.hub.x - h.hub.size / 2;
      const y3 = h.hub.y + cord.end;
      const x1 = x0 + (x3 - x0) * cord.bend[0];
      const x2 = x0 + (x3 - x0) * cord.bend[1];
      const color = palette[cord.color];
      const at = (t) => { const u = 1 - t; return [u * u * u * x0 + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x3, u * u * u * y0 + 3 * u * u * t * y0 + 3 * u * t * t * y3 + t * t * t * y3]; };
      let out = '<path d="M' + x0 + ' ' + y0 + ' C' + x1 + ' ' + y0 + ' ' + x2 + ' ' + y3 + ' ' + x3 + ' ' + y3 + '" fill="none" stroke="' + color + '" stroke-width="' + cord.width + '" stroke-linecap="round"/>';
      out += '<circle cx="' + x0 + '" cy="' + y0 + '" r="' + h.jack.radius + '" fill="' + color + '"/>';
      for (const t of cord.beads) { const [x, y] = at(t); out += '<circle cx="' + x + '" cy="' + y + '" r="' + (h.jack.radius + 2) + '" fill="' + color + '"/>'; }
      svg.insertAdjacentHTML('beforeend', out);
    }
  }) + ')(' + JSON.stringify(h) + ',' + JSON.stringify(p) + ')</script>';
  return '<style>.headline{position:absolute;left:0;top:' + h.headline.top + 'px;font-size:' + size + 'px;font-weight:' + h.headline.weight + ';letter-spacing:' + (cjk ? 0 : h.headline.tracking) + 'em;line-height:' + h.headline.lineHeight + 'px}' +
    '.line{display:flex;align-items:center;gap:' + h.headline.gap + 'px;height:' + h.headline.lineHeight + 'px;white-space:nowrap}</style>' +
    '<div style="position:relative;height:' + h.height + 'px">' +
    '<svg width="' + config.canvas.width + '" height="' + h.height + '" style="position:absolute;inset:0">' + spokes + '</svg>' +
    decorations + marks + place(h.hub.x, h.hub.y, h.hub.size, h.hub.size, mark('swb', h.hub.size, theme)) +
    '<svg id="cords" width="' + config.canvas.width + '" height="' + h.height + '" style="position:absolute;inset:0;overflow:visible"></svg>' +
    '<div class="headline">' + lines + '</div></div>' + script;
}

export function apps(locale, theme) {
  const a = config.apps;
  const labels = copy.groups[locale];
  const cell = Math.floor(config.canvas.width / a.columns);
  return '<div style="display:flex;flex-direction:column;gap:' + a.groupGap + 'px">' + a.groups.map(({ id, items }) =>
    '<div style="display:flex;flex-direction:column;gap:' + a.labelGap + 'px">' +
    '<div style="font-size:' + a.labelSize + 'px;line-height:18px;font-weight:500;color:var(--muted)">' + labels[id] + '</div>' +
    '<div style="display:grid;grid-template-columns:repeat(' + a.columns + ',' + cell + 'px);row-gap:' + a.rowGap + 'px">' + items.map((kind) =>
      '<span style="display:flex;flex-direction:column;align-items:center;gap:' + a.nameGap + 'px;font-size:' + a.nameSize + 'px;line-height:16px;font-weight:500;white-space:nowrap">' + mark(kind, a.mark, theme, { shape: a.shape }) + copy.names[kind] + '</span>').join('') +
    '</div></div>').join('') + '</div>';
}

export function exchange(locale, theme) {
  const e = config.exchange;
  const p = config.palette[theme];
  const card = (app) => {
    const scene = exchangeScenes.find((s) => s.app === app);
    const name = (speaker) => speaker === 'you' ? exchangeCopy[locale].you : agentNames[speaker];
    const avatar = (speaker) => speaker === 'you'
      ? '<span class="tile round" style="width:' + e.avatar + 'px;height:' + e.avatar + 'px;background:var(--sunken)">' + icon('user', 18, p.muted) + '</span>'
      : mark(speaker, e.avatar, theme, { radius: e.avatar / 2 });
    const messages = scene.messages.map(([speaker, text]) =>
      '<div style="display:flex;gap:8px;align-items:flex-start">' + avatar(speaker) +
      '<div style="min-width:0"><p style="margin:0;font-size:' + e.text + 'px;line-height:20px;font-weight:600">' + name(speaker) +
      (speaker !== 'you' && speaker !== app ? '<img src="' + file(swbFace(theme)) + '" alt="" style="width:14px;height:14px;border-radius:50%;margin-inline-start:6px;vertical-align:-2px">' : '') +
      '</p><p style="margin:0;font-size:' + e.text + 'px;line-height:20px">' + text[locale] + '</p></div></div>').join('');
    return '<div style="border:1px solid var(--border);border-radius:' + e.radius + 'px;overflow:hidden;background:var(--surface)">' +
      '<div style="height:' + e.bar + 'px;display:flex;align-items:center;justify-content:space-between;gap:8px;padding:0 12px;background:var(--sunken);border-bottom:1px solid var(--border)">' +
      '<span style="display:flex;align-items:center;gap:8px;font-size:14px;font-weight:600">' + mark(app, e.avatar, theme, { radius: e.avatar / 2 }) + agentNames[app] + '</span>' +
      '<span style="display:flex;align-items:center;gap:6px;font-size:12px;color:var(--muted)">' + icon('settings', 14, p.muted) + exchangeCopy[locale].setup + '</span></div>' +
      '<div style="display:flex;flex-direction:column;gap:6px;padding:10px 12px">' + messages + '</div></div>';
  };
  return '<div style="display:grid;grid-template-columns:1fr 1fr;gap:' + e.gap + 'px">' + e.scenes.map(card).join('') + '</div>';
}

function hostRow(theme, { markKind, title, sub, aside, command, accent }) {
  const t = config.hosting.tile;
  const face = glyphs[markKind] ? '<img src="' + file(glyphs[markKind](theme)) + '" alt="" style="width:' + t.mark + 'px;height:' + t.mark + 'px">' : icon(markKind, t.mark, config.palette[theme].foreground, 1.75);
  return '<div style="box-sizing:border-box;border:1px solid var(--border);border-radius:' + t.radius + 'px;padding:18px ' + t.padding + 'px;display:flex;flex-direction:column;gap:10px;background:var(--surface)">' +
    '<div style="display:flex;align-items:center;gap:10px;font-size:' + t.label + 'px;line-height:24px;font-weight:600">' + face + '<span style="flex:1">' + title + '</span>' +
    (aside ? '<span style="font-size:' + t.label + 'px;font-weight:600;color:' + accent + '">' + aside + '</span>' : '') + '</div>' +
    '<div style="font-size:' + t.plan + 'px;line-height:20px;font-weight:500">' + sub + '</div>' +
    '<div class="mono" style="font-size:' + t.detail + 'px;line-height:18px;color:var(--muted)">$ ' + command + '</div></div>';
}

export function hostLocal(locale, theme) {
  const c = copy.hosting[locale];
  return hostRow(theme, { markKind: config.hosting.local.mark, title: 'Cloudflare Tunnel', sub: c.computer, aside: c.free, accent: config.palette[theme].route, command: config.hosting.local.command });
}

export function hostCompose(locale, theme) {
  const c = copy.hosting[locale];
  return hostRow(theme, { markKind: config.hosting.compose.mark, title: 'Docker Compose', sub: c.server, command: config.hosting.compose.command });
}

export function host(id) {
  return (locale, theme) => {
    const h = config.hosting.hosts.find((x) => x.id === id);
    const c = copy.hosting[locale];
    const p = config.palette[theme];
    return '<div style="width:' + Math.floor((config.canvas.width - 24) / 3) + 'px;box-sizing:border-box;border:1px solid var(--border);border-radius:' + config.hosting.radius + 'px;padding:20px;display:flex;flex-direction:column;gap:12px">' +
      mark(h.mark, 32, theme, { bare: true }) +
      '<div><div style="font-size:16px;font-weight:600;line-height:22px">' + h.label + '</div>' +
      '<div style="font-size:14px;line-height:20px;color:var(--muted)">' + c[id] + '</div></div>' +
      '<div style="display:flex;align-items:center;gap:4px;font-size:13px;font-weight:500">' + c.guide + icon('arrow', 14, p.foreground) + '</div></div>';
  };
}

export function lanes(locale, theme) {
  const l = config.lanes;
  const p = config.palette[theme];
  const W = config.canvas.width;
  const cx = W / 2;
  const cy = l.height / 2;
  const row = (i, n) => cy + (i - (n - 1) / 2) * l.laneGap;
  const left = 200;
  const right = W - 200;
  const routed = (kind, side) => l.routes.some((r) => r[side] === kind);
  let paths = '';
  let labels = '';
  const lane = (kind, i, n, side) => {
    const y = row(i, n);
    const x0 = side === 'from' ? left + 8 : right - 8;
    const hubEdge = side === 'from' ? cx - l.hub / 2 : cx + l.hub / 2;
    const yEnd = cy + (i - (n - 1) / 2) * 6;
    const reply = side === 'from' ? l.reply.to === kind : l.reply.from === kind;
    const color = routed(kind, side) ? (side === 'from' ? p.intake : p.route) : p.spoke;
    const { d, at } = cordPath(x0, y, hubEdge, yEnd, [0.45, 0.55]);
    paths += '<path d="' + d + '" fill="none" stroke="' + color + '" stroke-width="' + (color === p.spoke ? 1.25 : 2) + '"/>';
    paths += '<circle cx="' + x0 + '" cy="' + y + '" r="3.5" fill="' + (color === p.spoke ? p.subtle : color) + '"/>';
    if (color !== p.spoke) { const [bx, by] = at(0.4); paths += '<circle cx="' + bx + '" cy="' + by + '" r="5" fill="' + color + '"/>'; }
    if (reply) {
      const off = cordPath(x0, y + 7, hubEdge, yEnd + 7, [0.45, 0.55]);
      paths += '<path d="' + off.d + '" fill="none" stroke="' + p.sink + '" stroke-width="2"/>';
    }
    const name = '<span style="font-size:14px;font-weight:500;white-space:nowrap">' + copy.names[kind] + '</span>';
    const tile = mark(kind, l.mark, theme, { shape: l.shape });
    const inner = side === 'from' ? name + tile : tile + name;
    labels += '<div style="position:absolute;top:' + (y - l.mark / 2) + 'px;' + (side === 'from' ? 'right:' + (W - left) + 'px' : 'left:' + right + 'px') + ';display:flex;align-items:center;gap:10px;height:' + l.mark + 'px">' + inner + '</div>';
  };
  l.in.forEach((kind, i) => lane(kind, i, l.in.length, 'from'));
  l.out.forEach((kind, i) => lane(kind, i, l.out.length, 'to'));
  return '<div style="position:relative;height:' + l.height + 'px"><svg width="' + W + '" height="' + l.height + '" style="position:absolute;inset:0">' + paths + '</svg>' + labels +
    '<div style="position:absolute;left:' + (cx - l.hub / 2) + 'px;top:' + (cy - l.hub / 2) + 'px">' + mark('swb', l.hub, theme) + '</div></div>';
}

export const components = {
  banner: { render: banner, localized: true },
  apps: { render: appsGrid, localized: true },
  'see-it-work': { render: seeItWork, localized: true },
  hosting: { render: hostingRow, localized: true },
  'host-fly': { render: (l, t) => hostTile(l, t, 'fly'), localized: true, optional: true },
  'host-render': { render: (l, t) => hostTile(l, t, 'render'), localized: true, optional: true },
  'host-railway': { render: (l, t) => hostTile(l, t, 'railway'), localized: true, optional: true },
  'how-it-works': { render: howItWorks, localized: true },
  'host-local': { render: hostLocal, localized: true, optional: true },
  'host-compose': { render: hostCompose, localized: true, optional: true },
  patch: { render: hero, localized: true, optional: true },
  lanes: { render: lanes, localized: false, optional: true },
};

export function visibleCopy() {
  return [
    ...Object.values(copy.heroLines).flat(2).filter((t) => typeof t === 'string'),
    ...Object.values(copy.heroAlt),
    ...Object.values(copy.banner).flatMap((b) => [b.eyebrow, b.title, ...b.between, b.setup, b.footnote].filter(Boolean)),
    ...Object.values(copy.seeItWork).flatMap(Object.values),
    ...Object.values(copy.hostDetails).flatMap(Object.values),
    ...Object.values(copy.howItWorks).flatMap((h) => [h.agents, h.channels, h.in, h.out, ...h.features]),
    ...Object.values(copy.groups).flatMap(Object.values),
    ...Object.values(copy.hosting).flatMap(Object.values),
    ...Object.values(copy.names),
    ...exchangeScenes.flatMap((s) => s.messages.flatMap(([, text]) => Object.values(text))),
  ];
}

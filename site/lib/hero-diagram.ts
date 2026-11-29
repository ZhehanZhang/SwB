import type { HeroApp } from './live';

export type Point = { x: number; y: number };
export type Spring = Point & { vx: number; vy: number };
type Coordinates = [number, number];
type Socket = { kind: HeroApp; wide: Coordinates; compact: Coordinates };

export const boards = {
  wide: { width: 1440, height: 426, hub: { x: 720, y: 211 }, hubSize: 72, markSizes: [44, 38] },
  compact: { width: 390, height: 288, hub: { x: 195, y: 143 }, hubSize: 52, markSizes: [31, 27] },
} as const;

export type BoardLayout = keyof typeof boards;
export const rings: Socket[][] = [
  [
    { kind: 'grok', wide: [720, 22], compact: [195, 15] },
    { kind: 'grok-bot', wide: [907, 35], compact: [243, 21] },
    { kind: 'capy', wide: [1067, 75], compact: [288, 36] },
    { kind: 'claude-code', wide: [1177, 134], compact: [324, 61] },
    { kind: 'chatgpt', wide: [1188, 211], compact: [345, 143] },
    { kind: 'codex', wide: [1177, 289], compact: [324, 225] },
    { kind: 'gemini', wide: [1067, 348], compact: [288, 250] },
    { kind: 'amp', wide: [907, 388], compact: [243, 266] },
    { kind: 'orca', wide: [720, 401], compact: [195, 272] },
    { kind: 'paseo', wide: [533, 388], compact: [147, 266] },
    { kind: 'conductor', wide: [373, 348], compact: [103, 250] },
    { kind: 'openclaw', wide: [264, 289], compact: [66, 225] },
    { kind: 'claude', wide: [252, 211], compact: [45, 143] },
    { kind: 'claude-project', wide: [264, 134], compact: [66, 61] },
    { kind: 'dots', wide: [373, 75], compact: [103, 36] },
    { kind: 'muse', wide: [533, 35], compact: [147, 21] },
  ],
  [
    { kind: 'discord', wide: [720, 108], compact: [195, 81] },
    { kind: 'telegram', wide: [944, 154], compact: [260, 99] },
    { kind: 'wechat', wide: [944, 269], compact: [260, 187] },
    { kind: 'github', wide: [720, 315], compact: [195, 205] },
    { kind: 'webhook', wide: [496, 269], compact: [130, 187] },
    { kind: 'slack', wide: [496, 154], compact: [130, 99] },
  ],
];

export const sockets = rings.flat();
export const socketIndex = new Map(sockets.map(({ kind }, index) => [kind, index]));

export function cord(layout: BoardLayout, kind: HeroApp, side: number, offset = { x: 0, y: 0 }, scale = { x: 1, y: 1 }) {
  const { width, height, hub, hubSize, markSizes } = boards[layout];
  const index = socketIndex.get(kind)!;
  const [x, y] = sockets[index][layout];
  const dx = (hub.x - x) / scale.x - offset.x;
  const dy = (hub.y - y) / scale.y - offset.y;
  const distance = Math.hypot(dx, dy);
  const vx = distance ? dx / distance : 1;
  const vy = distance ? dy / distance : 0;
  const markPad = markSizes[index < rings[0].length ? 0 : 1] / 2 + 1;
  const hubPad = hubSize / 2 + 3;
  const from = { x: x + (offset.x + vx * markPad) * scale.x, y: y + (offset.y + vy * markPad) * scale.y };
  const to = { x: hub.x - vx * hubPad * scale.x, y: hub.y - vy * hubPad * scale.y };
  const bow = Math.min(34, distance * .1) * (side ? 1 : -1);
  const point = (fraction: number, bend = 0) => {
    const x = from.x + (to.x - from.x) * fraction - vy * bend * scale.x;
    const y = from.y + (to.y - from.y) * fraction + vx * bend * scale.y;
    return `${Math.max(0, Math.min(width, x))} ${Math.max(0, Math.min(height, y))}`;
  };
  return `M${point(0)} C${point(.3, bow)} ${point(.68, bow)} ${point(1)}`;
}

export function spring(): Spring {
  return { x: 0, y: 0, vx: 0, vy: 0 };
}

export function integrate(point: Spring, delta: number) {
  if (Math.max(Math.abs(point.x), Math.abs(point.y), Math.abs(point.vx), Math.abs(point.vy)) < .05) {
    point.x = point.y = point.vx = point.vy = 0;
    return;
  }
  for (let dt = Math.min(delta / 1000, .032); dt > 0;) {
    const step = Math.min(dt, 1 / 120);
    point.vx += (-point.x * 260 - point.vx * 22) * step;
    point.vy += (-point.y * 260 - point.vy * 22) * step;
    point.x += point.vx * step;
    point.y += point.vy * step;
    dt -= step;
  }
}

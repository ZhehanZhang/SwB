import { HERO_INITIAL, type HeroApp, type HeroPair } from './live';

export type Point = { x: number; y: number };
export type Spring = Point & { vx: number; vy: number };
export type Pose = Point & { size: number; headline: number; exitAngle?: number };
export type Slot = Point & { size: number };
export const rings: HeroApp[][] = [
  ['grok', 'grok-bot', 'capy', 'claude-code', 'chatgpt', 'codex', 'gemini', 'amp', 'orca', 'paseo', 'conductor', 'openclaw', 'claude', 'claude-project', 'dots', 'muse', 'herdr', 'rex'],
  ['discord', 'telegram', 'wechat', 'github', 'webhook', 'slack'],
];
export const sockets = rings.flat();
const initialFan: HeroApp[] = [
  'openclaw', 'dots', 'conductor', 'paseo', 'amp', 'claude-code', 'codex', 'claude-project', 'gemini', 'grok-bot', 'grok', 'orca', 'muse', 'capy', 'herdr', 'rex',
  'discord', 'wechat', 'webhook', 'github', 'slack', 'telegram',
];
export const FAN = initialFan.length;
export const initialSeats = [...initialFan, HERO_INITIAL.a, HERO_INITIAL.b];

export function exchangeSeats(previous: HeroApp[], pair: HeroPair) {
  const seats = [...previous];
  for (const [seat, kind] of [[FAN, pair.a], [FAN + 1, pair.b]] as const) {
    const vacated = seats.indexOf(kind);
    [seats[vacated], seats[seat]] = [seats[seat], seats[vacated]];
  }
  return seats;
}

export const FLOAT_BREATH = .04;
export const SPOKE_GAP = 8;

export function floatAt(bearing: number, time: number, headline: boolean) {
  const half = headline ? .5 : 1, turn = 2 * Math.PI * time;
  return {
    x: 5 * half * Math.sin(turn / 5200 + bearing),
    y: 4 * half * Math.sin(turn / 7800 + bearing + Math.PI / 2),
    breath: Math.sin(turn / 6500 + bearing),
  };
}

export const clamp = (value: number, low = 0, high = 1) => Math.max(low, Math.min(high, value));
export const mix = (a: number, b: number, progress: number) => a + (b - a) * progress;
export const ease = (progress: number) => progress * progress * (3 - 2 * progress);
export function hash(kind: HeroApp, cycle = 0) {
  let value = 2166136261;
  for (const char of `${kind}/${cycle}`) value = Math.imul(value ^ char.charCodeAt(0), 16777619);
  value = Math.imul(value ^ (value >>> 16), 0x85ebca6b);
  return ((value ^ (value >>> 13)) >>> 0) / 0x100000000;
}

const PHONE_INNER = .6;
const GOLDEN = Math.PI * (3 - Math.sqrt(5));
const FIELD_TURN = -Math.PI / 2;
const FIELD_GAP = 26;
const PHONE_TOP_CLEAR = 20;
const phoneScale = (width: number) => (width / 390) ** 1.3;
const phoneOuterMax = (width: number) => Math.max(30, 52 * phoneScale(width));
const phoneRadius = (width: number) => (width - 32) / 2 - phoneOuterMax(width) / 2;
const dialTop = Math.sin(55 * Math.PI / 180);
const slope = (k: number) => (k * (1 - 52 / 390) / 2 + 52 / 390) * 100;
export const phoneFanDepth = 'calc(' + slope(1 + dialTop) + 'cqw - ' + (16 * (1 + dialTop) + 225 - 88 - PHONE_TOP_CLEAR + 16) + 'px)';

function dial(radius: number, count: number, skipFrom: number, skipTo: number, offset: number) {
  const span = 360 - (skipTo - skipFrom), step = span / (offset ? count : count - 1);
  return Array.from({ length: count }, (_, k) => {
    const angle = (skipTo + step * (k + offset)) * Math.PI / 180;
    return { x: radius * Math.cos(angle), y: radius * Math.sin(angle) };
  });
}

type Survey = { baseline: number; headlineSlots: [Slot, Slot]; lineTop: number; viewHeight: number };

export function layout(width: number, survey?: Survey) {
  const compact = width < 768;
  const scale = phoneScale(width);
  const diameter = compact ? Math.max(68, 80 * scale) : 120;
  const radius = phoneRadius(width);
  const hub = { x: width / 2, y: (survey?.baseline ?? (compact ? 88 : 142)) + (compact ? PHONE_TOP_CLEAR + radius * dialTop + phoneOuterMax(width) / 2 : 40 + diameter / 2), size: diameter };
  const headlineSize = compact ? 44 : 96;
  const headlineSlots = survey?.headlineSlots ?? ([-1, 1] as const).map(side => ({
    x: hub.x + side * (compact ? 125 : 220), y: hub.y - diameter / 2 - (compact ? 80 : 120), size: headlineSize,
  }));
  const marks: Point[] = [], portAngles: number[] = [];
  if (compact) {
    for (const point of [...dial(radius, 13, -125, -55, 0), ...dial(radius * PHONE_INNER, 9, -120, -60, .5)]) {
      marks.push({ x: hub.x + point.x, y: hub.y + point.y });
      portAngles.push(Math.atan2(point.y, point.x));
    }
    portAngles.push(-Math.PI / 2 - .2, -Math.PI / 2 + .2);
    return { hub, marks, headlineSlots, portAngles, compact, outer: 13, depth: radius,
      ranges: [[Math.max(30, 40 * scale), phoneOuterMax(width)], [Math.max(22, 28 * scale), Math.max(24, 34 * scale)]] };
  }
  const top = Math.max(survey?.baseline ?? 142, ...headlineSlots.map(({ y, size }) => y + size / 2)) + 20;
  const bottom = (survey?.lineTop ?? top + 360) - 20;
  const room = (bottom - top) / 2;
  hub.y = (top + bottom) / 2;
  const rx = (width - 32) / 2;
  let unit = clamp(Math.sqrt((.9 * Math.PI * rx * room - (diameter + 2 * FIELD_GAP) ** 2) / (.87 * FAN)) - FIELD_GAP, 72, 152);
  let sizes: number[] = [], points: Point[] = [];
  for (let attempt = 0; attempt < 8; attempt++, unit *= .94) {
    sizes = Array.from({ length: FAN }, (_, k) => unit * (1.12 - .24 * k / (FAN - 1)));
    points = sizes.map((size, k) => {
      const angle = k * GOLDEN + FIELD_TURN, rho = Math.sqrt((k + .5) / FAN);
      return { x: rho * (rx - size / 2) * Math.cos(angle), y: rho * (room - size / 2) * Math.sin(angle) };
    });
    for (let pass = 0; pass < 600; pass++) {
      points.forEach((p, i) => {
        let fx = 0, fy = 0;
        const push = (x: number, y: number, want: number, share: number) => {
          const d = Math.hypot(p.x - x, p.y - y) || .01;
          if (d < want) { fx += (p.x - x) / d * (want - d) * share; fy += (p.y - y) / d * (want - d) * share; }
        };
        push(0, 0, diameter / 2 + FIELD_GAP + sizes[i] / 2, 1);
        points.forEach((q, j) => { if (j !== i) push(q.x, q.y, (sizes[i] + sizes[j]) / 2 + 4 + FIELD_GAP, .5); });
        if (pass >= 400) {
          let near = { gap: Infinity, x: 0, y: 0 };
          [...points.map((q, j) => ({ ...q, size: sizes[j], j })), { x: 0, y: 0, size: diameter, j: -1 }].forEach(q => {
            if (q.j === i) return;
            const gap = Math.hypot(p.x - q.x, p.y - q.y) - (sizes[i] + 4 + q.size) / 2;
            if (gap < near.gap) near = { gap, x: q.x, y: q.y };
          });
          if (near.gap > 28) {
            const d = Math.hypot(p.x - near.x, p.y - near.y);
            fx -= (p.x - near.x) / d * (near.gap - 26) / 2;
            fy -= (p.y - near.y) / d * (near.gap - 26) / 2;
          }
        }
        p.x += fx;
        p.y += fy;
        const a = rx - sizes[i] / 2, b = room - sizes[i] / 2, k = Math.hypot(p.x / a, p.y / b);
        if (k > 1) { p.x /= k; p.y /= k; }
      });
    }
    const circles = [...points.map((p, i) => ({ ...p, d: sizes[i] + 8 })), { x: 0, y: 0, d: diameter }];
    const least = Math.min(...circles.flatMap((p, i) => circles.slice(i + 1).map(q => Math.hypot(p.x - q.x, p.y - q.y) - (p.d + q.d) / 2)));
    if (least >= 16) break;
  }
  const seatRanges: number[][] = [];
  points.forEach((point, k) => {
    marks.push({ x: hub.x + point.x, y: hub.y + point.y });
    portAngles.push(Math.atan2(point.y, point.x));
    seatRanges.push([sizes[k] - 4, sizes[k] + 4]);
  });
  portAngles.push(-Math.PI / 2 - .25, -Math.PI / 2 + .25);
  return { hub, marks, headlineSlots, portAngles, compact, outer: 20, depth: room, ranges: [[64, 104], [64, 104]], seatRanges };
}

export type Diagram = ReturnType<typeof layout>;

export type Rect = { left: number; top: number; right: number; bottom: number };
export type LaneLimits = { width: number; obstacles: Rect[] };


export function baseSize(diagram: Diagram, kind: HeroApp, slot: number, cycle: number) {
  if (slot >= FAN) return { size: diagram.headlineSlots[slot - FAN].size, min: 0, max: Infinity };
  const [min, max] = diagram.seatRanges?.[slot] ?? diagram.ranges[slot < diagram.outer ? 0 : 1];
  const band = (max - min - 4.2) / 2;
  const lo = slot % 2 ? max - band : min;
  const hi = lo + band;
  return { size: mix(lo, hi, hash(kind, cycle)), min: lo, max: hi };
}

export function cordControl(port: Point, hubPoint: Point, hub: Point) {
  const dx = hubPoint.x - port.x, dy = hubPoint.y - port.y;
  const mid = { x: (port.x + hubPoint.x) / 2, y: (port.y + hubPoint.y) / 2 };
  let side = Math.sign(mid.x - hub.x) * Math.sign(-dy);
  if (!side && (Math.abs(port.x - hub.x) > .001 || Math.abs(hubPoint.x - hub.x) > .001)) {
    side = port.y < hub.y ? Math.sign(dx) : -Math.sign(dx);
  }
  return { x: mid.x - .1 * side * dy, y: mid.y + .1 * side * dx };
}

export function terminals(mark: Pose, hub: Slot, angle?: number) {
  const bearing = Math.atan2(hub.y - mark.y, hub.x - mark.x);
  const turn = (Math.PI / 2 - bearing + 3 * Math.PI) % (2 * Math.PI) - Math.PI;
  const exit = mark.exitAngle ?? bearing + turn * mark.headline;
  const port = { x: mark.x + mark.size / 2 * Math.cos(exit), y: mark.y + mark.size / 2 * Math.sin(exit) };
  const radial = angle ?? Math.atan2(port.y - hub.y, port.x - hub.x);
  return { port, hubPoint: { x: hub.x + hub.size / 2 * Math.cos(radial), y: hub.y + hub.size / 2 * Math.sin(radial) } };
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

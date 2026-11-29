import { HERO_INITIAL, type HeroApp, type HeroPair } from './live';

export type Point = { x: number; y: number };
export type Spring = Point & { vx: number; vy: number };
export type Pose = Point & { size: number; headline: number; exitAngle?: number };
export type Slot = Point & { size: number };
export const rings: HeroApp[][] = [
  ['grok', 'grok-bot', 'capy', 'claude-code', 'chatgpt', 'codex', 'gemini', 'amp', 'orca', 'paseo', 'conductor', 'openclaw', 'claude', 'claude-project', 'dots', 'muse'],
  ['discord', 'telegram', 'wechat', 'github', 'webhook', 'slack'],
];
export const sockets = rings.flat();
const initialFan: HeroApp[] = [
  'openclaw', 'dots', 'conductor', 'paseo', 'amp', 'claude-code', 'codex', 'claude-project', 'gemini', 'grok-bot', 'grok', 'orca', 'muse', 'capy',
  'discord', 'wechat', 'webhook', 'github', 'slack', 'telegram',
];
export const initialSeats = [...initialFan, HERO_INITIAL.a, HERO_INITIAL.b];

export function exchangeSeats(previous: HeroApp[], pair: HeroPair) {
  const seats = [...previous];
  for (const [seat, kind] of [[20, pair.a], [21, pair.b]] as const) {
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
const radians = Math.PI / 180;
export function hash(kind: HeroApp, cycle = 0) {
  let value = 2166136261;
  for (const char of `${kind}/${cycle}`) value = Math.imul(value ^ char.charCodeAt(0), 16777619);
  value = Math.imul(value ^ (value >>> 16), 0x85ebca6b);
  return ((value ^ (value >>> 13)) >>> 0) / 0x100000000;
}

type FanSeat = readonly [x: number, y: number, angle: number];
type FanFrame = readonly [width: number, right: readonly FanSeat[]];

const wideFans: readonly FanFrame[] = [
  [768, [
    [338.7323, -37.9949, -7.1702], [329.5542, 84.7813, 14.8414], [308.2924, 141.0275, 24.5819], [240.1101, 234.3218, 44.3015],
    [193.1848, 271.9349, 54.6096], [104.3411, 318.4726, 74.4257], [36.0733, 328.7142, 84.7727],
    [293.8813, 38.2301, 7.7414], [204.7288, 139.2495, 34.2218], [106.5379, 180.8059, 62.3963],
  ]],
  [900, [
    [403.1604, -45.2217, -7.2803], [384.9195, 107.2173, 15.5979], [355.9481, 160.0195, 24.2062], [259.6695, 254.1097, 44.3803],
    [203.5753, 285.7531, 54.5333], [104.7779, 321.8714, 74.5114], [36.073, 329.0979, 84.7788],
    [293.988, 37.7833, 8.1971], [204.7593, 139.2582, 34.2196], [106.4601, 180.8215, 62.4175],
  ]],
  [1100, [
    [499.6352, -56.0431, -7.4829], [458.6712, 140.6125, 17.0986], [417.4634, 187.2627, 24.1986], [280.1086, 275.0631, 44.4798],
    [213.2829, 299.3795, 54.5333], [105.0262, 324.7559, 74.6016], [36.0728, 329.419, 84.7839],
    [293.8635, 38.5939, 8.4146], [205.2042, 139.011, 34.1181], [106.3284, 180.8601, 62.4553],
  ]],
  [1440, [
    [512.063, -57.4371, -7.5198], [467.5015, 144.4951, 17.2063], [424.1159, 190.9399, 24.3063], [282.0732, 277.2294, 44.5076],
    [214.2222, 300.6958, 54.5335], [105.043, 325.0149, 74.6114], [36.0725, 329.4477, 84.784],
    [293.8749, 38.5876, 8.4403], [205.3141, 138.9527, 34.0895], [106.314, 180.868, 62.4601],
  ]],
];

const PHONE_INNER = .6;
const PHONE_TOP_CLEAR = 20;
const phoneScale = (width: number) => (width / 390) ** 1.3;
const phoneOuterMax = (width: number) => Math.max(30, 52 * phoneScale(width));
const phoneRadius = (width: number) => (width - 32) / 2 - phoneOuterMax(width) / 2;
const dialTop = Math.sin(55 * Math.PI / 180);
const slope = (k: number) => (k * (1 - 52 / 390) / 2 + 52 / 390) * 100;
export const phoneFanDepth = 'calc(' + slope(1 + dialTop) + 'cqw - ' + (16 * (1 + dialTop) + 225 - 88 - PHONE_TOP_CLEAR + 16) + 'px)';

function arcSpread(rx: number, ry: number, from: number, to: number, count: number) {
  const n = 600, length = [0];
  const at = (t: number) => ({ x: rx * Math.cos(t), y: ry * Math.sin(t) });
  for (let i = 1; i <= n; i++) {
    const p = at(mix(from, to, i / n)), q = at(mix(from, to, (i - 1) / n));
    length.push(length[i - 1] + Math.hypot(p.x - q.x, p.y - q.y));
  }
  return Array.from({ length: count }, (_, k) => {
    const goal = length[n] * k / (count - 1);
    const i = Math.max(1, length.findIndex(l => l >= goal - 1e-9));
    return at(mix(from, to, (i - 1 + (goal - length[i - 1]) / (length[i] - length[i - 1] || 1)) / n));
  });
}

function dial(radius: number, count: number, skipFrom: number, skipTo: number, offset: number) {
  const span = 360 - (skipTo - skipFrom), step = span / (offset ? count : count - 1);
  return Array.from({ length: count }, (_, k) => {
    const angle = (skipTo + step * (k + offset)) * Math.PI / 180;
    return { x: radius * Math.cos(angle), y: radius * Math.sin(angle) };
  });
}

type Survey = { baseline: number; headlineSlots: [Slot, Slot] };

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
  const [a, b] = headlineSlots.map(({ x, y, size }) => Math.atan2(y + size / 2 - hub.y, x - hub.x));
  const marks: Point[] = [], portAngles: number[] = [];
  if (compact) {
    for (const point of [...dial(radius, 12, -125, -55, 0), ...dial(radius * PHONE_INNER, 8, -120, -60, .5)]) {
      marks.push({ x: hub.x + point.x, y: hub.y + point.y });
      portAngles.push(Math.atan2(point.y, point.x));
    }
    portAngles.push(-Math.PI / 2 - .2, -Math.PI / 2 + .2);
    return { hub, marks, headlineSlots, portAngles, compact, outer: 12, depth: radius,
      ranges: [[Math.max(30, 40 * scale), phoneOuterMax(width)], [Math.max(26, 34 * scale), Math.max(26, 42 * scale)]] };
  }
  const upper = clamp(wideFans.findLastIndex(([at]) => at <= width) + 1, 1, wideFans.length - 1);
  const [lowWidth, near] = wideFans[upper - 1], [highWidth, far] = wideFans[upper];
  const u = clamp((width - lowWidth) / (highWidth - lowWidth));
  const rx = Math.min(640, (width - 80) / 2), ry = .46 * rx, fit = clamp(rx / 640 * .94);
  const bearings = near.map(([x, y], i) => Math.atan2(mix(y, far[i][1], u), mix(x, far[i][0], u)));
  const spread = arcSpread(rx, ry, bearings[0], bearings[6], 7);
  const right = near.map(([, , angle], i): FanSeat => {
    const point = i < 7 ? spread[i] : { x: .58 * rx * Math.cos(bearings[i]), y: .58 * ry * Math.sin(bearings[i]) };
    return [point.x, point.y, radians * mix(angle, far[i][2], u)];
  });
  for (const ring of [right.slice(0, 7), right.slice(7)]) {
    for (const [x, y, angle] of ring) {
      marks.push({ x: hub.x - x, y: hub.y + y });
      portAngles.push(Math.PI - angle);
    }
    for (const [x, y, angle] of ring.reverse()) {
      marks.push({ x: hub.x + x, y: hub.y + y });
      portAngles.push(angle);
    }
  }
  const first = Math.min(...right.map(([, , angle]) => angle));
  const gap = 7.25 * radians;
  portAngles.push(Math.max(a, -Math.PI - first + gap), Math.min(b, first - gap));
  return { hub, marks, headlineSlots, portAngles, compact, outer: 14, depth: Math.max(...right.map(([, y]) => y)),
    ranges: [[64, 80], [48, 60]].map(([lo, hi]) => [lo * fit, hi * fit]) };
}

export type Diagram = ReturnType<typeof layout>;

export type Rect = { left: number; top: number; right: number; bottom: number };
export type LaneLimits = { width: number; obstacles: Rect[] };


export function baseSize(diagram: Diagram, kind: HeroApp, slot: number, cycle: number) {
  if (slot >= 20) return { size: diagram.headlineSlots[slot - 20].size, min: 0, max: Infinity };
  const [min, max] = diagram.ranges[slot < diagram.outer ? 0 : 1];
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

export function cordPath(port: Point, hubPoint: Point, hub: Point, gate?: number) {
  const control = gate === undefined ? cordControl(port, hubPoint, hub)
    : { x: hub.x, y: hub.y - 1.3 * gate };
  return `M${port.x} ${port.y} Q${control.x} ${control.y} ${hubPoint.x} ${hubPoint.y}`;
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

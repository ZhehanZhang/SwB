import { HERO_INITIAL, type HeroApp, type HeroPair } from './live';

export type Point = { x: number; y: number };
export type Spring = Point & { vx: number; vy: number };
export type Pose = Point & { size: number; headline: number };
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

const phoneFans = [
  { width: 320, ry: 559, irx: 144.129, iry: 225.818, stagger: 1.059,
    outer: [0, 4.513, 17.865, 27.547, 51.709, 66.242, 80.132], inner: [23.969, 33.103, 60.983] },
  { width: 330, ry: 519, irx: 146.994, iry: 243.154, stagger: 1.031,
    outer: [0, 4.886, 18.84, 28.368, 52.394, 66.455, 80.456], inner: [21.965, 30.259, 58.39] },
  { width: 340, ry: 488, irx: 151.483, iry: 218.637, stagger: 1.051,
    outer: [0, 5.233, 19.858, 29.256, 53.08, 66.446, 80.754], inner: [23.757, 32.628, 59.748] },
  { width: 350, ry: 463, irx: 153.214, iry: 219.411, stagger: 1.055,
    outer: [0, 5.547, 20.756, 29.99, 53.53, 66.539, 81.031], inner: [22.975, 31.79, 58.568] },
  { width: 360, ry: 445, irx: 155.596, iry: 226.375, stagger: 1.054,
    outer: [0, 5.81, 21.774, 30.905, 54.178, 66.728, 81.289], inner: [22.273, 30.877, 57.335] },
  { width: 370, ry: 432, irx: 158.479, iry: 226.987, stagger: 1.057,
    outer: [0, 6.102, 22.885, 31.924, 54.913, 66.935, 81.529], inner: [22.21, 30.781, 57.172] },
  { width: 370, ry: 432, irx: 110.791, iry: 320.576, stagger: 0.956,
    outer: [0, 10.525, 24.948, 34.605, 46.961, 59.382, 81.53], inner: [3.957, 14.968, 66.309] },
  { width: 380, ry: 397, irx: 115.763, iry: 278.949, stagger: 0.964,
    outer: [0, 11.397, 26.557, 36.096, 47.784, 59.738, 81.751], inner: [4.575, 17.32, 67.603] },
  { width: 390, ry: 356, irx: 120.661, iry: 274.502, stagger: 0.962,
    outer: [0, 12.611, 28.849, 38.365, 49.464, 60.938, 81.956], inner: [4.674, 17.65, 67.776] },
];

export const phoneFanDepth = 'calc(' + phoneFans.slice(1).reduce((sum, high, i) => {
  const low = phoneFans[i];
  if (low.width === high.width) return sum;
  const slope = (low.ry - high.ry) / (high.width - low.width);
  return sum + ` - clamp(0px, (${100 * slope}cqw - ${low.width * slope}px), ${low.ry - high.ry}px)`;
}, `${phoneFans[0].ry}px`) + ')';

type Survey = { baseline: number; headlineSlots: [Slot, Slot] };

export function layout(width: number, survey?: Survey) {
  const compact = width < 768;
  const mobileScale = clamp((width - 320) / 70);
  const wideScale = clamp((width - 768) / 342);
  const diameter = compact ? 80 : 104;
  const hub = { x: width / 2, y: (survey?.baseline ?? (compact ? 88 : 142)) + (compact ? 64 : 96) + diameter / 2, size: diameter };
  const phoneEnd = Math.max(1, phoneFans.findLastIndex(fan => fan.width <= width) + 1);
  const high = phoneFans[Math.min(phoneEnd, phoneFans.length - 1)], low = phoneFans[Math.min(phoneEnd, phoneFans.length - 1) - 1];
  const u = clamp((width - low.width) / (high.width - low.width));
  const rx = compact ? mix(126, 160.6, mobileScale) : Math.min(520, width / 2 - 43);
  const ry = compact ? mix(low.ry, high.ry, u) : 330;
  const irx = compact ? mix(low.irx, high.irx, u) : mix(213.7, 300, wideScale);
  const iry = compact ? mix(low.iry, high.iry, u) : 190;
  const outer = compact ? low.outer.map((v, i) => mix(v, high.outer[i], u))
    : [-10, ...[5.17, 22.89, 36.04, 53.9, 67.21, 83.14].map((v, i) => mix(v, [9.47, 27.92, 43.29, 57.93, 71.07, 83.77][i], wideScale))];
  const inner = compact ? low.inner.map((v, i) => mix(v, high.inner[i], u))
    : [10.67, 43.13, 73.67].map((v, i) => mix(v, [12.88, 46.70, 74.73][i], wideScale));
  const arc = (angles: number[], xRadius: number, yRadius: number, stagger = 1) => {
    const half = angles.map((angle, i) => ({
      x: xRadius * Math.cos(angle * radians) * (i === 1 ? stagger : 1),
      y: yRadius * Math.sin(angle * radians) * (i === 1 ? stagger : 1),
    }));
    return [...half.map(({ x, y }) => ({ x: hub.x - x, y: hub.y + y })),
      ...half.reverse().map(({ x, y }) => ({ x: hub.x + x, y: hub.y + y }))];
  };
  const marks = [...arc(outer, rx, ry), ...arc(inner, irx, iry, compact ? mix(low.stagger, high.stagger, u) : 1)];
  const headlineSize = compact ? 44 : 84;
  const headlineSlots = survey?.headlineSlots ?? ([-1, 1] as const).map(side => ({
    x: hub.x + side * (compact ? 125 : 220), y: hub.y - diameter / 2 - (compact ? 80 : 120), size: headlineSize,
  }));
  const innerMin = compact ? mix(28, 30, mobileScale) : 34;
  const innerMax = compact ? innerMin + 6 : 44;
  const outerMin = compact ? innerMax + 4 : 44;
  return { hub, marks, headlineSlots, compact,
    ranges: [[outerMin, compact ? outerMin + 6 : 58], [innerMin, innerMax]] };
}

export type Diagram = ReturnType<typeof layout>;

export type Rect = { left: number; top: number; right: number; bottom: number };
export type LaneLimits = { width: number; obstacles: Rect[] };

export function exchangeLanes(fan: Slot, headline: Slot, hub: Slot, limits: LaneLimits) {
  const dx = headline.x - fan.x, dy = headline.y - fan.y;
  const length = Math.hypot(dx, dy) || 1;
  const normal = { x: -dy / length, y: dx / length };
  const side = ((fan.x + headline.x) / 2 < hub.x ? -1 : 1) * (normal.x >= 0 ? 1 : -1);
  const amplitude = Math.max(fan.size + 8, headline.size + 8, .22 * length);
  const preferred = { x: side * amplitude * normal.x, y: side * amplitude * normal.y };
  const samples = Array.from({ length: 129 }, (_, i) => {
    const t = i / 128;
    return { x: mix(fan.x, headline.x, t), y: mix(fan.y, headline.y, t),
      radius: mix(fan.size / 2 + 3.2, headline.size / 2, t), weight: 4 * t * (1 - t) };
  });
  let minX = -Infinity, maxX = Infinity;
  for (const sample of samples.slice(1, -1)) {
    minX = Math.max(minX, (8 + sample.radius - sample.x) / sample.weight);
    maxX = Math.min(maxX, (limits.width - 8 - sample.radius - sample.x) / sample.weight);
  }
  const candidates: Point[] = [];
  const allowed = (v: Point) => {
    for (const s of samples) {
      const x = s.x + v.x * s.weight, y = s.y + v.y * s.weight;
      if (y - s.radius < 8 || Math.hypot(x - hub.x, y - hub.y) < hub.size / 2 + 19.4) return false;
      for (const r of limits.obstacles) {
        const tx = Math.max(r.left - x, 0, x - r.right);
        const ty = Math.max(r.top - y, 0, y - r.bottom);
        if (tx * tx + ty * ty < (s.radius + 8.8) ** 2) return false;
      }
    }
    return true;
  };
  const add = (x: number, y: number) => {
    const v = { x: clamp(x, minX, maxX), y };
    if (allowed(v)) candidates.push(v);
  };
  const separation = (incoming: Point, outgoing: Point) => samples.every((s, i) => {
    const other = samples[samples.length - 1 - i];
    return Math.hypot(s.x - other.x + (incoming.x - outgoing.x) * s.weight,
      s.y - other.y + (incoming.y - outgoing.y) * s.weight) >= s.radius + other.radius + 1;
  });
  const flip = { x: -preferred.x, y: -preferred.y };
  const inwardFirst = samples.every(s => Math.hypot(s.x + flip.x * s.weight - hub.x,
    s.y + flip.y * s.weight - hub.y) >= hub.size / 2 + 16);
  const ideal = inwardFirst ? preferred : flip;
  const best = () => {
    const choices = (sign: number) => candidates.map(v => ({ v, cost: (v.x - sign * ideal.x) ** 2 + (v.y - sign * ideal.y) ** 2 }))
      .sort((a, b) => a.cost - b.cost);
    const arrivals = choices(1), departures = choices(-1);
    let bestCost = Infinity, result;
    for (const a of arrivals) {
      if (a.cost >= bestCost) break;
      for (const b of departures) {
        if (a.cost + b.cost >= bestCost) break;
        if (!separation(a.v, b.v)) continue;
        result = { outward: a.v, inward: b.v };
        bestCost = a.cost + b.cost;
        break;
      }
    }
    return result;
  };
  for (let step = -8; step <= 8; step++) add(preferred.x * step / 8, preferred.y * step / 8);
  let result = best();
  if (result) return result;
  const ceiling = Math.max(...limits.obstacles.map(r => r.top));
  for (const step of [20, 5, 1]) {
    for (let x = minX; x <= maxX; x += step) {
      let yMin = -2 * length, yMax = 2 * length;
      const excluded: [number, number][] = [];
      for (const s of samples.slice(1, -1)) {
        const cx = s.x + x * s.weight;
        yMin = Math.max(yMin, (8 + s.radius - s.y) / s.weight);
        yMax = Math.min(yMax, (ceiling - 8 - s.radius - s.y) / s.weight);
        const exclude = (distanceX: number, radius: number, top: number, bottom: number) => {
          if (distanceX >= radius) return;
          const extra = Math.sqrt(radius * radius - distanceX * distanceX);
          excluded.push([(top - extra - s.y) / s.weight, (bottom + extra - s.y) / s.weight]);
        };
        exclude(Math.abs(cx - hub.x), hub.size / 2 + 19.4, hub.y, hub.y);
        for (const r of limits.obstacles) exclude(Math.max(r.left - cx, 0, cx - r.right), s.radius + 8.8, r.top, r.bottom);
      }
      const keep = (lo: number, hi: number) => {
        if (hi - lo < .02) return;
        for (const y of [lo + .01, hi - .01, clamp(ideal.y, lo, hi), clamp(-ideal.y, lo, hi), (lo + hi) / 2]) candidates.push({ x, y });
      };
      excluded.sort((a, b) => a[0] - b[0]);
      for (const [lo, hi] of excluded) {
        if (yMin >= yMax) break;
        keep(yMin, Math.min(lo, yMax));
        yMin = Math.max(yMin, hi);
      }
      keep(yMin, yMax);
    }
    result = best();
    if (result) return result;
  }
  return { outward: preferred, inward: flip };
}

export function baseSize(diagram: Diagram, kind: HeroApp, slot: number, cycle: number) {
  if (slot >= 20) return { size: diagram.headlineSlots[slot - 20].size, min: 0, max: Infinity };
  const [min, max] = diagram.ranges[slot < 14 ? 0 : 1];
  const band = (max - min - 4.2) / 2;
  const lo = slot % 2 ? max - band : min;
  const hi = lo + band;
  return { size: mix(lo, hi, hash(kind, cycle)), min: lo, max: hi };
}

export function cordPath(port: Point & { exit: Point }, hubPoint: Point, hubCenter: Point) {
  const dx = hubPoint.x - port.x, dy = hubPoint.y - port.y;
  const projected = .42 * (dx * port.exit.x + dy * port.exit.y);
  const radial = .35 * Math.hypot(dx, dy) / (Math.hypot(hubPoint.x - hubCenter.x, hubPoint.y - hubCenter.y) || 1);
  return `M${port.x} ${port.y} C${port.x + projected * port.exit.x} ${port.y + projected * port.exit.y} ${hubPoint.x + (hubPoint.x - hubCenter.x) * radial} ${hubPoint.y + (hubPoint.y - hubCenter.y) * radial} ${hubPoint.x} ${hubPoint.y}`;
}

export function terminals(mark: Pose, hub: Slot) {
  const dx = hub.x - mark.x, dy = hub.y - mark.y;
  const angle = Math.atan2(dy, dx);
  const up = -Math.PI / 2;
  const turn = (up - angle + 3 * Math.PI) % (2 * Math.PI) - Math.PI;
  const bend = angle + clamp(turn, -18 * radians, 18 * radians);
  function towardDown(theta: number) {
    const delta = (Math.PI / 2 - theta + 3 * Math.PI) % (2 * Math.PI) - Math.PI;
    return theta + delta * mark.headline;
  }
  const bearing = towardDown(angle);
  const exit = towardDown(bend);
  const port = { x: mark.x + .5 * mark.size * Math.cos(bearing), y: mark.y + .5 * mark.size * Math.sin(bearing),
    exit: { x: Math.cos(exit), y: Math.sin(exit) } };
  const radius = .5 * hub.size / (Math.hypot(port.x - hub.x, port.y - hub.y) || 1);
  return { port, hubPoint: { x: hub.x + (port.x - hub.x) * radius, y: hub.y + (port.y - hub.y) * radius } };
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

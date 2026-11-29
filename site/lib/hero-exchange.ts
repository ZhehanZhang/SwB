import { clamp, mix, type LaneLimits, type Point, type Slot } from './hero-diagram';

export type FlightPose = Slot & { angle: number; headline: number; exitAngle?: number };
export type Flight = { index: number; start: FlightPose; end: FlightPose };
export type Track = Flight & { bow: Point; rim?: number[]; exitBias?: number; flyover?: boolean };
export type FlightJob = { moves: Flight[]; fixed: FlightPose[]; hub: Slot; limits: LaneLimits; budget?: number };
const divisions = 256;

export function springAt(ms: number, v0 = 0, stiffness = 190, damping = 25) {
  if (ms <= 0) return { u: 0, rate: v0 };
  const t = ms / 1000, omega = Math.sqrt(stiffness), zeta = damping / (2 * omega), damped = omega * Math.sqrt(1 - zeta * zeta);
  const decay = Math.exp(-zeta * omega * t), b = (zeta * omega - v0) / damped, cos = Math.cos(damped * t), sin = Math.sin(damped * t);
  return {
    u: 1 - decay * (cos + b * sin),
    rate: decay * (zeta * omega * (cos + b * sin) + damped * (sin - b * cos)),
  };
}

export const EXCHANGE_TICK_MS = 2;
const settledAfter = (distance: number, speed: number) => {
  let settled = 0;
  for (let ms = 1; ms < 4000; ms++) {
    const { u, rate } = springAt(ms);
    if (Math.abs(1 - u) >= distance || Math.abs(rate) >= speed) settled = ms;
  }
  return settled + 1;
};
export const EXCHANGE_SETTLE_MS = settledAfter(.001, .01);
export const EXCHANGE_PACKET_MS = settledAfter(.01, .02);

export const exchangeProgress = (ms: number) => springAt(ms).u;
const overshoot = Math.max(...Array.from({ length: EXCHANGE_SETTLE_MS }, (_, ms) => springAt(ms).u)) - 1;
const tailGap = 7.95;
const tail = Array.from({ length: 6 }, (_, i) => 1 + overshoot * (i + 1) / 6);

const pulsePeak = Math.max(...Array.from({ length: 400 }, (_, ms) => springAt(ms, 0, 400, 18).rate));
export const hubPulseAt = (ms: number) => ms <= 0 ? 0 : springAt(ms, 0, 400, 18).rate / pulsePeak;

function diameter({ start, end }: Flight, u: number) {
  const p = clamp(u);
  return mix(start.size, end.size, end.size >= start.size ? p ** 3 : 1 - (1-p) ** 3);
}

export function flightAt(track: Track, u: number): FlightPose {
  const { start, end, bow } = track;
  const weight = 4 * u * (1 - u);
  const p = clamp(u);
  const delta = end.angle - start.angle;
  const exitTurn = (end.exitAngle ?? 0) - (start.exitAngle ?? 0);
  const bias = track.exitBias ?? 0;
  const rotation = bias < 0 ? p ** (1 - bias) : bias > 0 ? 1 - (1 - p) ** (1 + bias) : p;
  const index = p * ((track.rim?.length ?? 1) - 1), lo = Math.floor(index), hi = Math.ceil(index);
  return { x: mix(start.x, end.x, u) + bow.x * weight, y: mix(start.y, end.y, u) + bow.y * weight,
    size: diameter(track, p), headline: mix(start.headline, end.headline, u),
    exitAngle: start.exitAngle === undefined ? undefined : start.exitAngle +
      Math.atan2(Math.sin(exitTurn), Math.cos(exitTurn)) * rotation,
    angle: track.rim ? mix(track.rim[lo], track.rim[hi], index - lo) : start.angle + Math.atan2(Math.sin(delta), Math.cos(delta)) * p };
}

function lane(move: Flight, hub: Slot, limits: LaneLimits, peers: Track[], step: number, bias: number, preferred?: Point): Point | null {
  const { start, end } = move;
  const dx = end.x - start.x, dy = end.y - start.y;
  const length = Math.hypot(dx, dy) || 1;
  const out = (start.x + end.x) / 2 < hub.x ? -1 : 1;
  const direction = end.headline >= start.headline ? out : -out;
  const amplitude = Math.max(start.size + 8, end.size + 8, .22 * length);
  const bx = Math.abs(dy / length) * amplitude * direction;
  const by = dx / length * amplitude * (dy > 0 ? -direction : direction);
  const ceiling = limits.obstacles.at(-1)?.top ?? Math.max(start.y, end.y) + length;
  let xMin = -length, xMax = length;
  const samples = Array.from({ length: divisions - 1 }, (_, i) => {
    const u = (i + 1) / divisions, w = 4 * u * (1 - u), x = mix(start.x, end.x, u), y = mix(start.y, end.y, u);
    const r = diameter(move, u) / 2;
    xMin = Math.max(xMin, (r + 8.1 - x) / w);
    xMax = Math.min(xMax, (limits.width - r - 8.1 - x) / w);
    return { w, x, y, r, peers: peers.map(track => flightAt(track, u)) };
  });
  for (const u of tail) {
    const w = 4 * u * (1 - u), x = mix(start.x, end.x, u), r = end.size / 2;
    xMax = Math.min(xMax, (r + tailGap - x) / w);
    xMin = Math.max(xMin, (limits.width - r - tailGap - x) / w);
  }
  if (xMin > xMax) return null;
  const wantX = preferred?.x ?? (bias === 1 ? -bx : bx);
  const wantY = preferred?.y ?? (bias === 1 ? -by : by + (bias >= 2 ? (bias === 2 ? -1 : 1) * length / 3 : 0));
  const xs = new Set([clamp(wantX, xMin, xMax),clamp(bx, xMin, xMax),clamp(-bx, xMin, xMax),clamp(0, xMin, xMax),xMin,xMax]);
  for (let x = xMin + step / 2; x < xMax; x += step) xs.add(x);
  let best: Point | null = null, cost = Infinity;
  for (const x of [...xs].sort((a, b) => Math.abs(a - wantX) - Math.abs(b - wantX))) {
    const xCost = (x - wantX) ** 2;
    if (xCost >= cost) break;
    let lo = -2 * length, hi = 2 * length;
    const excluded: [number, number][] = [];
    for (const u of tail) {
      const w = 4 * u * (1 - u), y = mix(start.y, end.y, u), r = end.size / 2;
      hi = Math.min(hi, (r + tailGap - y) / w);
      lo = Math.max(lo, (ceiling - r - tailGap - y) / w);
    }
    for (const s of samples) {
      const cx = s.x + s.w * x;
      lo = Math.max(lo, (s.r + 8.1 - s.y) / s.w);
      hi = Math.min(hi, (ceiling - s.r - 8.1 - s.y) / s.w);
      if (lo > hi) break;
      const exclude = (gap: number, radius: number, top: number, bottom = top) => {
        if (gap >= radius) return;
        const height = Math.sqrt(radius * radius - gap * gap);
        const a = (top - height - s.y) / s.w, b = (bottom + height - s.y) / s.w;
        if (a <= hi && b >= lo) excluded.push([a, b]);
      };
      if (start.headline) exclude(Math.abs(cx - hub.x), hub.size / 2 + 16.6, hub.y);
      for (const r of limits.obstacles) exclude(Math.max(r.left - cx, 0, cx - r.right), s.r + 8.5, r.top, r.bottom);
      for (const p of s.peers) exclude(Math.abs(cx - p.x), s.r + p.size / 2 + .7, p.y);
    }
    const consider = (a: number, b: number) => {
      if (a > b) return;
      const y = clamp(wantY, a, b), c = xCost + (y - wantY) ** 2;
      if (c < cost) { cost = c; best = { x, y }; }
    };
    excluded.sort((a, b) => a[0] - b[0]);
    for (const [a,b] of excluded) {
      if (lo > hi) break;
      consider(lo, Math.min(hi, a));
      lo = Math.max(lo, b);
    }
    consider(lo, hi);
  }
  return best;
}

export function planExchange(moves: Flight[], hub: Slot, limits: LaneLimits,
  conflicts?: (tracks: Map<number, Track>) => number[]): Map<number, Track> | null {
  if (!moves.length) return new Map();
  const tried = new Set<string>();
  let alternatives = 0;
  const check = (tracks: Map<number, Track>) => {
    const key = moves.map(({ index }) => {
      const { bow, exitBias } = tracks.get(index)!;
      return [bow.x.toFixed(2), bow.y.toFixed(2), exitBias ?? 0].join(',');
    }).join('/');
    if (tried.has(key)) return null;
    tried.add(key);
    return conflicts!(tracks);
  };
  const refine = (tracks: Map<number, Track>, hits: number[]): boolean => {
    const improves = () => {
      const next = check(tracks);
      return next !== null && (next.length === 0 || next.length < hits.length && refine(tracks, next));
    };
    for (const i of hits) {
      const track = tracks.get(i)!;
      for (const exitBias of [-1, 1, -2, 2, -4, 4]) {
        tracks.set(i, { ...track, exitBias });
        if (improves()) return true;
      }
      tracks.set(i, track);
      const peers = [...tracks.values()].filter((peer) => peer.index !== i);
      for (const radius of [6, 16, 36]) for (let direction = 0; direction < 8; direction++) {
        const theta = Math.PI * direction / 4;
        const preferred = { x: track.bow.x + radius * Math.cos(theta), y: track.bow.y + radius * Math.sin(theta) };
        const bow = lane(track, hub, limits, peers, 12, 0, preferred);
        if (!bow) continue;
        tracks.set(i, { ...track, bow });
        if (improves()) return true;
      }
      tracks.set(i, track);
    }
    return false;
  };
  const clear = (tracks: Map<number, Track>) => {
    if (!conflicts) return true;
    const hits = check(tracks);
    return hits !== null && (hits.length === 0 || ++alternatives <= 4 && refine(tracks, hits));
  };
  const ordered = [...moves].sort((a, b) => {
    const margin = (m: Flight) => Math.min(m.start.x, m.end.x, limits.width - m.start.x, limits.width - m.end.x);
    return margin(a) - margin(b) || b.end.headline - a.end.headline;
  });
  function fitTogether(seed: number) {
    const count = ordered.length, n = count * 2;
    const xs = ordered.flatMap((m, i) => {
      const v = lane(m, hub, limits, [], 12, 0) ?? { x: 0, y: 0 };
      const span = Math.hypot(m.start.x - m.end.x, m.start.y - m.end.y);
      if (seed === 0) return [v.x, v.y];
      if (seed < 3) return [v.x * .3, span * .32 * Math.sign(m.end.x - m.start.x) * (seed === 1 ? 1 : -1)];
      return [v.x + span * .42 * Math.sin((seed + .7) * (i + 3) * 7.1), v.y + span * .42 * Math.cos((seed + .33) * (i + 1) * 5.3)];
    });
    const samples = [...Array.from({length: divisions - 1}, (_, k) => (k + 1) / divisions), ...tail].map((u) => {
      return { w: 4 * u * (1 - u), base: ordered.map(m => [mix(m.start.x, m.end.x, u),
        mix(m.start.y, m.end.y, u), diameter(m, u) / 2]) };
    });
    function error(v: number[]) {
      const gradient = Array(n).fill(0) as number[];
      let loss = 0, worst = 0;
      for (const { w, base } of samples) {
        for (let i = 0; i < count; i++) {
          const idx = i * 2, x = base[i][0] + w * v[idx], y = base[i][1] + w * v[idx + 1], r = base[i][2], margin = r + 8.25;
          const add = (gap: number, nx: number, ny: number, other = -1) => {
            if (gap >= 0) return;
            worst = Math.max(worst, -gap);
            loss += gap * gap;
            const gx = 2 * gap * w * nx, gy = 2 * gap * w * ny;
            gradient[idx] += gx; gradient[idx + 1] += gy;
            if (other >= 0) { gradient[other] -= gx; gradient[other + 1] -= gy; }
          };
          const circle = (dx: number, dy: number, radius: number, other = -1) => {
            if (Math.abs(dx) >= radius || Math.abs(dy) >= radius) return;
            const d = Math.hypot(dx, dy);
            add(d - radius, d ? dx / d : 1, d ? dy / d : 0, other);
          };
          add(x - margin, 1, 0); add(limits.width - x - margin, -1, 0);
          add(y - margin, 0, 1); add((limits.obstacles.at(-1)?.top ?? Infinity) - y - margin, 0, -1);
          if (ordered[i].start.headline) circle(x - hub.x, y - hub.y, hub.size / 2 + 16.6);
          for (const b of limits.obstacles) {
            const dx = x - clamp(x, b.left, b.right), dy = y - clamp(y, b.top, b.bottom);
            if (dx || dy) circle(dx, dy, margin + .6);
            else {
              const gaps = [b.left - x, x - b.right, b.top - y, y - b.bottom];
              const edge = gaps.indexOf(Math.max(...gaps));
              add(gaps[edge] - margin - .6, edge === 0 ? -1 : +(edge === 1), edge === 2 ? -1 : +(edge === 3));
            }
          }
          for (let j = 0; j < i; j++) circle(x - base[j][0] - w * v[2*j], y - base[j][1] - w * v[2*j+1], r + base[j][2] + .9, 2*j);
        }
      }
      return { loss, worst, gradient };
    }
    const dot = (a: number[], b: number[]) => a.reduce((s, v, i) => s + v*b[i], 0);
    let v = xs, h = Array.from({length:n}, (_, i) => Array.from({length:n}, (_, j): number => i === j ? .2 : 0)), state = error(v);
    for (let iter = 0; iter < 100; iter++) {
      if (state.worst < .04) return new Map(ordered.map((m, i) => [m.index, { ...m, bow: { x: v[2*i], y: v[2*i+1] } }]));
      const direction = h.map(row => -dot(row, state.gradient));
      let scale = 1, next = v.map((x, i) => x + direction[i]), result = error(next);
      while (result.loss >= state.loss && scale > .001) {
        scale /= 2; next = v.map((x, i) => x + scale * direction[i]); result = error(next);
      }
      if (state.loss - result.loss < 1e-8) break;
      const s = next.map((x,i) => x-v[i]), y = result.gradient.map((x,i) => x-state.gradient[i]), sy = dot(s,y);
      if (sy > 1e-10) {
        const hy = h.map(row => dot(row,y)), factor = (1 + dot(y,hy)/sy)/sy;
        h = h.map((row,i) => row.map((x,j) => x + factor*s[i]*s[j] - (s[i]*hy[j]+hy[i]*s[j])/sy));
      }
      v = next; state = result;
    }
    return null;
  }
  for (const step of [12, 3, 1]) {
    for (let attempt = 0; attempt < 8 * moves.length; attempt++) {
      const tracks = new Map<number, Track>();
      for (let k = 0; k < ordered.length; k++) {
        const index = attempt % ordered.length, reverse = Math.floor(attempt / ordered.length) % 2;
        const move = ordered[(index + (reverse ? ordered.length - k : k)) % ordered.length];
        const bias = Math.floor(attempt / (2 * moves.length));
        const bow = lane(move, hub, limits, [...tracks.values()], step, k === 0 || bias >= 2 && k === 1 ? bias : 0);
        if (!bow) break;
        tracks.set(move.index, { ...move, bow });
      }
      if (tracks.size === moves.length && clear(tracks)) return tracks;
      if (attempt === 0 && step === 12) {
        for (let seed = 0; seed < 10; seed++) {
          const fit = fitTogether(seed);
          if (fit && clear(fit)) return fit;
        }
      }
    }
  }
  return null;
}

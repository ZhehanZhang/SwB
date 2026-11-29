import { cordControl, SPOKE_GAP, terminals, type Point, type Slot } from './hero-diagram';
import { EXCHANGE_SETTLE_MS, EXCHANGE_TICK_MS, exchangeProgress, flightAt, planExchange, type FlightJob, type FlightPose, type Track } from './hero-exchange';

const turn = 2 * Math.PI;
const steps = 48;
const eps = .04;
const spokeSpacing = SPOKE_GAP;
const normalize = (a: number) => (a % turn + turn) % turn;
const signed = (a: number) => normalize(a + Math.PI) - Math.PI;
const between = (a: Point, b: Point, t: number) => ({ x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t });
const bearing = (a: Point, hub: Point) => Math.atan2(a.y - hub.y, a.x - hub.x);

type Segment = ReturnType<typeof segment>;
function segment(a: Point, b: Point) {
  return { a, b, left: Math.min(a.x, b.x), right: Math.max(a.x, b.x), top: Math.min(a.y, b.y), bottom: Math.max(a.y, b.y) };
}

function orient(a: Point, b: Point, p: Point) {
  return (b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x);
}

function pointDistanceSquared(p: Point, { a, b }: Segment) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy || 1)));
  return (p.x - a.x - t * dx) ** 2 + (p.y - a.y - t * dy) ** 2;
}

function gap(one: Segment[], two: Segment[], limit: number) {
  let squared = limit * limit;
  for (const a of one) for (const b of two) {
    const x = Math.max(a.left - b.right, b.left - a.right, 0);
    const y = Math.max(a.top - b.bottom, b.top - a.bottom, 0);
    if (x * x + y * y >= squared) continue;
    if (!x && !y && orient(a.a, a.b, b.a) * orient(a.a, a.b, b.b) <= 0 &&
        orient(b.a, b.b, a.a) * orient(b.a, b.b, a.b) <= 0) return 0;
    squared = Math.min(squared, pointDistanceSquared(a.a, b), pointDistanceSquared(a.b, b), pointDistanceSquared(b.a, a), pointDistanceSquared(b.b, a));
  }
  return Math.sqrt(squared);
}

function trimOutside(line: Segment, hub: Slot) {
  const x = line.a.x - hub.x, y = line.a.y - hub.y, dx = line.b.x - line.a.x, dy = line.b.y - line.a.y;
  const a = dx * dx + dy * dy, b = x * dx + y * dy, c = x * x + y * y - (hub.size / 2 + 30) ** 2;
  const disc = b * b - a * c;
  const end = a + 2 * b + c;
  if (c <= 0 && end <= 0) return [];
  if (c >= 0 && end >= 0 && (b >= 0 || b <= -a || disc <= 0)) return [line];
  const parts = [0, 1];
  if (disc > 0) {
    const root = Math.sqrt(disc);
    for (const t of [(-b - root) / a, (-b + root) / a]) if (t > 0 && t < 1) parts.push(t);
    parts.sort((lo, hi) => lo - hi);
  }
  const result: Segment[] = [];
  for (let i = 1; i < parts.length; i++) {
    const lo = parts[i - 1], hi = parts[i], mid = (lo + hi) / 2;
    if ((a * mid + 2 * b) * mid + c >= 0) result.push(segment(between(line.a, line.b, lo), between(line.a, line.b, hi)));
  }
  return result;
}

function makeCord(port: Point, angle: number, headline: number, hub: Slot, tolerance = eps) {
  const radius = hub.size / 2;
  const end = { x: hub.x + radius * Math.cos(angle), y: hub.y + radius * Math.sin(angle) };
  const control = cordControl(port, end, hub);
  const count = Math.max(2, Math.ceil(Math.sqrt(Math.hypot(port.x - 2 * control.x + end.x, port.y - 2 * control.y + end.y) / (4 * tolerance))));
  const all: Segment[] = [];
  let prev = port;
  for (let i = 1; i <= count; i++) {
    const t = i / count, s = 1 - t;
    const point = { x: s * s * port.x + 2 * s * t * control.x + t * t * end.x,
      y: s * s * port.y + 2 * s * t * control.y + t * t * end.y };
    all.push(segment(prev, point));
    prev = point;
  }
  const far = all.flatMap((line) => trimOutside(line, hub));
  const bounds = (lines: Segment[]) => {
    let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity;
    for (const line of lines) {
      left = Math.min(left, line.left); top = Math.min(top, line.top);
      right = Math.max(right, line.right); bottom = Math.max(bottom, line.bottom);
    }
    return { left, top, right, bottom };
  };
  return { port, angle, headline, end, all, far, bounds: bounds(all), farBounds: bounds(far), width: 1.25 + 1.25 * headline };
}

type Cord = ReturnType<typeof makeCord>;

function margin(a: Cord, b: Cord) {
  const strokes = (a.width + b.width) / 2;
  const limit = spokeSpacing + 2 * eps + strokes;
  const near = (one: Cord['bounds'], two: Cord['bounds'], radius: number) => {
    const x = Math.max(one.left - two.right, two.left - one.right, 0);
    const y = Math.max(one.top - two.bottom, two.top - one.bottom, 0);
    return x * x + y * y < radius * radius;
  };
  const distance = near(a.farBounds, b.farBounds, limit) ? gap(a.far, b.far, limit) : limit;
  const crossing = near(a.bounds, b.bounds, .08) && gap(a.all, b.all, .08) === 0;
  return { gap: distance - strokes, crossing };
}

function changesOrder(a: number[], b: number[], samples = 1) {
  const peer = (i: number) => b.length === 1 ? b[0] : b[i];
  let offset = normalize(a[0] - peer(0)), span = 0;
  for (let i = 1; i < a.length; i++) {
    offset += signed(a[i] - a[i - 1]) - signed(peer(i) - peer(i - 1));
    span = offset < -1e-5 || offset > turn + 1e-5 ? span + 1 : 0;
    if (span >= samples || span && i === a.length - 1) return true;
  }
  return false;
}

export function planFlight({ moves, fixed, hub, limits, budget = Infinity }: FlightJob) {
  const moving = new Set(moves.map(({ index }) => index));
  const anchors = fixed.map((p) => ({ bearing: bearing(p, hub), angle: p.angle })).sort((a, b) => a.bearing - b.bearing);
  const parked = fixed.flatMap((p, index) => moving.has(index) ? [] : [{
    index, angles: [bearing(p, hub)], cords: [makeCord(terminals(p, hub).port, p.angle, p.headline, hub)], rim: p.angle,
  }]);
  function remap(angle: number) {
    const next = anchors.findIndex((anchor) => anchor.bearing > angle);
    const hi = anchors[next < 0 ? 0 : next];
    const lo = anchors[next > 0 ? next - 1 : anchors.length - 1];
    const start = lo.bearing - (next === 0 ? turn : 0);
    const end = hi.bearing + (next < 0 ? turn : 0);
    return lo.angle + normalize(hi.angle - lo.angle) * (angle - start) / (end - start || 1);
  }
  function fitRim(track: Track) {
    const poses = Array.from({ length: steps + 1 }, (_, i) => flightAt(track, i / steps));
    const bearings = poses.map((p) => bearing(p, hub));
    const endpoints = poses.map((p) => terminals(p, hub).port);
    const mapped = endpoints.map((p) => remap(bearing(p, hub)));
    const rim = [track.start.angle];
    const a = signed(track.start.angle - mapped[0]), b = signed(track.end.angle - mapped[steps]);
    for (let i = 1; i <= steps; i++) {
      const target = i === steps ? track.end.angle : mapped[i] + a + signed(b - a) * i / steps;
      rim.push(rim[i - 1] + signed(target - rim[i - 1]));
    }
    const obstacles = parked.filter((peer) => !changesOrder(bearings, peer.angles));
    let lo = -Infinity, hi = Infinity;
    for (const peer of obstacles) {
      const lower = track.start.angle - normalize(track.start.angle - peer.rim);
      lo = Math.max(lo, lower + .0001);
      hi = Math.min(hi, lower + turn - .0001);
    }
    const bound = (value: number) => Math.max(lo, Math.min(hi, value));
    for (let i = 1; i < steps; i++) rim[i] = bound(rim[i]);
    const preferred = [...rim];
    const cords = rim.map((value, i) => makeCord(endpoints[i], value, poses[i].headline, hub));
    const penalty = (cord: Cord) => obstacles.reduce((cost, peer) => {
      const { crossing, gap } = margin(cord, peer.cords[0]);
      return cost + Number(crossing) * 16 + Math.max(0, 8.06 - gap) ** 2;
    }, 0);
    const nudges = [0, 1, -1, 2, -2, 4, -4, 7, -7, 11, -11, 17, -17, 25, -25, 38, -38];
    for (let pass = 0; pass < 4; pass++) for (let j = 1; j < steps; j++) {
      const i = pass % 2 ? steps - j : j;
      const nearby = (rim[i - 1] + rim[i + 1]) / 2;
      if (pass >= 2 && Math.abs(nearby - rim[i]) < Math.PI / 24) continue;
      const oldScore = penalty(cords[i]);
      if (pass < 2 && oldScore < .0001) continue;
      const travel = (value: number) => 25 * (value - preferred[i]) ** 2 + 150 * (value - nearby) ** 2;
      let best = oldScore * 120 + travel(rim[i]);
      const tryAngle = (target: number) => {
        const value = bound(target), cost = travel(value);
        if (cost >= best || value === rim[i]) return;
        const cord = makeCord(endpoints[i], value, poses[i].headline, hub);
        const score = penalty(cord) * 120 + cost;
        if (score < best) {
          best = score;
          rim[i] = value;
          cords[i] = cord;
        }
      };
      tryAngle(nearby);
      if (pass >= 2) tryAngle((nearby + rim[i]) / 2);
      else {
        for (const delta of nudges) tryAngle(preferred[i] + delta * Math.PI / 180);
        const center = rim[i];
        for (const delta of [-.75, -.5, -.25, .25, .5, .75]) tryAngle(center + delta * Math.PI / 180);
      }
    }
    return rim;
  }

  const ticks = Array.from({ length: Math.ceil(EXCHANGE_SETTLE_MS / EXCHANGE_TICK_MS) + 1 }, (_, i) => exchangeProgress(i * EXCHANGE_TICK_MS));
  ticks.push(1);
  const sustained = Math.round(36 / EXCHANGE_TICK_MS);
  const regions = (port: Point, end: Point) => {
    const radius = Math.hypot(port.x - hub.x, port.y - hub.y) - hub.size / 2;
    return [radius > 0, radius > 30, (port.x + end.x) / 2 > hub.x, port.y > end.y];
  };
  function path(track: Track) {
    const rim = fitRim(track);
    const fitted = { ...track, rim };
    const sample = (u: number) => {
      const p = flightAt(fitted, u);
      return makeCord(terminals(p, hub).port, p.angle, p.headline, hub);
    };
    const cords = ticks.map(sample), angles = ticks.map((u) => bearing(flightAt(track, u), hub));
    const events: { u: number; cord: Cord }[] = [];
    const sides = cords.map(({ port, end }) => regions(port, end));
    for (let k = 1; k < ticks.length; k++) for (const [d, from] of sides[k - 1].entries()) {
      if (from === sides[k][d]) continue;
      let lo = ticks[k - 1], hi = ticks[k];
      for (let j = 0; j < 16; j++) {
        const u = (lo + hi) / 2;
        const p = flightAt(fitted, u), { port, hubPoint } = terminals(p, hub, p.angle);
        if (regions(port, hubPoint)[d] === from) lo = u;
        else hi = u;
      }
      for (const u of [lo, hi]) events.push({ u, cord: sample(u) });
    }
    return { index: track.index, angles, cords, rim, sample, events, hits: new WeakMap<Cord[], boolean>() };
  }
  const blockedTips = new WeakMap<Track, boolean>();
  function tipBlocked(t: Track) {
    const poses = ticks.map((u) => flightAt(t, u));
    const angles = poses.map((p) => bearing(p, hub));
    const outer = poses.flatMap((p) => {
      const tip = terminals(p, hub).port;
      return Math.hypot(tip.x - hub.x, tip.y - hub.y) > hub.size / 2 + 30 ? [{ tip, width: 1.25 + 1.25 * p.headline }] : [];
    });
    return parked.some((peer) => {
      if (changesOrder(angles, peer.angles, sustained)) return false;
      const cord = peer.cords[0];
      return outer.some(({ tip, width }) => {
        const radius = spokeSpacing + (width + cord.width) / 2 - 2 * eps;
        return cord.far.some((line) => tip.x >= line.left - radius && tip.x <= line.right + radius &&
          tip.y >= line.top - radius && tip.y <= line.bottom + radius && pointDistanceSquared(tip, line) < radius * radius);
      });
    });
  }
  const paths = new WeakMap<Track, ReturnType<typeof path>>();
  const fineCords = new WeakMap<Cord, Cord>();
  const fine = (cord: Cord) => {
    let result = fineCords.get(cord);
    if (!result) {
      result = makeCord(cord.port, cord.angle, cord.headline, hub, .001);
      fineCords.set(cord, result);
    }
    return result;
  };
  const orient = (p: FlightPose) => ({ ...p, exitAngle: p.exitAngle ?? (p.headline ? Math.PI / 2 : bearing(hub, p)) });
  const oriented = moves.map((m) => ({ ...m, start: orient(m.start), end: orient(m.end) }));
  const deadline = performance.now() + budget;
  const expired = new Error('plan budget');
  let strict: Map<number, Track> | null = null;
  try { strict = planExchange(oriented, hub, limits, (tracks) => {
    if (performance.now() > deadline) throw expired;
    const obstructed = [...tracks.values()].filter((t) => {
      if (!blockedTips.has(t)) blockedTips.set(t, tipBlocked(t));
      return blockedTips.get(t);
    });
    if (obstructed.length) return obstructed.map((t) => t.index);
    const flights = [...tracks.values()].map((t) => {
      let result = paths.get(t);
      if (!result) { result = path(t); paths.set(t, result); }
      return result;
    });
    const blocked = new Set<number>();
    const conflict = (a: Cord, b: Cord) => {
      let result = margin(a, b);
      if (!result.crossing && Math.abs(result.gap - spokeSpacing) < 2 * eps - 1e-6) result = margin(fine(a), fine(b));
      return result.crossing || result.gap < spokeSpacing;
    };
    for (const [i, a] of flights.entries()) for (const b of [...parked, ...flights.slice(i + 1)]) {
      let hit = a.hits.get(b.cords);
      if (hit === undefined) {
        hit = !changesOrder(a.angles, b.angles, sustained) && (
          a.cords.some((c, k) => conflict(c, b.cords.length === 1 ? b.cords[0] : b.cords[k])) ||
          a.events.some(({ u, cord }) => conflict(cord, 'sample' in b ? b.sample(u) : b.cords[0])) ||
          'events' in b && b.events.some(({ u, cord }) => conflict(a.sample(u), cord)));
        a.hits.set(b.cords, hit);
      }
      if (hit) {
        blocked.add(a.index);
        if (moving.has(b.index)) blocked.add(b.index);
      }
    }
    if (!blocked.size) for (const t of tracks.values()) t.rim = paths.get(t)!.rim;
    return [...blocked];
  }); } catch (error) { if (error !== expired) throw error; }
  return strict ?? flyover({ moves: oriented, fixed, hub, limits });
}

export function flyover({ moves, hub, limits }: FlightJob) {
  const orient = (p: FlightPose) => ({ ...p, exitAngle: p.exitAngle ?? (p.headline ? Math.PI / 2 : bearing(hub, p)) });
  const plan = planExchange(moves.map((m) => ({ ...m, start: orient(m.start), end: orient(m.end) })), hub, limits);
  plan?.forEach((track) => { track.flyover = true; });
  return plan;
}

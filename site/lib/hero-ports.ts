import { cordControl, terminals, type Point, type Slot } from './hero-diagram';
import { flightAt, type FlightPose, type Track } from './hero-exchange';

const turn = 2 * Math.PI;
const steps = 48;
const eps = .04;
const spokeSpacing = 8;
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

function pointDistance(p: Point, { a, b }: Segment) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy || 1)));
  return Math.hypot(p.x - a.x - t * dx, p.y - a.y - t * dy);
}

function gap(one: Segment[], two: Segment[], limit: number) {
  let distance = limit;
  for (const a of one) for (const b of two) {
    const x = Math.max(a.left - b.right, b.left - a.right, 0);
    const y = Math.max(a.top - b.bottom, b.top - a.bottom, 0);
    if (x * x + y * y >= distance * distance) continue;
    if (!x && !y && orient(a.a, a.b, b.a) * orient(a.a, a.b, b.b) <= 0 &&
        orient(b.a, b.b, a.a) * orient(b.a, b.b, a.b) <= 0) return 0;
    distance = Math.min(distance, pointDistance(a.a, b), pointDistance(a.b, b), pointDistance(b.a, a), pointDistance(b.b, a));
  }
  return distance;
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

function makeCord(port: Point, angle: number, headline: number, hub: Slot) {
  const radius = hub.size / 2;
  const end = { x: hub.x + radius * Math.cos(angle), y: hub.y + radius * Math.sin(angle) };
  const control = cordControl(port, end, hub);
  const count = Math.max(2, Math.ceil(Math.sqrt(Math.hypot(port.x - 2 * control.x + end.x, port.y - 2 * control.y + end.y) / (4 * eps))));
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
  return { port, control, end, all, far, bounds: bounds(all), farBounds: bounds(far), width: 1.25 + 1.25 * headline };
}

type Cord = ReturnType<typeof makeCord>;
type LocalPass = { angle: number; strength: number; side: number };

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

function changesOrder(a: number[], b: number[]) {
  let relative = normalize(a[0] - b[0]);
  for (let i = 1; i < a.length; i++) {
    relative += signed(a[i] - a[i - 1]) - signed(b[i] - b[i - 1]);
    if (relative < -1e-5 || relative > turn + 1e-5) return true;
  }
  return false;
}

function sectorAt(cord: Cord, radius: number, hub: Slot) {
  if (radius < hub.size / 2 || radius > Math.hypot(cord.port.x - hub.x, cord.port.y - hub.y)) return undefined;
  const radiusSquared = radius * radius;
  let lo = 0, hi = 1;
  for (let i = 0; i < 18; i++) {
    const t = (lo + hi) / 2, s = 1 - t;
    const x = s * s * cord.port.x + 2 * s * t * cord.control.x + t * t * cord.end.x - hub.x;
    const y = s * s * cord.port.y + 2 * s * t * cord.control.y + t * t * cord.end.y - hub.y;
    if (x * x + y * y > radiusSquared) lo = t;
    else hi = t;
  }
  const t = (lo + hi) / 2, s = 1 - t;
  return Math.atan2(s * s * cord.port.y + 2 * s * t * cord.control.y + t * t * cord.end.y - hub.y,
    s * s * cord.port.x + 2 * s * t * cord.control.x + t * t * cord.end.x - hub.x);
}

function localPasses(cord: Cord, rim: number, endpoints: Point[], poses: FlightPose[], hub: Slot) {
  const near = endpoints.map((p, i) => {
    const radius = Math.hypot(p.x - hub.x, p.y - hub.y);
    const sector = sectorAt(cord, radius, hub);
    if (sector === undefined) return null;
    const offset = signed(bearing(p, hub) - sector);
    const distance = 2 * radius * Math.abs(Math.sin(offset / 2));
    if (distance >= 18) return null;
    const paint = 2.5 + 1.5 * poses[i].headline + cord.width / 2;
    const strokeRadii = (cord.width + 1.25 + 1.25 * poses[i].headline) / 2;
    const tipClearance = radius >= hub.size / 2 + 30
      ? Math.min(...cord.far.map((line) => pointDistance(p, line))) - strokeRadii
      : Infinity;
    return { offset, radius, distance, paint, tipClearance };
  });
  const passes = new Map<number, LocalPass>();
  for (let start = 1; start < steps; start++) {
    if (!near[start]) continue;
    let end = start + 1;
    while (end < steps && near[end]) end++;
    const contact = near.slice(start, end).filter((sample) => sample !== null);
    const approach = Math.sign(contact[0].offset) || 1;
    const obstructed = contact.some(({ tipClearance }) => tipClearance < spokeSpacing - eps);
    if (obstructed || contact.some(({ offset, distance, paint }) => Math.sign(offset) !== approach || distance < paint)) {
      for (let i = start; i < end; i++) {
        const sample = near[i]!;
        const dotSide = approach * sample.offset - 2 * Math.asin(Math.min(1, sample.paint / (2 * sample.radius)));
        const clearanceSide = (sample.tipClearance - spokeSpacing) / sample.radius;
        const offset = approach * (obstructed ? Math.min(dotSide, clearanceSide) : dotSide);
        const t = Math.min(1, Math.max((18 - sample.distance) / 14,
          obstructed ? (2 * spokeSpacing - sample.tipClearance) / spokeSpacing : 0));
        passes.set(i, { angle: rim + offset, side: Math.sign(offset), strength: t * t * (3 - 2 * t) });
      }
    }
    start = end - 1;
  }
  return passes;
}

export function planPorts(tracks: ReadonlyMap<number, Track>, fixedPoses: readonly FlightPose[], hub: Slot) {
  const fixed = fixedPoses.flatMap((pose, index) => tracks.has(index) ? [] : [{
    index, pose, cord: makeCord(terminals(pose, hub).port, pose.angle, pose.headline, hub),
  }]);
  const anchors = [...fixed.map(({ pose }) => pose), ...[...tracks.values()].map(({ start }) => start)]
    .map((pose) => ({ bearing: bearing(pose, hub), angle: pose.angle })).sort((a, b) => a.bearing - b.bearing);
  function remap(angle: number) {
    const next = anchors.findIndex((anchor) => anchor.bearing > angle);
    const hi = anchors[next < 0 ? 0 : next];
    const lo = anchors[next > 0 ? next - 1 : anchors.length - 1];
    const start = lo.bearing - (next === 0 ? turn : 0);
    const end = hi.bearing + (next < 0 ? turn : 0);
    return lo.angle + normalize(hi.angle - lo.angle) * (angle - start) / (end - start || 1);
  }
  const moves = [...tracks].map(([index, track]) => {
    const poses = Array.from({ length: steps + 1 }, (_, i) => flightAt(track, i / steps));
    const bearings = poses.map((point) => bearing(point, hub));
    const endpoints = poses.map((pose) => terminals(pose, hub).port);
    const portBearings = endpoints.map((point) => bearing(point, hub));
    const mapped = portBearings.map(remap);
    const angle = [track.start.angle];
    const a = signed(track.start.angle - mapped[0]), b = signed(track.end.angle - mapped[steps]);
    for (let i = 1; i <= steps; i++) {
      const preferred = i === steps ? track.end.angle : mapped[i] + a + signed(b - a) * i / steps;
      angle.push(angle[i - 1] + signed(preferred - angle[i - 1]));
    }
    const obstacles = fixed.filter(({ pose }) => {
      const anchor = poses.map(() => bearing(pose, hub));
      return !changesOrder(bearings, anchor) && !changesOrder(portBearings, anchor);
    }).map((peer) => ({ ...peer, passes: localPasses(peer.cord, peer.pose.angle, endpoints, poses, hub) }));
    const limits = obstacles.filter(({ passes }) => !passes.size).reduce(([lo, hi], { pose }) => {
      const down = track.start.angle - normalize(track.start.angle - pose.angle);
      return [Math.max(lo, down), Math.min(hi, down + turn)];
    }, [-Infinity, Infinity]);
    for (let i = 1; i < steps; i++) {
      let chosen: LocalPass | undefined;
      for (const { passes } of obstacles) {
        const pass = passes.get(i);
        if (pass && (!chosen || pass.strength > chosen.strength)) chosen = pass;
      }
      if (chosen) {
        angle[i] += signed(chosen.angle - angle[i]) * chosen.strength;
        angle[i] = Math.max(limits[0] + .0001, Math.min(limits[1] - .0001, angle[i]));
      }
    }
    return { index, poses, endpoints, bearings, portBearings, angle, preferred: [...angle], obstacles, limits,
      cords: angle.map((value, i) => makeCord(endpoints[i], value, poses[i].headline, hub)) };
  });
  const pairs = moves.map((a) => moves.filter((b) => a !== b && !changesOrder(a.bearings, b.bearings) &&
    !changesOrder(a.portBearings, b.portBearings)));
  const nudges = [0, 1, -1, 2, -2, 4, -4, 7, -7, 11, -11, 17, -17, 25, -25, 38, -38];
  const penalty = (a: Cord, obstacles: Cord[]) => {
    let cost = 0;
    for (const b of obstacles) {
      const result = margin(a, b);
      cost += Number(result.crossing) * 16 + Math.max(0, 8.06 - result.gap) ** 2;
    }
    return cost;
  };
  for (let pass = 0; pass < 4; pass++) for (const [index, move] of moves.entries()) {
    for (let j = 1; j < steps; j++) {
      const i = pass % 2 ? steps - j : j;
      const nearby = (move.angle[i - 1] + move.angle[i + 1]) / 2;
      if (pass >= 2 && Math.abs(nearby - move.angle[i]) < Math.PI / 24) continue;
      const parked = move.obstacles.filter((peer) => !peer.passes.has(i)).map(({ cord }) => cord);
      const obstacles = [...parked, ...pairs[index].map((peer) => peer.cords[i])];
      const oldScore = penalty(move.cords[i], obstacles);
      if (pass < 2 && oldScore < .0001) continue;
      let [lo, hi] = move.limits;
      for (const peer of move.obstacles) {
        const cross = peer.passes.get(i);
        if (!cross || cross.strength < .85) continue;
        const rim = move.angle[i] + signed(peer.pose.angle - move.angle[i]);
        if (cross.side < 0) hi = Math.min(hi, rim);
        else if (cross.side > 0) lo = Math.max(lo, rim);
      }
      if (lo >= hi) continue;
      const preferred = move.preferred[i];
      const base = (value: number) => Math.max(lo + .0001, Math.min(hi - .0001, value));
      const distanceCost = (value: number) => 25 * (value - preferred) ** 2 + 150 * (value - nearby) ** 2;
      let best = oldScore * 120 + distanceCost(move.angle[i]);
      const trials = pass >= 2 ? [base(nearby), base((nearby + move.angle[i]) / 2)]
        : [base(nearby), ...nudges.map((n) => base(preferred + n * Math.PI / 180))];
      const tryValue = (value: number) => {
        const travel = distanceCost(value);
        if (travel >= best || value === move.angle[i]) return;
        const cord = makeCord(move.endpoints[i], value, move.poses[i].headline, hub);
        const score = penalty(cord, obstacles) * 120 + travel;
        if (score < best) {
          best = score;
          move.angle[i] = value;
          move.cords[i] = cord;
        }
      };
      new Set(trials).forEach(tryValue);
      const bestAngle = move.angle[i];
      if (pass < 2) for (const delta of [-.75, -.5, -.25, .25, .5, .75]) tryValue(base(bestAngle + delta * Math.PI / 180));
    }
  }

  return new Map(moves.map(({ index, angle }) => [index, angle]));
}

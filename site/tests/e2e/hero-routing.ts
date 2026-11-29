import type { Page } from '@playwright/test';
import { cordControl, SPOKE_GAP, sockets, terminals, type Slot } from '../../lib/hero-diagram';
import { EXCHANGE_SETTLE_MS, exchangeProgress, flightAt, type FlightJob, type FlightPose, type Track } from '../../lib/hero-exchange';

type Point = { x: number; y: number };
type Mark = {
  id: string; center: Point; width: number; side: string | null; index: string | null;
  opacity: number; z: number; aboveArt: boolean; exchanging: boolean; shadows: string[];
};
type Cord = { id: string; points: Point[]; dot: Point; control: Point | null; width: number; dash: string; masked: boolean };
type Frame = {
  time: number; phase: string; hub: Point; radius: number; dark: boolean; width: number; maskCount: number;
  marks: Mark[]; cords: Cord[];
};
export type CompletedFlight = { job: FlightJob; tracks: [number, Track][] | null };

declare global {
  interface Window {
    swbRoutingCapture: { take(): Frame; frames: Frame[]; record(span: number): void };
    swbCompletedFlights: CompletedFlight[];
  }
}

export function installFlightCapture(page: Page) {
  return page.addInitScript(() => {
    window.swbCompletedFlights = [];
    const post = Worker.prototype.postMessage;
    Worker.prototype.postMessage = function (message: unknown, ...options: [Transferable[]] | [StructuredSerializeOptions?]) {
      const job = message as FlightJob | null;
      if (Array.isArray(job?.moves) && Array.isArray(job.fixed) && job.hub && job.limits) {
        const input = structuredClone(job);
        this.addEventListener('message', ({ data }: MessageEvent<Map<number, Track> | null>) => {
          window.swbCompletedFlights.push({ job: input, tracks: data instanceof Map ? structuredClone([...data]) : null });
        }, { once: true });
      }
      Reflect.apply(post, this, [message, ...options]);
    };
  });
}

export function installRoutingCapture(page: Page) {
  return page.evaluate(() => {
    const board = document.querySelector('.swb-board')!;
    const svg = board.querySelector<SVGSVGElement>('.swb-board-art')!;
    const nodes = [...board.querySelectorAll<HTMLElement>('.swb-node[data-app]')];
    const paths = [...svg.querySelectorAll<SVGPathElement>('path[data-cord][data-mark]')];
    const ports = new Map([...svg.querySelectorAll<SVGCircleElement>('circle[data-port]')].map((dot) =>
      [dot.getAttribute('data-port'), dot]));
    const hubButton = board.querySelector('.swb-hub')!;
    const center = ({ left, top, width, height }: DOMRect) => ({ x: left + width / 2, y: top + height / 2 });

    function take(): Frame {
      const hubBox = hubButton.getBoundingClientRect();
      const artZ = Number(getComputedStyle(svg).zIndex) || 0;
      return {
        time: performance.now(), phase: board.getAttribute('data-phase') ?? '', hub: center(hubBox), radius: hubBox.width / 2,
        width: document.documentElement.clientWidth, dark: document.documentElement.classList.contains('dark'),
        maskCount: svg.querySelectorAll('mask').length,
        marks: nodes.map((node) => {
          const tile = node.querySelector('.swb-mark-tile')!;
          const box = tile.getBoundingClientRect();
          const style = getComputedStyle(node);
          const tileStyle = getComputedStyle(tile);
          const z = Number(style.zIndex) || 0;
          return {
            id: node.dataset.app!, side: node.dataset.live ?? null, center: center(box), width: box.width,
            index: node.getAttribute('data-slot-index'), opacity: Number(style.opacity) * Number(tileStyle.opacity), z,
            aboveArt: z > artZ || z === artZ && !!(svg.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING),
            exchanging: node.hasAttribute('data-exchanging'),
            shadows: [style.boxShadow, tileStyle.boxShadow].filter((value) => value !== 'none'),
          };
        }),
        cords: paths.map((path) => {
          const id = path.dataset.mark!;
          const matrix = path.getScreenCTM()!;
          const project = ({ x, y }: Point) => {
            const p = new DOMPoint(x, y).matrixTransform(matrix);
            return { x: p.x, y: p.y };
          };
          const dot = ports.get(id)!;
          const p = new DOMPoint(dot.cx.baseVal.value, dot.cy.baseVal.value).matrixTransform(dot.getScreenCTM()!);
          const d = path.getAttribute('d') ?? '';
          const number = /[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?/gi;
          const commands = d.replace(number, '').replace(/[\s,]+/g, '');
          const coords = d.match(number)?.map(Number) ?? [];
          let points: Point[], control = null;
          if (commands === 'MQ' && coords.length === 6) {
            const [a, b, c] = [0, 2, 4].map((i) => project({ x: coords[i], y: coords[i + 1] }));
            control = b;
            const count = Math.max(2, Math.ceil(Math.sqrt(Math.hypot(a.x - 2 * b.x + c.x, a.y - 2 * b.y + c.y) / .12)));
            points = Array.from({ length: count + 1 }, (_, i) => {
              const t = i / count, u = 1 - t;
              return { x: u * u * a.x + 2 * u * t * b.x + t * t * c.x, y: u * u * a.y + 2 * u * t * b.y + t * t * c.y };
            });
          } else {
            const length = path.getTotalLength();
            const atLength = (s: number) => project(path.getPointAtLength(s));
            points = [atLength(0)];
            const flatten = (from: number, to: number, a: Point, b: Point) => {
              const span = to - from, dx = b.x - a.x, dy = b.y - a.y;
              const middle = atLength(from + span / 2);
              const flat = span <= 32 && [atLength(from + span / 4), middle, atLength(to - span / 4)].every((p) => {
                const ratio = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy || 1)));
                return Math.hypot(p.x - a.x - ratio * dx, p.y - a.y - ratio * dy) < .025;
              });
              if (flat || span < .25) points.push(b);
              else {
                flatten(from, from + span / 2, a, middle);
                flatten(from + span / 2, to, middle, b);
              }
            };
            flatten(0, length, points[0], atLength(length));
          }
          const style = getComputedStyle(path);
          return { id, points, control, dot: { x: p.x, y: p.y }, width: parseFloat(style.strokeWidth), dash: style.strokeDasharray,
            masked: !!path.closest('[mask]') || style.maskImage !== 'none' || style.clipPath !== 'none' };
        }),
      };
    }

    window.swbRoutingCapture = {
      take,
      frames: [],
      record(span: number) {
        const frames: Frame[] = [];
        this.frames = frames;
        const start = performance.now();
        const spacing = Math.floor((span - 40) / 11);
        const next = (now: number) => {
          if (now - start >= 16 + frames.length * spacing) frames.push(take());
          if (frames.length < 12 && now - start < span - 5) requestAnimationFrame(next);
        };
        requestAnimationFrame(next);
      },
    };
  });
}

const turn = Math.PI * 2;
const positive = (angle: number) => (angle % turn + turn) % turn;
const signed = (angle: number) => positive(angle + Math.PI) - Math.PI;
const angle = (p: Point, hub: Point) => Math.atan2(p.y - hub.y, p.x - hub.x);
const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);
const at = (a: Point, b: Point, t: number): Point => ({ x: a.x + t * (b.x - a.x), y: a.y + t * (b.y - a.y) });
const cross = (a: Point, b: Point, p: Point) => (b.x - a.x) * (p.y - a.y) - (b.y - a.y) * (p.x - a.x);

type Segment = ReturnType<typeof segment>;
export function segment(a: Point, b: Point) {
  return { a, b, left: Math.min(a.x, b.x), top: Math.min(a.y, b.y), right: Math.max(a.x, b.x), bottom: Math.max(a.y, b.y) };
}

function pointGap(p: Point, { a, b }: Segment) {
  const dx = b.x - a.x, dy = b.y - a.y;
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / (dx * dx + dy * dy || 1)));
  return distance(p, at(a, b, t));
}

export function pairGap(one: Segment[], two: Segment[], limit: number, same = false) {
  let gap = limit;
  for (const [i, a] of one.entries()) for (let j = same ? i + 2 : 0; j < two.length; j++) {
    const b = two[j];
    const x = Math.max(a.left - b.right, b.left - a.right, 0);
    const y = Math.max(a.top - b.bottom, b.top - a.bottom, 0);
    if (x * x + y * y > gap * gap) continue;
    if (!x && !y && cross(a.a, a.b, b.a) * cross(a.a, a.b, b.b) <= 0 &&
        cross(b.a, b.b, a.a) * cross(b.a, b.b, a.b) <= 0) return 0;
    if (gap > 0) gap = Math.min(gap, pointGap(a.a, b), pointGap(a.b, b), pointGap(b.a, a), pointGap(b.b, a));
  }
  return gap;
}

export function outside(s: Segment, hub: Point, radius: number): Segment[] {
  const x = s.a.x - hub.x, y = s.a.y - hub.y, dx = s.b.x - s.a.x, dy = s.b.y - s.a.y;
  const a = dx * dx + dy * dy, b = x * dx + y * dy, c = x * x + y * y - radius * radius;
  const discriminant = b * b - a * c;
  const parts = [0, 1];
  if (discriminant > 0) for (const edge of [-1, 1]) {
    const t = (-b + edge * Math.sqrt(discriminant)) / a;
    if (t > 0 && t < 1) parts.push(t);
  }
  parts.sort((one, two) => one - two);
  return parts.slice(1).flatMap((hi, i) => {
    const lo = parts[i];
    return distance(at(s.a, s.b, (hi + lo) / 2), hub) >= radius ? [segment(at(s.a, s.b, lo), at(s.a, s.b, hi))] : [];
  });
}

export function angularChanges(frames: Frame[], moving: Set<string>) {
  const changes = new Set<string>();
  const angles = frames.map(({ marks, hub, cords }) => new Map(marks.map((m) => {
    const end = cords.find(({ id }) => id === m.id)!.points.at(-1)!;
    return [m.id, [angle(m.center, hub), angle(end, hub)]];
  })));
  const ids = [...angles[0].keys()];
  for (const [i, a] of ids.entries()) for (const b of ids.slice(i + 1)) {
    if (!moving.has(a) && !moving.has(b)) continue;
    const initial = angles[0].get(a)!.map((value, j) => positive(value - angles[0].get(b)![j]));
    const relative = [...initial];
    for (const [frame, values] of angles.slice(1).entries()) {
      for (let j = 0; j < 2; j++) {
        relative[j] += signed(values.get(a)![j] - angles[frame].get(a)![j]) -
          signed(values.get(b)![j] - angles[frame].get(b)![j]);
        if (relative[j] < 0 || relative[j] > turn) changes.add([a, b].sort().join('/'));
      }
    }
  }
  return changes;
}

export function routingDefects(frame: Frame, moving = new Set<string>(), orderChanges = new Set<string>()) {
  const issues = new Map<string, string>();
  const issue = (rule: string, detail: string) => { if (!issues.has(rule)) issues.set(rule, detail); };
  const settled = moving.size === 0;
  if (frame.maskCount) issue('cord masking', 'SVG masks exist');
  const shadow = frame.dark ? 'rgba(0, 0, 0, 0.4) 0px 2px 8px 0px' : 'rgba(0, 0, 0, 0.12) 0px 2px 6px 0px';
  for (const mark of frame.marks) {
    const inFlight = moving.has(mark.id);
    if (!mark.aboveArt) issue('cord painted above a mark', mark.id);
    if (mark.exchanging !== inFlight) issue('wrong exchanging state', mark.id);
    if (inFlight ? mark.shadows.length !== 1 || mark.shadows[0] !== shadow : mark.shadows.length !== 0) {
      issue('wrong flight shadow', `${mark.id} (${frame.dark ? 'dark' : 'light'}): ${mark.shadows.join('; ') || 'none'}`);
    }
  }
  const paths = frame.cords.map((cord) => {
    const self = frame.marks.find((mark) => mark.id === cord.id)!;
    const start = cord.points[0], end = cord.points.at(-1)!;
    const segments = cord.points.slice(1).map((p, i) => segment(cord.points[i], p));
    const far = segments.flatMap((s) => outside(s, frame.hub, frame.radius + 30));
    if (!segments.length || Math.max(self.side ? distance(start, cord.dot) : 0, Math.abs(distance(start, self.center) - self.width / 2),
      Math.abs(distance(end, frame.hub) - frame.radius)) > 1) issue('detached cord', cord.id);
    if (cord.dash !== 'none' || cord.width <= 0) issue('broken stroke', cord.id);
    if (cord.masked) issue('cord masking', cord.id);
    if (settled) {
      const midpoint = at(start, end, .5), dx = end.x - start.x, dy = end.y - start.y;
      const onAxis = Math.abs(start.x - frame.hub.x) < .1 && Math.abs(end.x - frame.hub.x) < .1;
      const bow = cord.control ? { x: cord.control.x - midpoint.x, y: cord.control.y - midpoint.y } : null;
      const chord = Math.hypot(dx, dy);
      if (!bow || Math.abs(Math.hypot(bow.x, bow.y) - (onAxis ? 0 : .10 * chord)) > .5 ||
          Math.abs(bow.x * dx + bow.y * dy) / chord > .5 ||
          (midpoint.x - frame.hub.x) * bow.x < 0 && Math.abs(bow.x) > .5) issue('resting quadratic control', cord.id);
    }
    let sign = 0;
    for (let i = 1; i < cord.points.length - 1; i++) {
      const [a, b, c] = cord.points.slice(i - 1, i + 2);
      const curvature = cross(a, b, c) / (distance(a, b) * distance(b, c) || 1);
      if ((b.x - a.x) * (c.x - b.x) + (b.y - a.y) * (c.y - b.y) < 0 && Math.abs(curvature) < .0001) {
        issue('cord reverses direction', cord.id);
      }
      if (Math.abs(curvature) < .0001) continue;
      if (sign && Math.sign(curvature) !== sign) issue('cord inflects', cord.id);
      sign = Math.sign(curvature);
    }
    if (pairGap(segments, segments, .001, true) === 0) issue('cord self-intersects', cord.id);
    for (const other of moving.has(cord.id) ? [] : frame.marks) {
      if (other.id === cord.id || moving.has(other.id)) continue;
      const margin = other.width / 2 + cord.width / 2 + 3.9;
      for (const s of segments) {
        if (other.center.x + margin < s.left || other.center.x - margin > s.right ||
            other.center.y + margin < s.top || other.center.y - margin > s.bottom) continue;
        const gap = pointGap(other.center, s) - other.width / 2 - cord.width / 2;
        if (gap < 3.9) issue('cord-to-mark clearance', `${cord.id} → ${other.id} (${gap.toFixed(2)}px)`);
      }
    }
    return { ...cord, segments, far, angle: angle(end, frame.hub), markAngle: angle(self.center, frame.hub) };
  });

  if (settled) {
    const ports = [...paths].sort((a, b) => a.angle - b.angle);
    const marks = [...paths].sort((a, b) => a.markAngle - b.markAngle);
    const offset = marks.findIndex(({ id }) => id === ports[0].id);
    for (const [i, port] of ports.entries()) {
      if (port.id !== marks[(offset + i) % marks.length].id) issue('hub ports out of order', port.id);
      const next = ports[(i + 1) % ports.length];
      const gap = positive(next.angle - port.angle) * 180 / Math.PI;
      if (gap < 6.95) issue('hub port angular spacing', `${port.id}/${next.id} (${gap.toFixed(2)}°)`);
    }
  }
  for (const [i, a] of paths.entries()) for (const b of paths.slice(i + 1)) {
    const id = [a.id, b.id].sort().join('/');
    if (orderChanges.has(id)) continue;
    const fanPair = !moving.has(a.id) && !moving.has(b.id);
    const allGap = pairGap(a.segments, b.segments, !settled && fanPair ? 4 : .001);
    if (allGap === 0) issue('cord crossing', id);
    if (!settled && fanPair && allGap < 3.9) issue('stationary cord spacing', `${id} (${allGap.toFixed(2)}px)`);
    const farLimit = SPOKE_GAP - .1 + (a.width + b.width) / 2;
    if ((settled || !fanPair) && pairGap(a.far, b.far, farLimit) < farLimit) issue('8px spoke spacing beyond hub', id);
  }
  const stationaryTop = Math.max(...frame.marks.filter(({ id }) => !moving.has(id)).map(({ z }) => z));
  for (const a of frame.marks.filter(({ id }) => moving.has(id))) {
    if (!a.aboveArt || a.opacity < .999) issue('moving mark does not occlude cords', a.id);
    if (a.z <= stationaryTop) issue('moving mark below fan', a.id);
    const side = Math.min(a.center.x, frame.width - a.center.x) - a.width / 2;
    if (side < 7.9) issue('moving mark clipped by viewport', `${a.id} (${side.toFixed(2)}px)`);
    for (const b of frame.marks) {
      if (a.id >= b.id || !moving.has(b.id)) continue;
      const clearance = distance(a.center, b.center) - (a.width + b.width) / 2;
      if (clearance < -.1) issue('exchange separation', `${a.id}/${b.id} (${clearance.toFixed(2)}px)`);
    }
  }
  return [...issues].map(([rule, detail]) => `${rule}: ${detail}`);
}

const homeRules = ['cord-to-mark clearance', '8px spoke spacing beyond hub', 'stationary cord spacing', 'hub port angular spacing', 'hub ports out of order'];

export function floorGaps(frame: Frame, orderChanges = new Set<string>(), moving = new Set<string>()) {
  const paths = frame.cords.map((cord) => {
    const segments = cord.points.slice(1).map((p, i) => segment(cord.points[i], p));
    return { ...cord, segments, far: segments.flatMap((line) => outside(line, frame.hub, frame.radius + 30)) };
  });
  const spokes: { id: string; gap: number }[] = [];
  const crossings: string[] = [];
  for (const [i, a] of paths.entries()) for (const b of paths.slice(i + 1)) {
    if (orderChanges.has([a.id, b.id].sort().join('/'))) continue;
    if (pairGap(a.segments, b.segments, .001) === 0) crossings.push(a.id + '/' + b.id);
    spokes.push({ id: a.id + '/' + b.id, gap: pairGap(a.far, b.far, 16) - (a.width + b.width) / 2 });
  }
  const cords: { id: string; gap: number }[] = [];
  for (const cord of paths) for (const other of moving.has(cord.id) ? [] : frame.marks) {
    if (other.id === cord.id || moving.has(other.id)) continue;
    const margin = other.width / 2 + cord.width / 2 + 1;
    for (const line of cord.segments) {
      if (other.center.x + margin < line.left || other.center.x - margin > line.right ||
          other.center.y + margin < line.top || other.center.y - margin > line.bottom) continue;
      cords.push({ id: cord.id + ' -> ' + other.id, gap: pointGap(other.center, line) - other.width / 2 - cord.width / 2 });
    }
  }
  return { spokes, cords, crossings };
}

export function floorOnlyDefects(frame: Frame) {
  const { spokes, cords, crossings } = floorGaps(frame);
  return [
    ...crossings.map((id) => 'cord crossing: ' + id),
    ...spokes.filter(({ gap }) => gap < 4).map(({ id, gap }) => '4px spoke floor: ' + id + ' (' + gap.toFixed(2) + 'px)'),
    ...cords.filter(({ gap }) => gap < 1).map(({ id, gap }) => '1px cord-to-mark floor: ' + id + ' (' + gap.toFixed(2) + 'px)'),
  ];
}

export function floatedFloorDefects(frame: Frame, moving = new Set<string>(), orderChanges = new Set<string>()) {
  const issues = routingDefects(frame, moving, orderChanges).filter((issue) => !homeRules.some((rule) => issue.startsWith(rule + ':')));
  const { spokes, cords } = floorGaps(frame, orderChanges, moving);
  for (const { id, gap } of spokes) if (gap < 4) issues.push('4px spoke floor: ' + id + ' (' + gap.toFixed(2) + 'px)');
  for (const { id, gap } of cords) if (gap < 1) issues.push('1px cord-to-mark floor: ' + id + ' (' + gap.toFixed(2) + 'px)');
  return issues;
}

export function exchangeDefects(before: Frame, started: Frame, frames: Frame[], landed: Frame, moving: Set<string>) {
  const all = [started, ...frames, landed];
  const changes = angularChanges(all, moving);
  const issues = frames.flatMap((frame, i) => routingDefects(frame, moving, changes).map((issue) => `frame ${i + 1}: ${issue}`));
  for (const mark of before.marks.filter(({ id }) => !moving.has(id))) {
    const origin = started.marks.find(({ id }) => id === mark.id)!;
    const changed = [started, ...frames].findIndex((frame) => {
      const peer = frame.marks.find(({ id }) => id === mark.id)!;
      return peer.index !== mark.index || distance(peer.center, origin.center) > .2;
    });
    if (changed >= 0) issues.push(`stationary mark moved: ${mark.id}, sample ${changed}`);
  }
  for (const id of moving) {
    const samples = all.map((frame) => frame.marks.find((mark) => mark.id === id)!.width);
    const start = samples[0], end = samples.at(-1)!;
    const direction = Math.sign(end - start);
    if (samples.some((size, i) => size < Math.min(start, end) - .1 || size > Math.max(start, end) + .1 ||
      i && direction * (size - samples[i - 1]) < -.1)) {
      issues.push(`non-monotonic width: ${id} [${samples.map((size) => size.toFixed(2)).join(', ')}]`);
    }
    const angles = all.map(({ cords, hub }) => angle(cords.find((cord) => cord.id === id)!.points.at(-1)!, hub));
    if (Math.abs(signed(angles.at(-1)! - angles[0])) > Math.PI / 180 &&
        new Set(angles.map((value) => value.toFixed(4))).size < 3) issues.push(`hub port jumps instead of sliding: ${id}`);
    const origin = started.marks.find((mark) => mark.id === id)!.center;
    const dest = landed.marks.find((mark) => mark.id === id)!.center;
    const samplesOnLane = frames.map((frame) => {
      const t = exchangeProgress(frame.time - started.time);
      const midWeight = 4 * t * (1 - t);
      const baseline = at(origin, dest, t);
      const actual = frame.marks.find((mark) => mark.id === id)!.center;
      return { midWeight, x: actual.x - baseline.x, y: actual.y - baseline.y };
    });
    const fit = samplesOnLane.reduce((sum, sample) => ({ xx: sum.xx + sample.x * sample.midWeight,
      yy: sum.yy + sample.y * sample.midWeight, ww: sum.ww + sample.midWeight ** 2 }), { xx: 0, yy: 0, ww: 0 });
    const error = Math.max(...samplesOnLane.map((sample) => Math.hypot(sample.x - sample.midWeight * fit.xx / fit.ww,
      sample.y - sample.midWeight * fit.yy / fit.ww)));
    if (!Number.isFinite(error) || error > 1) issues.push(`non-quadratic flight lane: ${id} (${error.toFixed(2)}px deviation)`);
  }
  return issues;
}

function flightCord(pose: FlightPose, hub: Slot) {
  const { port: tip, hubPoint: rim } = terminals(pose, hub, pose.angle);
  const control = cordControl(tip, rim, hub);
  const count = Math.max(2, Math.ceil(Math.sqrt(Math.hypot(tip.x - 2 * control.x + rim.x, tip.y - 2 * control.y + rim.y) / .12)));
  const points = Array.from({ length: count + 1 }, (_, i) => at(at(tip, control, i / count), at(control, rim, i / count), i / count));
  const lines = points.slice(1).map((p, i) => segment(points[i], p));
  return {
    tip, rim, lines, far: lines.flatMap((line) => outside(line, hub, hub.size / 2 + 30)),
    centerAngle: angle(pose, hub), rimAngle: angle(rim, hub), width: 1.25 + 1.25 * pose.headline, tipRadius: 2.5 + 1.5 * pose.headline,
  };
}

function relativeAngles(a: number[], b: number[]) {
  let relative = positive(a[0] - b[0]);
  return a.map((value, i) => {
    if (i) relative += signed(value - a[i - 1]) - signed(b[i] - b[i - 1]);
    return relative;
  });
}

export function flightSweepDefects({ fixed, hub }: FlightJob, tracks: ReadonlyMap<number, Track>) {
  const frameMs = 16;
  const phaseStepMs = .5;
  const framesPerPhase = frameMs / phaseStepMs;
  const times = Array.from({ length: Math.ceil(EXCHANGE_SETTLE_MS / phaseStepMs) + 1 }, (_, i) => i * phaseStepMs);
  const actors = fixed.map((pose, index) => {
    const track = tracks.get(index);
    const samples = track ? times.map((t) => flightCord(flightAt(track, exchangeProgress(t)), hub))
      : Array<ReturnType<typeof flightCord>>(times.length).fill(flightCord(pose, hub));
    return { index, moving: !!track, samples };
  });
  const defects = new Map<string, string>();
  const outsideHub = (p: Point) => distance(p, hub) >= hub.size / 2 + 30;
  const reaches = (p: Point, lines: Segment[], limit: number) => lines.some((line) =>
    p.x >= line.left - limit && p.x <= line.right + limit && p.y >= line.top - limit && p.y <= line.bottom + limit && pointGap(p, line) < limit);
  for (const [i, a] of actors.entries()) for (const b of actors.slice(i + 1)) {
    if (!a.moving && !b.moving) continue;
    const centerOrder = relativeAngles(a.samples.map((s) => s.centerAngle), b.samples.map((s) => s.centerAngle));
    const centersExchangeOrder = centerOrder.some((r) => r < 0 || r > turn);
    const rimOrder = relativeAngles(a.samples.map((s) => s.rimAngle), b.samples.map((s) => s.rimAngle));
    const paintedPassage = times.map((_, j) => (rimOrder[j] < 0 || rimOrder[j] > turn) &&
      distance(a.samples[j].rim, b.samples[j].rim) > (a.samples[j].width + b.samples[j].width) / 2);
    const encounter = (j: number) => {
      const x = a.samples[j], y = b.samples[j];
      const strokeRadii = (x.width + y.width) / 2;
      return a.moving && (reaches(x.tip, y.lines, x.tipRadius + y.width / 2) ||
        outsideHub(x.tip) && reaches(x.tip, y.far, 8 + strokeRadii)) ||
        b.moving && (reaches(y.tip, x.lines, y.tipRadius + x.width / 2) ||
        outsideHub(y.tip) && reaches(y.tip, x.far, 8 + strokeRadii));
    };
    const pair = [sockets[a.index], sockets[b.index]].sort().join('/');
    for (let j = 0; j < times.length; j++) {
      const t = times[j], x = a.samples[j], y = b.samples[j];
      const crossing = pairGap(x.lines, y.lines, .001) === 0;
      const strokeRadii = (x.width + y.width) / 2;
      const limit = SPOKE_GAP - .1 + strokeRadii;
      const gap = crossing ? limit : pairGap(x.far, y.far, limit);
      const rule = crossing ? 'cord crossing' : gap < limit ? '8px spoke spacing beyond hub' : null;
      if (!rule || defects.has(`${rule} ${pair}`)) continue;
      if (t > 0 && t < EXCHANGE_SETTLE_MS && centersExchangeOrder) continue;
      const lo = Math.max(0, j - framesPerPhase), hi = Math.min(times.length, j + framesPerPhase + 1);
      if (t > 0 && t < EXCHANGE_SETTLE_MS && paintedPassage.slice(lo, hi).some(Boolean) &&
        times.slice(lo, hi).some((_, k) => encounter(lo + k))) continue;
      defects.set(`${rule} ${pair}`, `${rule}: ${pair} at ${t}ms (RAF offset ${t % frameMs}ms${crossing ? '' : `, ${(gap - strokeRadii).toFixed(2)}px`})`);
    }
  }
  return [...defects.values()];
}

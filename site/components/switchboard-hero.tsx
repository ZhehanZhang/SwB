'use client';

import { useLayoutEffect, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';
import { baseSize, clamp, cordControl, cordPath, ease, exchangeSeats, FLOAT_BREATH, floatAt, initialSeats, integrate, layout, mix, rings, sockets,
  spring, terminals, type Diagram, type LaneLimits, type Slot, type Spring } from '@/lib/hero-diagram';
import { EXCHANGE_PACKET_MS, EXCHANGE_SETTLE_MS, flightAt, hubPulseAt, springAt, type Flight, type FlightPose, type Track } from '@/lib/hero-exchange';
import { heroNames, PAIR_LEG_MS, PAIR_PULSE_MS, type HeroApp, type HeroPair } from '@/lib/live';
import { flyover } from '@/lib/hero-ports';
import { useHeroMotion } from './hero-motion';
import { MarkTile } from './mark-tile';

type Tone = [idle: number, intake: number, route: number];
type Gesture = {
  id: number; index: number; x: number; y: number; moved: boolean; px: number; py: number;
  grabX: number; grabY: number; homeX: number; homeY: number; trail: { t: number; x: number; y: number }[];
};
const artifacts = ['check', 'note', 'file', 'bubble'];
const colors = ['var(--cord-idle)', 'var(--cord-intake)', 'var(--cord-route)'];
const toneOf = (seat: number): Tone => seat === 20 ? [0, 1, 0] : seat === 21 ? [0, 0, 1] : [1, 0, 0];
const outOfCubic = (t: number) => 1 - (1 - clamp(t)) ** 3;
const HOLD_MS = 80;
const PLAN_LIMIT_MS = 10_000;
const SUPERSEDE_AFTER_MS = 120;
const RETARGET_PLAN_MS = 250;
const STRICT_PLAN_MS = 600;
const CARRY_FADE_MS = 60;
const ENVELOPE_RAMP_MS = 300;

function paint([idle, intake, route]: Tone) {
  if (route >= .9999) return colors[2];
  const base = intake < .0001 ? colors[0] : idle < .0001 ? colors[1]
    : `color-mix(in oklab, ${colors[0]} ${idle / (idle + intake) * 100}%, ${colors[1]})`;
  return route < .0001 ? base : `color-mix(in oklab, ${base} ${(1 - route) * 100}%, ${colors[2]})`;
}

export function SwitchboardHero({ label, children }: { label: string; children: ReactNode }) {
  const motion = useHeroMotion();
  const latest = useRef(motion);
  const board = useRef<HTMLDivElement>(null);
  const invalidate = useRef<(() => void) | null>(null);
  const pan = useRef(spring());
  const offsets = useRef(new Map<number, Spring>());
  const gesture = useRef<Gesture | null>(null);
  const ignoreClick = useRef(false);
  const [preview, setPreview] = useState<HeroApp | null>(null);
  const [focus, setFocus] = useState([0, 0]);

  useLayoutEffect(() => {
    latest.current = motion;
    invalidate.current?.();
  }, [motion, preview]);

  useLayoutEffect(() => {
    const element = board.current!;
    const svg = element.querySelector<SVGSVGElement>('.swb-board-art')!;
    const ring = svg.querySelector<SVGCircleElement>('[data-hub-ring]')!;
    const hubButton = element.querySelector<HTMLButtonElement>('.swb-hub')!;
    const nodes = [...element.querySelectorAll<HTMLButtonElement>('.swb-node')];
    const paths = [...svg.querySelectorAll<SVGPathElement>('[data-cord]')];
    const ports = [...svg.querySelectorAll<SVGCircleElement>('[data-port]')];
    const decorations = [...element.querySelectorAll<HTMLElement>('[data-artifact]')];
    const headingSlots = [...element.querySelectorAll<HTMLElement>('[data-hero-slot]')];
    const baseline = element.querySelector<HTMLElement>('[data-headline-baseline]')!;
    const packet = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    packet.setAttribute('class', 'swb-hub-pulse');
    packet.setAttribute('r', '5.5');
    let diagram: Diagram;
    let limits: LaneLimits;
    let frame = 0, clock = 0, elapsed = 0, last = 0, cycle = 1;
    let seats = initialSeats, prior = initialSeats;
    let cached: ReturnType<typeof targets>;
    let lastPoses: FlightPose[] = [];
    let tracks: Map<number, Track> | null = null;
    type Carry = { x: number; y: number; size: number };
    let prepared: { plan: Map<number, Track>; at: number; carried: Map<number, Carry> } | null = null;
    let carried = new Map<number, Carry>(), pendingCarried = new Map<number, Carry>();
    const launched: (number | undefined)[] = [];
    let pending: ((ready: boolean) => void) | null = null;
    let queued: { pair: HeroPair; resolve: (ready: boolean) => void } | null = null;
    let pendingGeometry: string | null = null, geometry = '', postedAt = 0;
    let pendingPair: HeroPair | null = null, retargeting = false;
    let deferred: { pair: HeroPair; resolve: (ready: boolean) => void } | null = null;
    let artifactMarks: number[] | null = null;
    let disposed = false;
    const baseNow: number[] = sockets.map(() => NaN);
    const tones: Tone[] = sockets.map((_, i) => toneOf(initialSeats.indexOf(sockets[i])));
    let startTones = tones.map(tone => [...tone] as Tone);
    const centers = sockets.map(() => ({ x: 0, y: 0 }));
    const written = { transform: [] as string[], d: [] as string[], stroke: [] as string[], width: [] as string[], radius: [] as string[], seat: [] as string[] };

    const flying = () => new Set(tracks && elapsed < EXCHANGE_SETTLE_MS ? tracks.keys() : []);

    function targets() {
      const positions = [...diagram.marks, ...diagram.headlineSlots];
      const angles = diagram.portAngles;
      return sockets.map((kind, index) => {
        const seat = seats.indexOf(kind), from = prior.indexOf(kind);
        const dest = positions[seat], origin = positions[from];
        const size = baseSize(diagram, kind, seat, latest.current.reduced ? 0 : cycle - 1);
        const earlier = baseSize(diagram, kind, from, latest.current.reduced ? 0 : Math.max(0, cycle - 2));
        const old = Number.isNaN(baseNow[index]) ? earlier : { ...earlier, size: baseNow[index] };
        const bearing = (at: { x: number; y: number }) => Math.atan2(at.y - diagram.hub.y, at.x - diagram.hub.x);
        return { seat, from, dest, origin, size, old, angle: angles[seat], previousAngle: angles[from], phase: bearing(dest) };
      });
    }

    function baseOf(index: number, sizeProgress: number) {
      const { seat, from, size, old } = cached[index];
      return seat >= 20 ? size.size : mix(old.size, size.size, from === seat ? sizeProgress : 1);
    }

    function restPose(index: number, time: number, sizeProgress: number, home = false): FlightPose {
      const { seat, dest, size, angle, phase } = cached[index], live = seat >= 20;
      const launch = launched[index];
      const stamp = document.documentElement.dataset.heroFloat;
      if (stamp !== undefined) time = Number(stamp);
      const envelope = home || document.documentElement.hasAttribute('data-hero-home') ? 0 : launch === undefined ? 1 : ease(clamp((clock - launch) / ENVELOPE_RAMP_MS));
      const raw = latest.current.reduced ? { x: 0, y: 0, breath: 0 } : floatAt(phase, time, live);
      const wave = { x: raw.x * envelope, y: raw.y * envelope, breath: raw.breath * envelope };
      const diameter = live ? size.size : clamp(baseOf(index, sizeProgress) * (1 + FLOAT_BREATH * wave.breath), size.min, size.max);
      return { x: dest.x + wave.x, y: dest.y + wave.y, size: diameter, headline: Number(live), angle };
    }

    function exchange() {
      const moving: Flight[] = [];
      const airborne = flying();
      const homes = cached.map((_, i) => restPose(i, clock, 0, true));
      pendingCarried = new Map();
      cached.forEach(({ seat, from, origin, old, previousAngle }, i) => {
        if (from === seat && !airborne.has(i)) return;
        const flight = airborne.has(i) ? tracks?.get(i) : undefined;
        const start = flight ? flightAt(flight, springAt(elapsed).u) : { ...origin, size: old.size, headline: Number(from >= 20), angle: previousAngle };
        const painted = lastPoses[i];
        if (painted) pendingCarried.set(i, { x: painted.x - start.x, y: painted.y - start.y, size: painted.size - start.size });
        homes[i] = start;
        moving.push({ index: i, start, end: restPose(i, clock, 0, true) });
      });
      return { moves: moving, hub: diagram.hub, limits, fixed: homes };
    }

    function assignArtifacts() {
      const preferred = diagram.compact ? [-1, -1, 3, 10] : [1, 4, 9, 12];
      const avoid = [...lastPoses];
      for (const track of tracks?.values() ?? []) {
        for (let i = 0; i <= 16; i++) {
          const pose = flightAt(track, i / 16);
          avoid.push(pose);
          const { port, hubPoint } = terminals(pose, diagram.hub, pose.angle);
          const c = cordControl(port, hubPoint, diagram.hub);
          for (let j = 0; j <= 24; j++) {
            const t = j / 24, a = (1-t)**2, b = 2*t*(1-t), d = t*t;
            avoid.push({ ...pose, x: a*port.x + b*c.x + d*hubPoint.x, y: a*port.y + b*c.y + d*hubPoint.y, size: 3 });
          }
        }
      }
      const occupied = new Set<number>();
      return preferred.map((seat, i) => {
        if (seat < 0) return -1;
        const radius = [11, 17, 16, 24][i];
        let best = -1, score = -Infinity;
        for (const [k, target] of cached.entries()) {
          if (target.seat >= 20 || occupied.has(k) || tracks?.has(k)) continue;
          const pt = paths[k].getPointAtLength(paths[k].getTotalLength() * .55);
          let gap = Math.hypot(pt.x-diagram.hub.x, pt.y-diagram.hub.y) - diagram.hub.size / 2;
          for (const p of avoid) gap = Math.min(gap, Math.hypot(pt.x-p.x, pt.y-p.y) - p.size / 2);
          const fit = 100 * Math.min(gap-radius-2, 0) - Math.abs(target.seat-seat);
          if (fit > score) { best = k; score = fit; }
        }
        occupied.add(best);
        const pt = paths[best].getPointAtLength(paths[best].getTotalLength()*.55);
        avoid.push({ ...lastPoses[best], x: pt.x, y: pt.y, size: radius*2 });
        return best;
      });
    }

    function render(now: number) {
      frame = 0;
      const { pair, running, reduced, phase } = latest.current;
      const drag = gesture.current;
      const dragging = !!drag?.moved;
      const live = running || dragging;
      const dt = live && last ? Math.max(0, now - last) : 0;
      last = live ? now : 0;
      if (prepared && now - prepared.at > 400) prepared = null;
      if (pending && performance.now() - postedAt > PLAN_LIMIT_MS) {
        worker.terminate();
        worker = spawn();
        receive(null);
      }
      if (deferred && !pending && !(tracks && elapsed < EXCHANGE_SETTLE_MS)) {
        const waiting = deferred;
        deferred = null;
        post(waiting.pair, waiting.resolve);
      }
      const step = pending || prepared || document.documentElement.hasAttribute('data-hero-float') ? 0 : dt;
      if (cycle === pair.n && !pending) clock += tracks ? clamp(elapsed + step - EXCHANGE_SETTLE_MS, 0, step) : step;
      elapsed += step;
      if (cycle !== pair.n) {
        prior = seats;
        seats = exchangeSeats(seats, pair);
        cycle = pair.n;
        elapsed = 0;
        cached = targets();
        tracks = prepared?.plan ?? null;
        carried = prepared?.carried ?? new Map();
        for (const index of tracks?.keys() ?? []) launched[index] = clock;
        prepared = null;
        artifactMarks = null;
        startTones = tones.map(tone => [...tone] as Tone);
      }
      const active = !reduced && (phase === 'draw' || !!tracks && elapsed < EXCHANGE_SETTLE_MS);
      const delivery = elapsed - EXCHANGE_PACKET_MS;
      const lifting = active && elapsed < EXCHANGE_SETTLE_MS;
      const progress = lifting ? springAt(elapsed).u : 1;
      const sizeProgress = active ? ease(clamp(delivery / 800)) : 1;
      const stage = !active ? 'still' : delivery < 0 ? 'lift' : delivery < PAIR_LEG_MS ? 'packet-a'
        : delivery < PAIR_LEG_MS + PAIR_PULSE_MS ? 'hub'
        : delivery < 2 * PAIR_LEG_MS + PAIR_PULSE_MS ? 'packet-b' : 'still';
      const scale = active ? 1 + .06 * hubPulseAt(delivery - PAIR_LEG_MS) : 1;
      const hub = { ...diagram.hub, size: diagram.hub.size * scale };
      hubButton.style.transform = `translate(-50%, -50%) scale(${scale})`;
      ring.setAttribute('r', String(hub.size / 2));
      element.dataset.phase = stage;
      element.toggleAttribute('data-running', running);
      const origin = dragging && drag.index >= 0 ? element.getBoundingClientRect() : null;
      if (dragging && drag.index === -1) {
        pan.current.x = clamp(drag.px - drag.x, -120, 120);
        pan.current.y = pan.current.vx = pan.current.vy = 0;
      } else integrate(pan.current, dt);
      lastPoses = cached.map(({ seat }, i) => {
        const isLive = seat >= 20;
        const track = lifting ? tracks?.get(i) : undefined;
        const lane = track ? flightAt(track, progress) : restPose(i, clock, sizeProgress);
        const shift = track ? carried.get(i) : undefined, fade = 1 - ease(clamp(elapsed / CARRY_FADE_MS));
        const pose = shift ? { ...lane, x: lane.x + shift.x * fade, y: lane.y + shift.y * fade, size: lane.size + shift.size * fade } : lane;
        const { headline } = pose;
        baseNow[i] = track ? lane.size : baseOf(i, sizeProgress);
        const held = !!origin && drag!.index === i;
        let offset = offsets.current.get(i);
        let x = pose.x + pan.current.x * (1 - headline), y = pose.y;
        if (held) {
          x = drag!.homeX + clamp(drag!.px - origin!.left - drag!.grabX - drag!.homeX, -120, 120);
          y = drag!.homeY + clamp(drag!.py - origin!.top - drag!.grabY - drag!.homeY, -120, 120);
          offset ??= spring();
          offsets.current.set(i, offset);
          offset.x = x - pose.x;
          offset.y = y - pose.y;
          offset.vx = offset.vy = 0;
        } else if (offset) {
          integrate(offset, dt);
          if (!offset.x && !offset.y && !offset.vx && !offset.vy) offsets.current.delete(i);
          x += offset.x;
          y += offset.y;
        }
        const mark = { ...pose, x, y, size: pose.size * (held ? 1.05 : 1) };
        centers[i].x = mark.x;
        centers[i].y = mark.y;
        const node = nodes[i];
        const transform = `translate3d(${mark.x - 24}px, ${mark.y - 24}px, 0) scale(${mark.size / 48})`;
        if (written.transform[i] !== transform) {
          written.transform[i] = transform;
          node.style.transform = transform;
          node.style.setProperty('--label-scale', String(48 / mark.size));
        }
        node.toggleAttribute('data-exchanging', !!track);
        const slotIndex = isLive ? '' : String(seat);
        if (written.seat[i] !== slotIndex) {
          written.seat[i] = slotIndex;
          if (isLive) delete node.dataset.slotIndex;
          else node.dataset.slotIndex = slotIndex;
        }
        const { port, hubPoint } = terminals(mark, hub, mark.angle);
        const path = paths[i], dot = ports[i];
        const d = cordPath(port, hubPoint, hub, diagram.compact && headline > .5 ? diagram.depth : undefined);
        if (written.d[i] !== d) {
          written.d[i] = d;
          path.setAttribute('d', d);
          dot.setAttribute('cx', String(port.x));
          dot.setAttribute('cy', String(port.y));
        }
        tones[i] = track ? startTones[i].map((value, k) => mix(value, toneOf(seat)[k], clamp(progress))) as Tone : toneOf(seat);
        const hover = !isLive && !!node.dataset.preview && !track;
        const color = hover ? 'color-mix(in oklab, var(--cord-intake) 70%, transparent)' : paint(tones[i]);
        if (written.stroke[i] !== color) {
          written.stroke[i] = color;
          path.style.stroke = dot.style.fill = color;
        }
        const shown = 1 - tones[i][0];
        const width = String(hover ? 1.75 : diagram.compact ? 2.5 * shown : mix(1, 2.5, headline));
        if (written.width[i] !== width) {
          written.width[i] = width;
          path.style.strokeWidth = width;
        }
        path.style.opacity = String(hover ? 1 : diagram.compact ? shown : mix(.55, 1, shown));
        dot.style.opacity = String(hover ? 1 : shown);
        const radius = String(mix(2.5, 4, headline));
        if (written.radius[i] !== radius) {
          written.radius[i] = radius;
          dot.setAttribute('r', radius);
        }
        return pose;
      });
      artifactMarks ??= diagram.compact ? decorations.map(() => -1) : assignArtifacts();
      decorations.forEach((art, i) => {
        const index = artifactMarks![i];
        if (index < 0) { art.hidden = true; return; }
        art.hidden = false;
        const path = paths[index];
        const p = path.getPointAtLength(path.getTotalLength() * .55);
        art.style.transform = `translate(${p.x}px, ${p.y}px) translate(-50%, -50%)`;
      });
      const leg = stage === 'packet-a' ? 0 : stage === 'packet-b' ? 1 : -1;
      if (running && leg >= 0) {
        const path = paths[sockets.indexOf(seats[20 + leg])];
        const travel = outOfCubic(leg === 0 ? delivery / PAIR_LEG_MS : (delivery - PAIR_LEG_MS - PAIR_PULSE_MS) / PAIR_LEG_MS);
        const point = path.getPointAtLength(path.getTotalLength() * (leg === 0 ? travel : 1 - travel));
        packet.setAttribute('cx', String(point.x));
        packet.setAttribute('cy', String(point.y));
        packet.dataset.leg = String(leg);
        if (!packet.isConnected) svg.appendChild(packet);
      } else packet.remove();
      if (running || dragging) frame = requestAnimationFrame(render);
    }

    function schedule() {
      if (!frame && diagram) frame = requestAnimationFrame(render);
    }
    function update() {
      cancelAnimationFrame(frame);
      frame = 0;
      if (diagram) render(performance.now());
    }
    function resize() {
      if (disposed) return;
      const rect = element.getBoundingClientRect();
      const slots = headingSlots.map(node => {
        const r = node.getBoundingClientRect();
        return { x: r.left + r.width / 2 - rect.left, y: r.top + r.height / 2 - rect.top, size: r.width };
      }) as [Slot, Slot];
      const base = baseline.getBoundingClientRect().top - rect.top;
      const previous = diagram;
      const texts = [...element.querySelectorAll('.swb-between-text, .swb-pair-suffix'),
        element.closest('.swb-hero-content')!.querySelector('.swb-line-slot')!];
      limits = { width: rect.width, obstacles: texts.map(node => {
        const r = node.getBoundingClientRect();
        return { left: r.left - rect.left, right: r.right - rect.left, top: r.top - rect.top, bottom: r.bottom - rect.top };
      }) };
      const measured = JSON.stringify([base, slots, limits]);
      if (measured === geometry) return;
      geometry = measured;
      diagram = layout(rect.width, { baseline: base, headlineSlots: slots });
      if (tracks && elapsed < EXCHANGE_SETTLE_MS && previous) {
        const oldSeats = [...previous.marks, ...previous.headlineSlots];
        const newSeats = [...diagram.marks, ...diagram.headlineSlots];
        for (const [i, track] of tracks) {
          const { from, seat } = cached[i];
          for (const [point, n] of [[track.start, from], [track.end, seat]] as const) {
            point.x += newSeats[n].x - oldSeats[n].x;
            point.y += newSeats[n].y - oldSeats[n].y;
            point.size = baseSize(diagram, sockets[i], n, n === seat ? cycle - 1 : Math.max(0, cycle - 2)).size;
            point.angle = diagram.portAngles[n];
            point.exitAngle = point.headline ? Math.PI / 2 : Math.atan2(diagram.hub.y - point.y, diagram.hub.x - point.x);
          }
          track.bow.x *= diagram.hub.x / previous.hub.x;
          track.bow.y *= diagram.depth / previous.depth;
          track.rim = undefined;
        }
      }
      baseNow.fill(NaN);
      svg.dataset.layout = diagram.compact ? 'compact' : 'wide';
      hubButton.style.top = `${diagram.hub.y}px`;
      ring.setAttribute('cx', String(diagram.hub.x));
      ring.setAttribute('cy', String(diagram.hub.y));
      cached = targets();
      artifactMarks = null;
      element.dataset.measured = '';
      update();
    }
    const visible = new IntersectionObserver(([entry]) => latest.current.setVisible(entry.isIntersecting));
    const spawn = () => {
      const created = new Worker(new URL('../lib/hero-exchange.worker.ts', import.meta.url), { type: 'module' });
      created.onmessage = (event: MessageEvent<Map<number, Track> | null>) => receive(event.data);
      created.onerror = () => receive(null);
      return created;
    };
    let worker: Worker;
    const post = (pair: HeroPair, resolve: (ready: boolean) => void) => {
      update();
      const saved = { seats, prior, cycle, cached };
      prior = seats;
      seats = exchangeSeats(prior, pair);
      cycle = pair.n;
      cached = targets();
      retargeting = flying().size > 0;
      const job = { ...exchange(), budget: retargeting ? RETARGET_PLAN_MS : STRICT_PLAN_MS };
      ({ seats, prior, cycle, cached } = saved);
      pending = resolve;
      pendingPair = pair;
      pendingGeometry = geometry;
      postedAt = performance.now();
      if (diagram.compact) queueMicrotask(() => receive(flyover(job)));
      else worker.postMessage(job);
    };
    const receive = (plan: Map<number, Track> | null) => {
      if (!pending) return;
      const resolve = pending, pair = pendingPair!;
      prepared = plan && pendingGeometry === geometry ? { plan, at: performance.now(), carried: pendingCarried } : null;
      pending = null;
      pendingGeometry = null;
      if (!prepared && retargeting) deferred = { pair, resolve };
      else {
        element.toggleAttribute('data-flight-unavailable', !prepared);
        element.toggleAttribute('data-flight-flyover', !!prepared && [...prepared.plan.values()].some((track) => track.flyover));
        resolve(!!prepared);
      }
      if (!queued) return;
      deferred?.resolve(false);
      deferred = null;
      const next = queued;
      queued = null;
      prepared = null;
      post(next.pair, next.resolve);
    };
    worker = spawn();
    const gate = latest.current.prepareExchange;
    gate.current = pair => new Promise(resolve => {
      if (!diagram) return resolve(false);
      if (!pending) {
        deferred?.resolve(false);
        deferred = null;
        return post(pair, resolve);
      }
      queued?.resolve(false);
      queued = { pair, resolve };
      if (performance.now() - postedAt < SUPERSEDE_AFTER_MS) return;
      worker.terminate();
      worker = spawn();
      receive(null);
    });

    const down = (event: PointerEvent) => {
      if (!event.isPrimary || event.button !== 0 || gesture.current) return;
      const target = (event.target as Element).closest<HTMLButtonElement>('.swb-node');
      if ((event.target as Element).closest('.swb-hub')) return;
      const index = target ? Number(target.dataset.index) : -1;
      const rect = element.getBoundingClientRect();
      const home = index >= 0 ? centers[index] : { x: 0, y: 0 };
      ignoreClick.current = false;
      gesture.current = {
        id: event.pointerId, index, x: event.clientX, y: event.clientY, moved: false, px: event.clientX, py: event.clientY,
        grabX: event.clientX - rect.left - home.x, grabY: event.clientY - rect.top - home.y, homeX: home.x, homeY: home.y, trail: [],
      };
      target?.setPointerCapture(event.pointerId);
    };
    const move = (event: PointerEvent) => {
      const drag = gesture.current;
      if (!drag || event.pointerId !== drag.id) return;
      const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
      if (!drag.moved) {
        if (event.pointerType === 'touch' && Math.abs(dy) >= 8 && Math.abs(dy) >= Math.abs(dx)) {
          gesture.current = null;
          return;
        }
        if (event.pointerType === 'touch' ? Math.abs(dx) < 8 || Math.abs(dx) <= Math.abs(dy) : Math.hypot(dx, dy) < (drag.index < 0 ? 8 : 4)) return;
        drag.moved = true;
        if (drag.index < 0) element.setPointerCapture(event.pointerId);
        element.dataset.dragging = String(drag.index);
        latest.current.setHeld(true);
        latest.current.interact();
        setPreview(null);
      }
      drag.px = event.clientX;
      drag.py = event.clientY;
      drag.trail.push({ t: event.timeStamp, x: event.clientX, y: event.clientY });
      while (drag.trail.length > 2 && event.timeStamp - drag.trail[0].t > 2 * HOLD_MS) drag.trail.shift();
      schedule();
    };
    const release = (event: PointerEvent) => {
      const drag = gesture.current;
      if (!drag || event.pointerId !== drag.id) return;
      ignoreClick.current = drag.moved;
      if (drag.moved) {
        update();
        const recent = drag.trail.filter(({ t }) => event.timeStamp - t <= HOLD_MS);
        const first = recent[0], end = recent.at(-1);
        const span = first && end ? end.t - first.t : 0;
        const velocity = (axis: 'x' | 'y') => span > 0 ? clamp((end![axis] - first[axis]) / span * 1000, -4000, 4000) : 0;
        const point = drag.index < 0 ? pan.current : offsets.current.get(drag.index);
        if (point) {
          point.vx = velocity('x');
          point.vy = drag.index < 0 ? 0 : velocity('y');
        }
        if (latest.current.reduced) {
          Object.assign(pan.current, spring());
          for (const offset of offsets.current.values()) Object.assign(offset, spring());
        }
      }
      gesture.current = null;
      element.removeAttribute('data-dragging');
      if (drag.moved) {
        latest.current.setHeld(false);
        latest.current.interact();
        update();
      }
    };
    const leave = (event: PointerEvent) => {
      if (!gesture.current?.moved) release(event);
    };
    element.addEventListener('pointerdown', down);
    element.addEventListener('pointermove', move);
    element.addEventListener('pointerup', release);
    element.addEventListener('pointercancel', release);
    element.addEventListener('lostpointercapture', release);
    element.addEventListener('pointerleave', leave);

    const observer = new ResizeObserver(resize);
    invalidate.current = update;
    visible.observe(element);
    observer.observe(element);
    observer.observe(baseline.parentElement!);
    observer.observe(element.querySelector('.swb-hero-heading')!);
    headingSlots.forEach(node => observer.observe(node));
    document.fonts.ready.then(resize);
    resize();
    return () => {
      disposed = true;
      worker.terminate();
      pending?.(false);
      queued?.resolve(false);
      deferred?.resolve(false);
      gate.current = null;
      invalidate.current = null;
      cancelAnimationFrame(frame);
      observer.disconnect();
      visible.disconnect();
      packet.remove();
      element.removeEventListener('pointerdown', down);
      element.removeEventListener('pointermove', move);
      element.removeEventListener('pointerup', release);
      element.removeEventListener('pointercancel', release);
      element.removeEventListener('lostpointercapture', release);
      element.removeEventListener('pointerleave', leave);
    };
  }, []);

  const keyboard = (event: KeyboardEvent<HTMLButtonElement>, ring: number, index: number) => {
    const direction = event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1
      : event.key === 'ArrowLeft' || event.key === 'ArrowUp' ? -1 : 0;
    if (!direction) return;
    event.preventDefault();
    const next = (index + direction + rings[ring].length) % rings[ring].length;
    board.current?.querySelector<HTMLButtonElement>(`[data-ring="${ring}"][data-ring-index="${next}"]`)?.focus();
    motion.interact();
  };

  return (
    <figure className="swb-hero" aria-label={label}>
      <div ref={board} className="swb-board"
        onDragStart={event => event.preventDefault()}
        onKeyDown={event => { if (event.key === 'Escape') motion.clear(); }}>
        {children}
        <svg className="swb-board-art" aria-hidden="true">
          {sockets.map(kind => <path key={kind} data-cord="" data-mark={kind} fill="none" strokeLinecap="round" vectorEffect="non-scaling-stroke" />)}
          {sockets.map(kind => <circle key={kind} data-port={kind} />)}
          <circle data-hub-ring="" />
        </svg>
        {artifacts.map(name => <span key={name} data-artifact={name} className="swb-artifact" aria-hidden="true" />)}
        <button type="button" className="swb-hub" aria-label="SwB" onClick={motion.clear}>SwB</button>
        {rings.map((ring, group) => ring.map((kind, index) => {
          const global = group ? rings[0].length + index : index;
          const live = motion.pair.a === kind ? 'a' : motion.pair.b === kind ? 'b' : undefined;
          return (
            <button key={kind} type="button" className="swb-node" data-app={kind}
              data-index={global} data-ring={group} data-ring-index={index}
              data-live={live} aria-label={heroNames[kind]} aria-pressed={!!live}
              data-preview={kind === preview ? motion.nextSlot : undefined}
              tabIndex={focus[group] === index ? 0 : -1}
              onPointerEnter={event => {
                if (event.pointerType !== 'mouse' || gesture.current?.moved) return;
                setPreview(kind);
                motion.interact();
              }}
              onPointerLeave={() => setPreview(current => current === kind ? null : current)}
              onFocus={event => {
                setFocus(current => current.map((value, i) => i === group ? index : value));
                if (event.currentTarget.matches(':focus-visible')) setPreview(kind);
              }}
              onBlur={() => setPreview(current => current === kind ? null : current)}
              onKeyDown={event => keyboard(event, group, index)}
              onClick={event => {
                if (event.detail && ignoreClick.current) return;
                setPreview(kind);
                motion.choose(kind);
              }}>
              <MarkTile kind={kind} />
              <span className="swb-node-label" aria-hidden="true">{heroNames[kind]}</span>
            </button>
          );
        }))}
      </div>
    </figure>
  );
}

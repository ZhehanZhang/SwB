'use client';

import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import { baseSize, clamp, cordControl, cordPath, ease, exchangeSeats, hash, initialSeats, integrate, layout, mix, rings, sockets, spring,
  terminals, type Diagram, type LaneLimits, type Slot, type Spring } from '@/lib/hero-diagram';
import { flightAt, type Flight, type FlightPose, type Track } from '@/lib/hero-exchange';
import { heroNames, PAIR_LEG_MS, PAIR_MARK_MS, PAIR_PULSE_MS, type HeroApp } from '@/lib/live';
import { useHeroMotion } from './hero-motion';
import { MarkTile } from './mark-tile';

const artifacts = ['check', 'note', 'file', 'bubble'];
const initialPhase = sockets.map(kind => hash(kind) * Math.PI * 2);
const periods = sockets.map(kind => 6000 + 3000 * hash(kind, -1));
const tone = (side: number) => side === 20 ? 'var(--cord-intake)' : side === 21 ? 'var(--cord-route)' : 'var(--cord-idle)';

export function SwitchboardHero({ label, children }: { label: string; children: ReactNode }) {
  const motion = useHeroMotion();
  const latest = useRef(motion);
  const board = useRef<HTMLDivElement>(null);
  const invalidate = useRef<(() => void) | null>(null);
  const pan = useRef(spring());
  const offsets = useRef(new Map<number, Spring>());
  const gesture = useRef<{ id: number; index: number; x: number; y: number; moved: boolean } | null>(null);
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
    let prepared: Map<number, Track> | null = null;
    let pending: ((ready: boolean) => void) | null = null;
    let pendingGeometry: string | null = null, geometry = '';
    let artifactMarks: number[] | null = null;
    let disposed = false;

    function targets() {
      const positions = [...diagram.marks, ...diagram.headlineSlots];
      const angles = diagram.portAngles;
      return sockets.map(kind => {
        const seat = seats.indexOf(kind), from = prior.indexOf(kind);
        const dest = positions[seat], origin = positions[from];
        const size = baseSize(diagram, kind, seat, latest.current.reduced ? 0 : cycle - 1);
        const old = baseSize(diagram, kind, from, latest.current.reduced ? 0 : Math.max(0, cycle - 2));
        return { seat, from, dest, origin, size, old, angle: angles[seat], previousAngle: angles[from] };
      });
    }

    function restPose(index: number, time: number, sizeProgress: number): FlightPose {
      const { seat, from, dest, size, old, angle } = cached[index], live = seat >= 20;
      const wave = latest.current.reduced ? 0 : Math.sin(time / periods[index] * Math.PI * 2 + initialPhase[index]);
      const radius = Math.hypot(dest.x - diagram.hub.x, dest.y - diagram.hub.y) || 1;
      const drift = live ? 0 : 3 * wave / radius;
      return {
        x: dest.x + (dest.x - diagram.hub.x) * drift,
        y: dest.y + (dest.y - diagram.hub.y) * drift,
        size: live ? size.size : clamp(mix(old.size, size.size, from === seat ? sizeProgress : 1) * (1 + .04 * wave), size.min, size.max),
        headline: Number(live), angle,
      };
    }

    function exchange() {
      const moving: Flight[] = [];
      cached.forEach(({ seat, from, origin, old, previousAngle }, i) => {
        if (from === seat) return;
        const end = restPose(i, clock, 0);
        const start = lastPoses[i] ?? { ...origin, size: old.size, headline: Number(from >= 20), angle: previousAngle };
        moving.push({ index: i, start, end });
      });
      return { moves: moving, hub: diagram.hub, limits, fixed: lastPoses };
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
      const { pair, running, reduced, phase } = latest.current;
      const dt = running && last ? Math.max(0, now - last) : 0;
      last = running ? now : 0;
      if (cycle === pair.n && !pending) clock += tracks ? clamp(elapsed + dt - PAIR_MARK_MS, 0, dt) : dt;
      elapsed += dt;
      if (cycle !== pair.n) {
        prior = seats;
        seats = exchangeSeats(seats, pair);
        cycle = pair.n;
        elapsed = 0;
        cached = targets();
        tracks = prepared;
        prepared = null;
        artifactMarks = null;
      }
      const active = !reduced && (phase === 'draw' || !!tracks && elapsed < PAIR_MARK_MS);
      const progress = active ? ease(clamp(elapsed / PAIR_MARK_MS)) : 1;
      const resizeProgress = active ? ease(clamp((elapsed - PAIR_MARK_MS) / (800 - PAIR_MARK_MS))) : 1;
      const delivery = elapsed - PAIR_MARK_MS;
      const stage = !active ? 'still' : delivery < 0 ? 'lift' : delivery < PAIR_LEG_MS ? 'packet-a'
        : delivery < PAIR_LEG_MS + PAIR_PULSE_MS ? 'hub'
        : delivery < 2 * PAIR_LEG_MS + PAIR_PULSE_MS ? 'packet-b' : 'still';
      const scale = stage === 'hub' ? 1 + .06 * Math.sin(Math.PI * (delivery - PAIR_LEG_MS) / PAIR_PULSE_MS) : 1;
      const hub = { ...diagram.hub, size: diagram.hub.size * scale };
      hubButton.style.transform = `translate(-50%, -50%) scale(${scale})`;
      ring.setAttribute('r', String(hub.size / 2));
      element.dataset.phase = stage;
      element.toggleAttribute('data-running', running);
      const drag = gesture.current;
      if (!(drag?.moved && drag.index === -1)) integrate(pan.current, dt);
      lastPoses = cached.map(({ seat, from }, i) => {
        const live = seat >= 20;
        const track = stage === 'lift' ? tracks?.get(i) : undefined;
        const pose = track ? flightAt(track, progress) : restPose(i, clock, resizeProgress);
        const { headline } = pose;
        const offset = offsets.current.get(i);
        const held = drag?.moved && drag.index === i;
        if (offset && !held) {
          integrate(offset, dt);
          if (!offset.x && !offset.y && !offset.vx && !offset.vy) offsets.current.delete(i);
        }
        const mark = { ...pose, x: pose.x + pan.current.x * (1 - headline) + (offset?.x ?? 0), y: pose.y + (offset?.y ?? 0),
          size: pose.size * (held ? 1.05 : 1) };
        const node = nodes[i];
        node.style.transform = `translate3d(${mark.x - 24}px, ${mark.y - 24}px, 0) scale(${mark.size / 48})`;
        node.style.setProperty('--label-scale', String(48 / mark.size));
        node.toggleAttribute('data-exchanging', !!track);
        if (live) delete node.dataset.slotIndex;
        else node.dataset.slotIndex = String(seat);
        const { port, hubPoint } = terminals(mark, hub, mark.angle);
        const path = paths[i], dot = ports[i];
        path.setAttribute('d', cordPath(port, hubPoint, hub));
        dot.setAttribute('cx', String(port.x));
        dot.setAttribute('cy', String(port.y));
        const hover = !live && !!node.dataset.preview && (from === seat || progress === 1);
        const color = hover ? 'color-mix(in oklab, var(--cord-intake) 70%, transparent)' :
          from === seat || progress === 1 ? tone(seat) : progress === 0 ? tone(from) :
            `color-mix(in oklab, ${tone(from)}, ${tone(seat)} ${progress * 100}%)`;
        path.style.stroke = dot.style.fill = color;
        path.style.strokeWidth = String(hover ? 1.75 : mix(1.25, 2.5, headline));
        dot.setAttribute('r', String(mix(2.5, 4, headline)));
        return pose;
      });
      artifactMarks ??= assignArtifacts();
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
        const t = leg === 0 ? delivery / PAIR_LEG_MS : 1 - (delivery - PAIR_LEG_MS - PAIR_PULSE_MS) / PAIR_LEG_MS;
        const point = path.getPointAtLength(path.getTotalLength() * clamp(t));
        packet.setAttribute('cx', String(point.x));
        packet.setAttribute('cy', String(point.y));
        packet.dataset.leg = String(leg);
        if (!packet.isConnected) svg.appendChild(packet);
      } else packet.remove();
      frame = running ? requestAnimationFrame(render) : 0;
    }

    function update() {
      cancelAnimationFrame(frame);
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
      if (tracks && elapsed < PAIR_MARK_MS && previous) {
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
    const worker = new Worker(new URL('../lib/hero-exchange.worker.ts', import.meta.url), { type: 'module' });
    const receive = (plan: Map<number, Track> | null) => {
      if (!pending) return;
      prepared = pendingGeometry === geometry ? plan : null;
      element.toggleAttribute('data-flight-unavailable', !prepared);
      pending(!!prepared);
      pending = null;
      pendingGeometry = null;
    };
    worker.onmessage = (event: MessageEvent<Map<number, Track> | null>) => receive(event.data);
    worker.onerror = () => receive(null);
    const gate = latest.current.prepareExchange;
    gate.current = async pair => {
      if (!diagram || pending) return false;
      update();
      if (tracks && elapsed < PAIR_MARK_MS) return false;
      const saved = { seats, prior, cycle, cached };
      prior = seats;
      seats = exchangeSeats(prior, pair);
      cycle = pair.n;
      cached = targets();
      const job = exchange();
      ({ seats, prior, cycle, cached } = saved);
      return new Promise(resolve => {
        pending = resolve;
        pendingGeometry = geometry;
        worker.postMessage(job);
      });
    };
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
      gate.current = null;
      invalidate.current = null;
      cancelAnimationFrame(frame);
      observer.disconnect();
      visible.disconnect();
      packet.remove();
    };
  }, []);

  const clear = () => {
    setPreview(null);
    motion.clear();
  };

  const start = (event: PointerEvent<HTMLDivElement>) => {
    if (!event.isPrimary || event.button !== 0 || gesture.current) return;
    const target = (event.target as Element).closest<HTMLButtonElement>('.swb-node');
    if ((event.target as Element).closest('.swb-hub')) return;
    const index = target ? Number(target.dataset.index) : -1;
    ignoreClick.current = false;
    gesture.current = { id: event.pointerId, index, x: event.clientX, y: event.clientY, moved: false };
  };

  const move = (event: PointerEvent<HTMLDivElement>) => {
    const drag = gesture.current;
    if (!drag || event.pointerId !== drag.id) return;
    const dx = event.clientX - drag.x;
    const dy = event.clientY - drag.y;
    if (!drag.moved) {
      if (event.pointerType === 'touch' && Math.abs(dy) >= 8 && Math.abs(dy) >= Math.abs(dx)) {
        gesture.current = null;
        return;
      }
      if (event.pointerType === 'touch' ? Math.abs(dx) < 8 || Math.abs(dx) <= Math.abs(dy) : Math.hypot(dx, dy) < 8) return;
      drag.moved = true;
      event.currentTarget.setPointerCapture(event.pointerId);
      event.currentTarget.dataset.dragging = String(drag.index);
      motion.setHeld(true);
      motion.interact();
      setPreview(null);
    }

    const point = drag.index < 0 ? pan.current : offsets.current.get(drag.index) ?? spring();
    point.x = Math.max(-120, Math.min(120, dx));
    point.y = drag.index < 0 ? 0 : clamp(dy, -120, 120);
    point.vx = point.vy = 0;
    if (drag.index >= 0) offsets.current.set(drag.index, point);
    invalidate.current?.();
  };

  const release = (event: PointerEvent<HTMLDivElement>) => {
    const drag = gesture.current;
    if (!drag || event.pointerId !== drag.id) return;
    gesture.current = null;
    ignoreClick.current = drag.moved;
    event.currentTarget.removeAttribute('data-dragging');
    if (drag.moved) {
      if (motion.reduced) {
        Object.assign(pan.current, spring());
        for (const point of offsets.current.values()) Object.assign(point, spring());
      }
      motion.setHeld(false);
      motion.interact();
      invalidate.current?.();
    }
  };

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
      <div ref={board} className="swb-board" onPointerDown={start} onPointerMove={move}
        onDragStart={event => event.preventDefault()}
        onPointerUp={release} onPointerCancel={release}
        onLostPointerCapture={event => { if (event.target === event.currentTarget) release(event); }}
        onPointerLeave={event => { if (!gesture.current?.moved) release(event); }}
        onKeyDown={event => { if (event.key === 'Escape') clear(); }}>
        {children}
        <svg className="swb-board-art" aria-hidden="true">
          {sockets.map(kind => <path key={kind} data-cord="" data-mark={kind} fill="none" strokeLinecap="round" vectorEffect="non-scaling-stroke" />)}
          {sockets.map(kind => <circle key={kind} data-port={kind} />)}
          <circle data-hub-ring="" />
        </svg>
        {artifacts.map(name => <span key={name} data-artifact={name} className="swb-artifact" aria-hidden="true" />)}
        <button type="button" className="swb-hub" aria-label="SwB" onClick={clear}>SwB</button>
        {rings.map((ring, group) => ring.map((kind, index) => {
          const global = group ? rings[0].length + index : index;
          const live = motion.pair.a === kind ? 'a' : motion.pair.b === kind ? 'b' : undefined;
          const primed = motion.picked === kind;
          return (
            <button key={kind} type="button" className="swb-node" data-app={kind}
              data-index={global} data-ring={group} data-ring-index={index}
              data-live={live} aria-label={heroNames[kind]} aria-pressed={!!live || primed}
              data-preview={primed ? 'a' : kind === preview ? motion.picked ? 'b' : 'a' : undefined}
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

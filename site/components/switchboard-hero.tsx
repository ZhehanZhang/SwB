'use client';

import { useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from 'react';
import { baseSize, clamp, cordPath, ease, exchangeLanes, exchangeSeats, hash, initialSeats, integrate, layout, mix, rings, sockets, spring,
  terminals, type Diagram, type LaneLimits, type Pose, type Slot, type Spring } from '@/lib/hero-diagram';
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
    let lastPoses: Pose[] = [];
    let fromPoses: Pose[] = [];
    let disposed = false;

    function targets() {
      return sockets.map(kind => {
        const seat = seats.indexOf(kind), from = prior.indexOf(kind);
        const dest = seat < 20 ? diagram.marks[seat] : diagram.headlineSlots[seat - 20];
        const origin = from < 20 ? diagram.marks[from] : diagram.headlineSlots[from - 20];
        const size = baseSize(diagram, kind, seat, latest.current.reduced ? 0 : cycle - 1);
        const old = baseSize(diagram, kind, from, latest.current.reduced ? 0 : Math.max(0, cycle - 2));
        let lane = { x: 0, y: 0 };
        if (seat !== from) {
          const fanSlot = seat < 20 ? seat : from;
          const fan = fanSlot < 20 ? { ...diagram.marks[fanSlot], size: diagram.ranges[fanSlot < 14 ? 0 : 1][1] }
            : diagram.headlineSlots[from - 20];
          const headline = diagram.headlineSlots[(seat >= 20 ? seat : from) - 20];
          const lanes = exchangeLanes(fan, headline, diagram.hub, limits);
          lane = seat >= 20 ? lanes.outward : lanes.inward;
        }
        return { seat, from, dest, origin, size, old, lane };
      });
    }

    function render(now: number) {
      const { pair, running, reduced, phase } = latest.current;
      const dt = running && last ? Math.max(0, now - last) : 0;
      last = running ? now : 0;
      clock += dt;
      elapsed += dt;
      if (cycle !== pair.n) {
        prior = seats;
        seats = exchangeSeats(seats, pair);
        fromPoses = lastPoses;
        cycle = pair.n;
        elapsed = 0;
        cached = targets();
      }
      const active = !reduced && phase === 'draw';
      const progress = active ? ease(clamp(elapsed / PAIR_MARK_MS)) : 1;
      const resizeProgress = active ? ease(clamp(elapsed / 800)) : 1;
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
      lastPoses = cached.map(({ seat, from, dest, origin, size, old, lane }, i) => {
        const live = seat >= 20, wasLive = from >= 20;
        const start = fromPoses[i] ?? { ...origin, headline: Number(wasLive), size: old.size };
        const headline = mix(start.headline, Number(live), progress);
        const wave = reduced ? 0 : Math.sin(clock / periods[i] * Math.PI * 2 + initialPhase[i]);
        const newSize = live ? size.size : clamp(mix(old.size, size.size, from === seat ? resizeProgress : 1) * (1 + .04 * wave), size.min, size.max);
        const radius = Math.hypot(dest.x - hub.x, dest.y - hub.y) || 1;
        const drift = live ? 0 : 3 * wave / radius;
        const bow = 4 * progress * (1 - progress);
        const pose = {
          x: mix(start.x, dest.x + drift * (dest.x - hub.x), progress) + bow * lane.x,
          y: mix(start.y, dest.y + drift * (dest.y - hub.y), progress) + bow * lane.y,
          size: from === seat ? newSize : mix(start.size, newSize, progress), headline,
        };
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
        if (live) delete node.dataset.slotIndex;
        else node.dataset.slotIndex = String(seat);
        const { port, hubPoint } = terminals(mark, hub);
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
      const artifactSlots = diagram.compact ? [-1, -1, 3, 10] : [1, 4, 9, 12];
      decorations.forEach((art, i) => {
        if (artifactSlots[i] < 0) { art.hidden = true; return; }
        art.hidden = false;
        const oldMark = prior[artifactSlots[i]], mark = seats[artifactSlots[i]];
        const path = paths[sockets.indexOf(mark)];
        const p = path.getPointAtLength(path.getTotalLength() * .55);
        art.style.transform = `translate(${p.x}px, ${p.y}px) translate(-50%, -50%)`;
        art.style.opacity = oldMark !== mark ? String(progress) : '1';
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
      diagram = layout(rect.width, { baseline: baseline.getBoundingClientRect().top - rect.top, headlineSlots: slots });
      const texts = [...element.querySelectorAll('.swb-between-text, .swb-pair-suffix'),
        element.closest('.swb-hero-content')!.querySelector('.swb-line-slot')!];
      limits = { width: rect.width, obstacles: texts.map(node => {
        const r = node.getBoundingClientRect();
        return { left: r.left - rect.left, right: r.right - rect.left, top: r.top - rect.top, bottom: r.bottom - rect.top };
      }) };
      svg.dataset.layout = diagram.compact ? 'compact' : 'wide';
      hubButton.style.top = `${diagram.hub.y}px`;
      ring.setAttribute('cx', String(diagram.hub.x));
      ring.setAttribute('cy', String(diagram.hub.y));
      fromPoses = [];
      cached = targets();
      element.dataset.measured = '';
      update();
    }
    const visible = new IntersectionObserver(([entry]) => latest.current.setVisible(entry.isIntersecting));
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

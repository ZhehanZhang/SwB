'use client';

import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from 'react';
import { boards, cord, integrate, rings, socketIndex, sockets, spring, type BoardLayout, type Spring } from '@/lib/hero-diagram';
import { heroNames, PAIR_DRAW_MS, PAIR_LEG_MS, PAIR_MARK_MS, PAIR_PULSE_MS, PAIR_RELEASE_MS, type HeroApp, type HeroPair } from '@/lib/live';
import { useHeroMotion } from './hero-motion';
import { MarkTile } from './mark-tile';

const layouts = ['wide', 'compact'] as const;
const range = (value: number) => Math.max(0, Math.min(1, value));
const hasMotion = ({ x, y, vx, vy }: Spring) => x || y || vx || vy;

function Art({ layout, pair, preview, picked }: {
  layout: BoardLayout; pair: HeroPair; preview: HeroApp | null; picked: HeroApp | null;
}) {
  const { width, height, hub } = boards[layout];
  return (
    <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" className="swb-board-art"
      data-layout={layout} aria-hidden="true">
      <g className="swb-fan">
        {sockets.map((socket) => {
          const [x, y] = socket[layout];
          const live = socket.kind === pair.a ? 'a' : socket.kind === pair.b ? 'b' : undefined;
          return <line key={socket.kind} data-app={socket.kind} data-live={live}
            data-preview={socket.kind === picked ? 'a' : socket.kind === preview ? picked ? 'b' : 'a' : undefined}
            x1={hub.x} y1={hub.y} x2={x} y2={y} vectorEffect="non-scaling-stroke" />;
        })}
      </g>
      {([0, 1] as const).map((side) => (
        <g key={side} data-cord-side={side}>
          <path className="swb-transit" data-active="" data-app={side ? pair.b : pair.a}
            d={cord(layout, side ? pair.b : pair.a, side)} pathLength="1" vectorEffect="non-scaling-stroke" />
        </g>
      ))}
      <ellipse className="swb-hub-pulse" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}

export function SwitchboardHero({ label }: { label: string }) {
  const motion = useHeroMotion();
  const motionRef = useRef(motion);
  const board = useRef<HTMLDivElement>(null);
  const invalidate = useRef<(() => void) | null>(null);
  const pan = useRef(spring());
  const draggedNodes = useRef(new Map<number, Spring>());
  const gesture = useRef<{ id: number; index: number; x: number; y: number; moved: boolean } | null>(null);
  const ignoreClick = useRef(false);
  const [preview, setPreview] = useState<HeroApp | null>(null);
  const [focus, setFocus] = useState([0, 0]);

  useLayoutEffect(() => {
    motionRef.current = motion;
    invalidate.current?.();
  }, [motion]);

  useEffect(() => {
    const element = board.current!;
    const heading = element.closest('.swb-hero-content')!.querySelector('.swb-hero-heading')!;
    const hub = element.querySelector<HTMLButtonElement>('.swb-hub')!;
    const marks = [...element.querySelectorAll<HTMLButtonElement>('.swb-node')];
    const media = window.matchMedia('(width < 640px)');
    const diagrams = Object.fromEntries(layouts.map((layout) => {
      const svg = element.querySelector<SVGSVGElement>(`[data-layout="${layout}"]`)!;
      return [layout, {
        fan: [...svg.querySelectorAll<SVGLineElement>('.swb-fan line')],
        cords: [...svg.querySelectorAll<SVGPathElement>('.swb-transit')],
        packet: svg.querySelector<SVGEllipseElement>('.swb-hub-pulse')!,
      }];
    })) as Record<BoardLayout, {
      fan: SVGLineElement[];
      cords: SVGPathElement[];
      packet: SVGEllipseElement;
    }>;
    let bounds = element.getBoundingClientRect();
    let layout: BoardLayout = media.matches ? 'compact' : 'wide';
    let frame = 0;
    let lastTime: number | undefined;
    let phase: string | undefined;
    let pair = 0;
    let elapsed = 0;
    let dirty = true;
    let lastPan = 0;
    let dash = 0;
    let retractFrom = 0;
    let lengths = [0, 0];
    let lastStage: string | undefined;

    const render = (now: number) => {
      const { running, reduced, phase: current, pair: shown } = motionRef.current;
      const stateChanged = phase !== current || pair !== shown.n;
      if (stateChanged) {
        retractFrom = dash;
        phase = current;
        pair = shown.n;
        elapsed = 0;
        dirty = true;
        lastTime = now;
      }
      const delta = lastTime === undefined ? 0 : now - lastTime;
      lastTime = now;
      if (running) elapsed += delta;
      const { width, height } = boards[layout];
      const { fan, cords, packet } = diagrams[layout];
      if (dirty) bounds = element.getBoundingClientRect();
      const sx = width / (bounds.width || width);
      const sy = height / (bounds.height || height);

      const drag = gesture.current;
      if (hasMotion(pan.current) && (!drag?.moved || drag.index !== -1)) integrate(pan.current, delta);
      const offset = pan.current.x;
      const moved = offset !== lastPan;
      lastPan = offset;
      const pairMoved = draggedNodes.current.has(socketIndex.get(shown.a)!) || draggedNodes.current.has(socketIndex.get(shown.b)!);
      for (const [index, spring] of draggedNodes.current) {
        if (!drag?.moved || drag.index !== index) integrate(spring, delta);
      }
      if (moved || dirty || draggedNodes.current.size) {
        sockets.forEach((socket, index) => {
          const point = draggedNodes.current.get(index);
          if (!dirty && !moved && !point) return;
          const [x, y] = socket[layout];
          const dx = offset + (point?.x ?? 0);
          const dy = point?.y ?? 0;
          fan[index].setAttribute('x2', String(x + dx * sx));
          fan[index].setAttribute('y2', String(y + dy * sy));
          marks[index].style.translate = `${dx}px ${dy}px`;
          if (point && !hasMotion(point)) draggedNodes.current.delete(index);
        });
      }

      if (dirty || moved || pairMoved) {
        [shown.a, shown.b].forEach((kind, index) => {
          const moved = draggedNodes.current.get(socketIndex.get(kind)!);
          cords[index].setAttribute('d', cord(layout, kind, index, { x: offset + (moved?.x ?? 0), y: moved?.y ?? 0 }, { x: sx, y: sy }));
          lengths[index] = cords[index].getTotalLength();
        });
        packet.setAttribute('rx', String(6 * sx));
        packet.setAttribute('ry', String(6 * sy));
      }

      const delivery = elapsed - PAIR_MARK_MS - PAIR_DRAW_MS;
      const stage = reduced || current === 'idle' ? 'still'
        : current === 'retract' ? 'retract'
        : elapsed < PAIR_MARK_MS ? 'settle'
        : delivery < 0 ? 'redraw'
        : delivery < PAIR_LEG_MS ? 'packet-a'
        : delivery < PAIR_LEG_MS + PAIR_PULSE_MS ? 'hub'
        : delivery < 2 * PAIR_LEG_MS + PAIR_PULSE_MS ? 'packet-b'
        : 'still';
      const nextDash = stage === 'retract' ? -(range(elapsed / PAIR_RELEASE_MS) ** 2) + retractFrom * (1 - range(elapsed / PAIR_RELEASE_MS))
        : stage === 'settle' ? 1
        : stage === 'redraw' ? (1 - range((elapsed - PAIR_MARK_MS) / PAIR_DRAW_MS)) ** 3
        : 0;
      if (dirty || nextDash !== dash) cords.forEach((path) => path.setAttribute('stroke-dashoffset', String(nextDash)));
      dash = nextDash;
      if (dirty || lastStage !== stage) {
        element.dataset.phase = stage;
        cords.forEach((path) => {
          path.toggleAttribute('data-active', stage !== 'retract');
          path.toggleAttribute('data-retract', stage === 'retract');
        });
        lastStage = stage;
      }
      const leg = stage === 'packet-a' ? 0 : stage === 'packet-b' ? 1 : -1;
      const traveling = running && leg >= 0;
      packet.toggleAttribute('data-flow', traveling);
      cords.forEach((path, index) => path.toggleAttribute('data-flow', traveling && leg === index));
      if (traveling && lengths[leg]) {
        const progress = leg === 0 ? delivery / PAIR_LEG_MS : 1 - (delivery - PAIR_LEG_MS - PAIR_PULSE_MS) / PAIR_LEG_MS;
        const point = cords[leg].getPointAtLength(lengths[leg] * range(progress));
        packet.setAttribute('cx', String(point.x));
        packet.setAttribute('cy', String(point.y));
        packet.setAttribute('data-leg', String(leg));
      }
      if (running && stage === 'hub') {
        const progress = (delivery - PAIR_LEG_MS) / PAIR_PULSE_MS;
        hub.style.scale = String(1 + .06 * Math.sin(Math.PI * progress));
      } else if (hub.style.scale) hub.style.scale = '';
      dirty = false;
      frame = running ? requestAnimationFrame(render) : 0;
    };

    const update = () => {
      cancelAnimationFrame(frame);
      if (!motionRef.current.running || !frame) lastTime = undefined;
      element.toggleAttribute('data-running', motionRef.current.running);
      render(performance.now());
    };
    const resize = () => {
      layout = media.matches ? 'compact' : 'wide';
      bounds = element.getBoundingClientRect();
      dirty = true;
      update();
    };
    const intersection = new IntersectionObserver(([entry]) => motionRef.current.setVisible(entry.isIntersecting));
    const observer = new ResizeObserver(resize);
    invalidate.current = update;
    intersection.observe(element);
    observer.observe(element);
    observer.observe(heading);
    media.addEventListener('change', resize);
    resize();
    return () => {
      invalidate.current = null;
      cancelAnimationFrame(frame);
      intersection.disconnect();
      observer.disconnect();
      media.removeEventListener('change', resize);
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

    const point = drag.index < 0 ? pan.current : draggedNodes.current.get(drag.index) ?? spring();
    point.x = Math.max(-120, Math.min(120, dx));
    if (drag.index < 0) point.y = 0;
    else {
      const layout = window.matchMedia('(width < 640px)').matches ? 'compact' : 'wide';
      const { height, markSizes } = boards[layout];
      const ratio = event.currentTarget.clientHeight / height;
      const y = sockets[drag.index][layout][1] * ratio;
      const radius = markSizes[drag.index < rings[0].length ? 0 : 1] / 2;
      point.y = Math.max(radius - y, Math.min(event.currentTarget.clientHeight - radius - y, dy));
    }
    point.vx = point.vy = 0;
    if (drag.index >= 0) draggedNodes.current.set(drag.index, point);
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
        for (const point of draggedNodes.current.values()) Object.assign(point, spring());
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
      <div ref={board} className="swb-board swb-board-wide" data-pair-phase={motion.phase}
        onPointerDown={start} onPointerMove={move} onPointerUp={release} onPointerCancel={release} onLostPointerCapture={release}
        onPointerLeave={(event) => { if (!gesture.current?.moved) release(event); }}
        onKeyDown={(event) => { if (event.key === 'Escape') clear(); }}>
        {layouts.map((layout) => <Art key={layout} layout={layout} pair={motion.pair} preview={preview} picked={motion.picked} />)}
        <button type="button" className="swb-hub" aria-label="SwB" onClick={clear}>SwB</button>
        {rings.map((ring, group) => ring.map(({ kind, wide, compact }, index) => {
          const global = group === 0 ? index : rings[0].length + index;
          const a = motion.pair.a === kind;
          const b = motion.pair.b === kind;
          const primed = motion.picked === kind;
          return (
            <button key={kind} type="button" className="swb-node" data-app={kind}
              data-index={global} data-ring={group} data-ring-index={index}
              data-live={a ? 'a' : b ? 'b' : undefined} aria-label={heroNames[kind]} aria-pressed={a || b || primed}
              data-preview={primed ? 'a' : kind === preview ? motion.picked ? 'b' : 'a' : undefined}
              data-lift={gesture.current?.moved && gesture.current.index === global ? '' : undefined}
              tabIndex={focus[group] === index ? 0 : -1}
              style={{
                '--wide-x': `${wide[0] / boards.wide.width * 100}%`, '--wide-y': `${wide[1] / boards.wide.height * 100}%`,
                '--compact-x': `${compact[0] / boards.compact.width * 100}%`, '--compact-y': `${compact[1] / boards.compact.height * 100}%`,
              } as CSSProperties}
              onPointerEnter={(event) => {
                if (event.pointerType !== 'mouse' || gesture.current?.moved) return;
                setPreview(kind);
                motion.interact();
              }}
              onPointerLeave={() => setPreview((current) => current === kind ? null : current)}
              onFocus={(event) => {
                setFocus((current) => current.map((value, i) => i === group ? index : value));
                if (event.currentTarget.matches(':focus-visible')) setPreview(kind);
              }}
              onBlur={() => setPreview((current) => current === kind ? null : current)}
              onKeyDown={(event) => keyboard(event, group, index)}
              onClick={(event) => {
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

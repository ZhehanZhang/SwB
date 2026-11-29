'use client';

import { useEffect, useLayoutEffect, useRef, type PointerEvent } from 'react';
import { BOARD, integrate, ROTATION_MS, ROTATION_STEPS, sockets, spring, transit } from '@/lib/hero-diagram';
import { heroApps, PAIR_LEG_MS, PAIR_RELEASE_MS, type HeroApp } from '@/lib/live';
import { useHeroMotion } from './hero-motion';
import { MarkTile } from './mark-tile';

const { width, height, hub } = BOARD;
const appIndex = new Map(heroApps.map(({ kind }, index) => [kind, index]));
const resting = [
  transit({ x: 340, y: -70 }, { x: hub.x - 16, y: hub.y - 16 }),
  transit({ x: 660, y: -70 }, { x: hub.x + 16, y: hub.y - 16 }),
];
const moveLimit = (value: number) => Math.max(-60, Math.min(60, value));
const ease = (value: number) => {
  const t = Math.min(1, Math.max(0, value));
  return t * t * (3 - 2 * t);
};

export function SwitchboardHero({ label }: { label: string }) {
  const motion = useHeroMotion();
  const board = useRef<HTMLDivElement>(null);
  const motionFrame = useRef(motion);
  const paint = useRef<(() => void) | null>(null);
  const offset = useRef(spring());
  const nodeOffsets = useRef<Map<number, ReturnType<typeof spring>>>(new Map());
  const gesture = useRef<{ pointer: number; index: number; x: number; y: number; moved: boolean } | null>(null);
  const hovered = useRef<HeroApp | null>(null);
  const ignoreClick = useRef(false);
  const inside = useRef(false);

  useLayoutEffect(() => {
    motionFrame.current = motion;
    paint.current?.();
  }, [motion]);

  useEffect(() => {
    const element = board.current!;
    const root = element.closest('.swb-hero-content')!;
    const scene = element.querySelector<HTMLElement>('.swb-scene')!;
    const fan = [...scene.querySelectorAll<SVGLineElement>('.swb-fan line')];
    const marks = [...scene.querySelectorAll<HTMLButtonElement>('.swb-node')];
    const cords = [...scene.querySelectorAll<SVGPathElement>('.swb-transit')];
    const retracted = [...scene.querySelectorAll<SVGPathElement>('.swb-retract')];
    const jacks = [...scene.querySelectorAll<SVGEllipseElement>('.swb-jack')];
    const rotor = scene.querySelector<SVGGElement>('.swb-rotation')!;
    const packet = scene.querySelector<SVGEllipseElement>('.swb-hub-pulse')!;
    let lastTime: number | null = null;
    let phase = 0;
    let rotation = 0;
    let frame = 0;
    let lastPair: number | undefined;
    let lastActive: boolean | undefined;
    let flowing = -1;
    let cable = resting;
    let outgoing = resting;
    let outgoingStart = 1;
    let outgoingNow = 0;
    let lastDraw = -1;
    let readAnchors = true;
    let lastTone = -1;
    let lastSceneX = 0;
    let lastSceneY = 0;
    const movingNodes = nodeOffsets.current;
    const diagram = offset.current;
    let bounds = element.getBoundingClientRect();
    let anchors: HTMLElement[] = [];

    const render = (now: number) => {
      const { pair, active, previous, reduced, running } = motionFrame.current;
      const newPair = lastPair !== pair.n;
      const newPhase = newPair || lastActive !== active;
      if (newPhase) {
        if (lastActive && lastDraw > 0) {
          outgoing = cable;
          outgoingStart = lastDraw;
        } else {
          outgoingStart = outgoingNow;
        }
        lastPair = pair.n;
        lastActive = active;
        phase = 0;
        lastTime = now;
        if (newPair) anchors = [...root.querySelectorAll<HTMLElement>('.swb-chip-on .swb-chip-mark')];
      }
      const delta = lastTime === null ? 0 : now - lastTime;
      lastTime = now;
      if (running) {
        phase += delta;
        rotation = (rotation + delta) % ROTATION_MS;
      }
      if (reduced && rotation !== 0) rotation = 0;
      const tone = Math.floor(rotation / (ROTATION_MS / 8 / ROTATION_STEPS));
      if (tone !== lastTone) {
        rotor.setAttribute('data-tone', String(tone % ROTATION_STEPS));
        lastTone = tone;
      }
      if (running || reduced) rotor.setAttribute('transform', `rotate(${rotation * 360 / ROTATION_MS} ${hub.x} ${hub.y})`);
      element.toggleAttribute('data-running', running);

      const position = (point: ReturnType<typeof spring>) => {
        if (reduced) Object.assign(point, point.target, { vx: 0, vy: 0 });
        else integrate(point, delta);
      };
      const dirtyScene = diagram.x !== diagram.target.x || diagram.y !== diagram.target.y || diagram.vx || diagram.vy;
      if (dirtyScene) position(diagram);
      if (diagram.x !== lastSceneX || diagram.y !== lastSceneY) {
        scene.style.translate = `${diagram.x}px ${diagram.y}px`;
        lastSceneX = diagram.x;
        lastSceneY = diagram.y;
      }
      for (const [index, point] of movingNodes) {
        position(point);
        marks[index].style.translate = `${point.x}px ${point.y}px`;
        fan[index].setAttribute('x2', String(sockets[index].x + point.x * width / bounds.width));
        fan[index].setAttribute('y2', String(sockets[index].y + point.y * height / bounds.height));
        if (!point.x && !point.y && !point.target.x && !point.target.y) movingNodes.delete(index);
      }

      const moving = dirtyScene || movingNodes.size > 0;
      if (newPhase || readAnchors || moving || (running && active && phase <= 1820)) {
        bounds = element.getBoundingClientRect();
        if (bounds.width && bounds.height && anchors.length === 2) {
          const sx = width / bounds.width;
          const sy = height / bounds.height;
          cable = anchors.map((anchor, index) => {
            const mark = anchor.getBoundingClientRect();
            const x = (mark.left + mark.width / 2 - bounds.left - diagram.x) * sx;
            const y = (mark.bottom + 2 - bounds.top - diagram.y) * sy;
            jacks[index].setAttribute('cx', String(x));
            jacks[index].setAttribute('cy', String(y));
            jacks[index].setAttribute('rx', String(3 * sx));
            jacks[index].setAttribute('ry', String(3 * sy));
            return transit({ x, y }, { x: hub.x + (index ? 15 : -15), y: hub.y - 16 });
          });
          cords[appIndex.get(pair.a)!].setAttribute('d', cable[0].path);
          cords[appIndex.get(pair.b)!].setAttribute('d', cable[1].path);
        }
        readAnchors = false;
      }

      const retracting = !reduced && outgoingStart > 0 && ((!active && phase < PAIR_RELEASE_MS) || (!!previous && phase < PAIR_RELEASE_MS / 2));
      const retractMs = previous ? PAIR_RELEASE_MS / 2 : PAIR_RELEASE_MS;
      const drawAt = phase - (previous && !reduced ? retractMs : 0);
      const draw = reduced ? 1 : ease(drawAt / PAIR_RELEASE_MS);
      if (newPhase || retracting || retracted[0].hasAttribute('data-retract')) {
        outgoingNow = retracting ? outgoingStart * (1 - ease(phase / retractMs)) : 0;
        retracted.forEach((path, index) => {
          path.setAttribute('d', outgoing[index].path);
          path.setAttribute('stroke-dashoffset', String(1 - outgoingNow));
          path.toggleAttribute('data-retract', retracting);
        });
      }
      const [a, b] = [appIndex.get(pair.a)!, appIndex.get(pair.b)!];
      if (newPhase || draw !== lastDraw) {
        for (const index of [a, b]) cords[index].setAttribute('stroke-dashoffset', String(1 - draw));
        jacks.forEach((jack) => jack.toggleAttribute('data-connected', active && draw >= .92));
        lastDraw = draw;
      }
      const travel = (drawAt - PAIR_RELEASE_MS) / PAIR_LEG_MS;
      const inTransit = running && active && travel >= 0 && travel < 2;
      const spoke = inTransit ? (travel < 1 ? a : b) : -1;
      if (flowing !== spoke) {
        cords[flowing]?.removeAttribute('data-flow');
        cords[spoke]?.setAttribute('data-flow', '');
        packet.toggleAttribute('data-flow', inTransit);
        flowing = spoke;
      }
      if (inTransit && bounds.width && bounds.height) {
        const point = travel < 1 ? cable[0].at(travel) : cable[1].at(2 - travel);
        packet.setAttribute('cx', String(point.x));
        packet.setAttribute('cy', String(point.y));
        packet.setAttribute('rx', String(5.5 * width / bounds.width));
        packet.setAttribute('ry', String(5.5 * height / bounds.height));
      }
      if (running) frame = requestAnimationFrame(render);
    };

    const update = () => {
      cancelAnimationFrame(frame);
      const { running } = motionFrame.current;
      if (!running || !frame) lastTime = null;
      frame = 0;
      render(performance.now());
    };
    const view = new IntersectionObserver(([entry]) => motionFrame.current.setVisible(entry.isIntersecting));
    const resize = new ResizeObserver(() => {
      readAnchors = true;
      update();
    });
    paint.current = update;
    resize.observe(root);
    resize.observe(element);
    view.observe(element);
    update();
    return () => {
      paint.current = null;
      cancelAnimationFrame(frame);
      view.disconnect();
      resize.disconnect();
    };
  }, []);

  const hold = () => motion.setHeld(inside.current || !!gesture.current || !!board.current?.querySelector(':focus-visible'));

  const start = (event: PointerEvent<HTMLDivElement>) => {
    if (!event.isPrimary || event.button !== 0 || gesture.current) return;
    const target = (event.target as Element).closest<HTMLButtonElement>('.swb-node');
    const kind = target?.dataset.app as HeroApp | undefined;
    ignoreClick.current = false;
    gesture.current = { pointer: event.pointerId, index: kind ? appIndex.get(kind)! : -1, x: event.clientX, y: event.clientY, moved: false };
    hold();
  };

  const move = (event: PointerEvent<HTMLDivElement>) => {
    const drag = gesture.current;
    if (!drag || drag.pointer !== event.pointerId) return;
    const x = event.clientX - drag.x;
    const y = event.clientY - drag.y;
    if (!drag.moved) {
      if (Math.hypot(x, y) < 5) return;
      drag.moved = true;
      event.currentTarget.setPointerCapture(event.pointerId);
      event.currentTarget.setAttribute('data-dragging', '');
    }
    const point = drag.index < 0 ? offset.current : nodeOffsets.current.get(drag.index) ?? spring();
    point.target = { x: moveLimit(x), y: moveLimit(y) };
    if (drag.index >= 0) nodeOffsets.current.set(drag.index, point);
    if (!motion.running) paint.current?.();
  };

  const release = (event: PointerEvent<HTMLDivElement>) => {
    const drag = gesture.current;
    if (!drag || drag.pointer !== event.pointerId) return;
    gesture.current = null;
    ignoreClick.current = drag.moved;
    event.currentTarget.removeAttribute('data-dragging');
    if (drag.moved) {
      const point = drag.index < 0 ? offset.current : nodeOffsets.current.get(drag.index);
      if (point) point.target = { x: 0, y: 0 };
      if (!motion.running) paint.current?.();
    }
    hold();
  };

  return (
    <figure className="swb-hero" aria-label={label}>
      <div ref={board} className="swb-board swb-board-wide"
        onPointerDown={start} onPointerMove={move} onPointerUp={release} onPointerCancel={release} onLostPointerCapture={release}
        onPointerEnter={(event) => { inside.current = event.pointerType === 'mouse'; hold(); }}
        onPointerLeave={(event) => { inside.current = false; if (!gesture.current?.moved) release(event); hold(); }}
        onFocus={hold} onBlur={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget)) motion.setHeld(inside.current || !!gesture.current);
        }}>
        <div className="swb-scene">
          <svg viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" className="swb-board-art" aria-hidden="true">
            <g className="swb-fan">
              {sockets.map(({ kind, x, y }) => <line key={kind} x1={hub.x} y1={hub.y} x2={x} y2={y} vectorEffect="non-scaling-stroke" />)}
            </g>
            <g className="swb-rotation">
              {Array.from({ length: 12 }, (_, index) => (
                <rect key={index} x={hub.x - 1} y={hub.y - 73} width="2" height="11"
                  transform={`rotate(${index * 30} ${hub.x} ${hub.y})`} />
              ))}
            </g>
            {resting.map(({ path }, index) => <path key={index} className="swb-retract" data-endpoint={index} d={path}
              pathLength="1" vectorEffect="non-scaling-stroke" />)}
            {heroApps.map(({ kind }) => {
              const endpoint = kind === motion.pair.a ? 0 : kind === motion.pair.b ? 1 : undefined;
              return <path key={kind} className="swb-transit" data-app={kind} data-endpoint={endpoint}
                data-active={motion.active && endpoint !== undefined ? '' : undefined}
                d={endpoint === undefined ? undefined : resting[endpoint].path}
                pathLength="1" vectorEffect="non-scaling-stroke" />;
            })}
            {resting.map((_, index) => <ellipse key={index} className="swb-jack" data-endpoint={index} />)}
            <ellipse className="swb-hub-pulse" vectorEffect="non-scaling-stroke" />
          </svg>
          <img className="swb-hub" src="/avatars/swb.png" alt="SwB" draggable={false} />
          {heroApps.map(({ kind, label: name }, index) => {
            const { x, y } = sockets[index];
            const selected = kind === motion.pair.a || kind === motion.pair.b;
            return (
              <button key={kind} type="button" className="swb-node" data-app={kind} aria-label={name} aria-pressed={selected}
                data-endpoint={kind === motion.pair.a ? 0 : kind === motion.pair.b ? 1 : undefined}
                style={{ left: `${x / width * 100}%`, top: `${y / height * 100}%` }}
                onPointerEnter={(event) => {
                  if (event.pointerType !== 'mouse' || gesture.current) return;
                  hovered.current = kind;
                  motion.choose(kind);
                }}
                onPointerLeave={() => { if (hovered.current === kind) hovered.current = null; }}
                onClick={(event) => {
                  if (event.detail && (ignoreClick.current || hovered.current === kind)) return;
                  motion.choose(kind);
                }}>
                <MarkTile kind={kind} />
              </button>
            );
          })}
        </div>
      </div>
    </figure>
  );
}

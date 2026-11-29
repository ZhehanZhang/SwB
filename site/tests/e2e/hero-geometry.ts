import { expect, type Locator } from '@playwright/test';

export const heroBoard = '.swb-board';
export const heroArt = '.swb-board-art';
export const heroCord = 'path[data-cord][data-mark]';
export const lineSlot = '.swb-line-slot[data-line-turn]';

type Box = { left: number; top: number; right: number; bottom: number };
type Circle = { x: number; y: number; size: number };

export function circleGap({ x, y, size }: Circle, { left, top, right, bottom }: Box) {
  return Math.hypot(Math.max(left - x, 0, x - right), Math.max(top - y, 0, y - bottom)) - size / 2;
}

export function inlineTextBaseline(node: Element) {
  const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT, {
    acceptNode: (text) => text.textContent?.trim() && !text.parentElement?.closest('svg') ?
      NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT,
  });
  const text = walker.nextNode()!;
  const range = document.createRange();
  range.selectNode(text);
  const style = getComputedStyle(text.parentElement!);
  const context = document.createElement('canvas').getContext('2d')!;
  context.font = [style.fontWeight, style.fontSize, style.fontFamily].join(' ');
  return range.getBoundingClientRect().bottom - context.measureText(text.textContent!).fontBoundingBoxDescent;
}

export function measureBoard(board: Locator, clearance = false) {
  return board.evaluate((root, checkClearance) => {
    const svg = root.querySelector<SVGSVGElement>('.swb-board-art')!;
    const boardRect = root.getBoundingClientRect();
    const hub = root.querySelector('.swb-hub')!;
    const nodes = [...root.querySelectorAll<HTMLElement>('.swb-node[data-app]')];
    const paths = [...svg.querySelectorAll<SVGPathElement>('path[data-cord][data-mark]')];
    const point = (x: number, y: number) => ({ x, y });
    type Point = ReturnType<typeof point>;
    const distance = (a: Point, b: Point) => Math.hypot(a.x - b.x, a.y - b.y);
    const center = ({ x, y, width, height }: DOMRect) => point(x + width / 2, y + height / 2);
    const hubBox = hub.getBoundingClientRect();
    const hubCenter = center(hubBox);
    const ringBox = svg.querySelector('circle[data-hub-ring]')!.getBoundingClientRect();
    const marks = nodes.map((node) => {
      const tile = node.querySelector('.swb-mark-tile') ?? node;
      const box = tile.getBoundingClientRect();
      const style = getComputedStyle(tile);
      const nodeStyle = getComputedStyle(node);
      const radius = parseFloat(style.borderRadius) * (style.borderRadius.endsWith('%') ? box.width / 100 : 1);
      return {
        id: node.dataset.app!, side: node.dataset.live ?? null,
        index: node.hasAttribute('data-slot-index') ? Number(node.dataset.slotIndex) : null, center: center(box),
        width: box.width, height: box.height, round: radius >= box.width / 2 - .1,
        opacity: Number(style.opacity) * (tile === node ? 1 : Number(nodeStyle.opacity)),
        z: Number(nodeStyle.zIndex) || 0,
      };
    });
    const slotBoxes = ['a', 'b'].map((side) => document.querySelector(`.swb-slot[data-hero-slot="${side}"]`)!.getBoundingClientRect());
    const baseline = root.querySelector('[data-headline-baseline]')!.getBoundingClientRect().top;
    const boxes = (selector: string) => [...document.querySelectorAll(selector)].flatMap((node) => [...node.getClientRects()])
      .filter(({ width, height }) => width && height).map(({ left, top, right, bottom }) => ({ left, top, right, bottom }));
    const laneObstacles = boxes('#landing-heading .swb-between-text, #landing-heading .swb-pair-suffix, .swb-line-slot');
    const forbidden = checkClearance ? [...laneObstacles, ...boxes('[data-hero-lead-in]')] : [];
    const cords = paths.map((path) => {
      const id = path.dataset.mark!;
      const mark = marks.find((node) => node.id === id)!;
      const dots = svg.querySelectorAll<SVGCircleElement>(`circle[data-port="${id}"]`);
      const dot = dots[0]!;
      const matrix = path.getScreenCTM()!;
      const screen = ({ x, y }: Point) => new DOMPoint(x, y).matrixTransform(matrix);
      const port = new DOMPoint(dot.cx.baseVal.value, dot.cy.baseVal.value).matrixTransform(dot.getScreenCTM()!);
      const length = path.getTotalLength();
      const at = (along: number) => screen(path.getPointAtLength(along));
      const start = at(0);
      const end = at(length);
      const d = path.getAttribute('d')!;
      const command = d.replace(/[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?/gi, '').replace(/[\s,]+/g, '');
      const numbers = d.match(/[+-]?(?:\d+\.?\d*|\.\d+)(?:e[+-]?\d+)?/gi)?.map(Number) ?? [];
      const width = parseFloat(getComputedStyle(path).strokeWidth);
      let textGap = Infinity;
      let markGap = Infinity;
      let near = '';
      let formulaError = null;
      if (command === 'MQ' && numbers.length === 6) {
        const control = screen(point(numbers[2], numbers[3]));
        const mid = point((start.x + end.x) / 2, (start.y + end.y) / 2);
        const dx = end.x - start.x, dy = end.y - start.y;
        const bowX = control.x - mid.x, bowY = control.y - mid.y;
        const chord = Math.hypot(dx, dy);
        const onAxis = Math.abs(start.x - hubCenter.x) < .1 && Math.abs(end.x - hubCenter.x) < .1;
        const wrongSide = (mid.x - hubCenter.x) * bowX < 0 ? Math.abs(bowX) : 0;
        formulaError = onAxis ? distance(control, mid) : Math.max(
          Math.abs(distance(control, mid) - .10 * chord), Math.abs(bowX * dx + bowY * dy) / chord, wrongSide);
      }
      if (checkClearance) {
        const steps = Math.max(1, Math.ceil(length * 2));
        for (let i = 0; i <= steps; i++) {
          const p = at(length * i / steps);
          for (const rect of forbidden) {
            const dx = Math.max(rect.left - p.x, 0, p.x - rect.right);
            const dy = Math.max(rect.top - p.y, 0, p.y - rect.bottom);
            textGap = Math.min(textGap, Math.hypot(dx, dy) - width / 2);
          }
          if (mark.side) continue;
          for (const other of marks) {
            if (other.id === id) continue;
            const gap = distance(p, other.center) - other.width / 2 - width / 2;
            if (gap < markGap) {
              markGap = gap;
              near = other.id;
            }
          }
        }
      }
      const style = getComputedStyle(path);
      const bearing = mark.side ? Math.PI / 2 : Math.atan2(hubCenter.y - mark.center.y, hubCenter.x - mark.center.x);
      return {
        id, d, command, length, formulaError, width, stroke: style.stroke, fill: style.fill,
        live: !!mark.side, opacity: Number(style.opacity), visible: width > 0 && Number(style.opacity) > 0,
        portOpacity: Number(getComputedStyle(dot).opacity),
        linecap: style.strokeLinecap, vectorEffect: style.vectorEffect, dash: style.strokeDasharray,
        portCount: dots.length, portRadius: dot.r.baseVal.value, portColor: getComputedStyle(dot).fill,
        artifactPoint: at(length * .55), portError: distance(start, port),
        bearingError: distance(start, point(mark.center.x + mark.width / 2 * Math.cos(bearing),
          mark.center.y + mark.width / 2 * Math.sin(bearing))),
        markError: Math.abs(distance(start, mark.center) - mark.width / 2),
        hubError: Math.abs(distance(end, hubCenter) - hubBox.width / 2),
        textGap: Number.isFinite(textGap) ? textGap : null, markGap: Number.isFinite(markGap) ? markGap : null, near,
      };
    });
    return {
      svgCount: root.querySelectorAll('.swb-board-art').length,
      layout: svg.dataset.layout ?? '',
      artifactsShown: [...root.querySelectorAll<HTMLElement>('[data-artifact]')].filter((node) => {
        const style = getComputedStyle(node), box = node.getBoundingClientRect();
        return box.width > 0 && box.height > 0 && style.visibility !== 'hidden' && style.display !== 'none' && Number(style.opacity) > 0;
      }).length,
      stray: [...svg.querySelectorAll('path, line, polyline, circle, rect, ellipse, polygon')].filter((shape) =>
        !shape.matches('path[data-cord][data-mark], path[data-slot-cord], circle[data-port], circle[data-hub-ring], .swb-hub-pulse')).map((shape) => shape.outerHTML),
      hubRings: svg.querySelectorAll('circle[data-hub-ring]').length,
      ports: svg.querySelectorAll('circle[data-port]').length,
      packetCount: svg.querySelectorAll('.swb-hub-pulse').length,
      hub: { center: hubCenter, diameter: hubBox.width, height: hubBox.height, baselineGap: hubBox.top - baseline },
      boardOrigin: { x: boardRect.left, y: boardRect.top },
      viewportWidth: document.documentElement.clientWidth,
      laneObstacles,
      ring: { center: center(ringBox), diameter: ringBox.width },
      artifacts: [...root.querySelectorAll('[data-artifact]:not([hidden])')].map((node) => center(node.getBoundingClientRect())),
      marks, cords,
      slots: slotBoxes.map((box) => ({ center: center(box), width: box.width, height: box.height })),
    };
  }, clearance);
}

type Frame = Awaited<ReturnType<typeof measureBoard>>;

export function expectAttached(frame: Frame, at: string) {
  expect(frame.svgCount, at).toBe(1);
  expect(frame.stray, at).toEqual([]);
  expect(frame.hubRings, at).toBe(1);
  expect(Math.abs(frame.hub.diameter - frame.ring.diameter), at).toBeLessThanOrEqual(1);
  expect(Math.hypot(frame.hub.center.x - frame.ring.center.x, frame.hub.center.y - frame.ring.center.y), at).toBeLessThanOrEqual(1);
  expect(frame.ports, at).toBe(22);
  expect(frame.cords, at).toHaveLength(22);
  expect(frame.cords.map(({ id }) => id).sort(), at).toEqual(frame.marks.map(({ id }) => id).sort());
  expect(new Set(frame.cords.map(({ id }) => id)).size, at).toBe(22);
  for (const cord of frame.cords) {
    const label = `${at}: ${cord.id}`;
    expect(cord.command, label).toBe('MQ');
    expect(cord.length, label).toBeGreaterThan(0);
    expect(cord.dash, label).toBe('none');
    expect(cord.portCount, label).toBe(1);
    if (!cord.live && !(frame.layout === 'compact' && cord.visible)) expect(cord.portOpacity, label + ' has no idle port dot').toBe(0);
    if (!cord.live && !cord.visible) continue;
    if (cord.live) expect(cord.portError, label).toBeLessThanOrEqual(1);
    expect(cord.markError, label).toBeLessThanOrEqual(1);
    expect(cord.hubError, label).toBeLessThanOrEqual(1);
  }
}

export function expectClearance(frame: Frame, at: string) {
  for (const { id, near, textGap, markGap, visible } of frame.cords) {
    if (!visible) continue;
    expect(textGap ?? -1, `${at}: ${id} clears the text`).toBeGreaterThan(0);
    if (markGap !== null) expect(markGap, `${at}: ${id} clears ${near}`).toBeGreaterThanOrEqual(frame.layout === 'compact' ? 12 : 6);
  }
}

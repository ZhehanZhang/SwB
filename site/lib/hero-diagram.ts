import { heroApps } from './live';

type Point = { x: number; y: number };
export type Spring = Point & { vx: number; vy: number; target: Point };

export const BOARD = { width: 1000, height: 560, hub: { x: 500, y: 88 } };
export const ROTATION_MS = 20_000;
export const ROTATION_STEPS = 3;

export const sockets = heroApps.map(({ kind }, index) => {
  const outer = index < 13;
  const angle = outer ? (5 + index * 170 / 12) : (10 + (index - 13) * 160 / 8);
  const r = angle * Math.PI / 180;
  return {
    kind,
    x: BOARD.hub.x + Math.cos(r) * (outer ? 445 : 260),
    y: BOARD.hub.y + Math.sin(r) * (outer ? 412 : 245),
  };
});

export const transit = (from: Point, to: Point) => {
  const dy = to.y - from.y;
  const first = from.y + dy * .45;
  const second = from.y + dy * .55;
  return {
    path: `M${from.x} ${from.y} C${from.x} ${first} ${to.x} ${second} ${to.x} ${to.y}`,
    at(t: number) {
      const u = 1 - t;
      const a = u * u * u;
      const b = 3 * u * u * t;
      const c = 3 * u * t * t;
      const d = t * t * t;
      return { x: (a + b) * from.x + (c + d) * to.x, y: a * from.y + b * first + c * second + d * to.y };
    },
  };
};

export function spring() {
  return { x: 0, y: 0, vx: 0, vy: 0, target: { x: 0, y: 0 } };
}

export function integrate(point: Spring, delta: number) {
  const { target } = point;
  if (Math.max(Math.abs(point.x - target.x), Math.abs(point.y - target.y), Math.abs(point.vx), Math.abs(point.vy)) < .05) {
    point.x = target.x;
    point.y = target.y;
    point.vx = point.vy = 0;
    return;
  }
  for (let dt = Math.min(delta / 1000, .032); dt > 0;) {
    const step = Math.min(dt, 1 / 120);
    point.vx += ((target.x - point.x) * 440 - point.vx * 31) * step;
    point.vy += ((target.y - point.y) * 440 - point.vy * 31) * step;
    point.x += point.vx * step;
    point.y += point.vy * step;
    dt -= step;
  }
}

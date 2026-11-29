export type Layout = 'wide' | 'tall';
export type Layer = 0 | 1 | 2;

export const boards = {
  wide: { W: 1000, H: 860, rings: [218, 308, 398], squash: .93, pair: { reach: 300, spread: 16 } },
  tall: { W: 1000, H: 1000, rings: [236, 334, 428], squash: 1, pair: { reach: 268, spread: 21 } },
} as const;

const pattern: Layer[] = [2, 0, 1, 2, 2, 1, 0, 2, 1, 2, 1, 0, 1, 2, 0, 1, 2, 0, 1, 0, 2];
const reachJitter = [.06, -.01, .01, -.04, -.03, .03, -.01, .06, 0, 0, .01, .06, .03, 0, -.05, .01, .02, .06, .05, .06, .04];
const turnJitter = [-2.5, 1.5, .5, -2, -1, -.5, .5, 3.5, -3.5, -1.5, -1.5, 1.5, 1.5, -2, 3, 3.5, -4, -1, 3.5, 1, 3.5];
const TWIST = 16 * Math.PI / 180;

export type Seat<K> = { kind: K; layer: Layer; x: number; y: number; c: [number, number, number, number]; side: 'left' | 'right' };

export function seats<K>(layout: Layout, front: readonly [K, K], layers: readonly (readonly K[])[]) {
  const { W, H, rings, squash, pair: lead } = boards[layout];
  const hx = W / 2, hy = H / 2;
  const at = (kind: K, layer: Layer, degrees: number, reach: number): Seat<K> => {
    const t = degrees * Math.PI / 180, x = hx + reach * Math.cos(t), y = hy + reach * squash * Math.sin(t);
    const dx = x - hx, dy = y - hy, length = Math.hypot(dx, dy), heading = Math.atan2(dy, dx);
    let delta = (dx >= 0 ? 0 : Math.PI) - heading;
    delta = Math.atan2(Math.sin(delta), Math.cos(delta));
    const tangent = heading + Math.sign(delta) * Math.min(Math.abs(delta), TWIST), k = length * .42;
    const c: Seat<K>['c'] = [hx + k * Math.cos(tangent), hy + k * Math.sin(tangent), x - k * Math.cos(tangent), y - k * Math.sin(tangent)];
    return { kind, layer, x, y, c, side: dx < 0 ? 'left' : 'right' };
  };
  const queues = layers.map((list) => [...list]);
  const first = 180 + lead.spread + 18, step = (360 - 2 * lead.spread - 36) / (pattern.length - 1);
  return [
    at(front[0], 1, 180 + lead.spread, lead.reach),
    at(front[1], 1, 180 - lead.spread, lead.reach),
    ...pattern.map((layer, i) => at(queues[layer].shift()!, layer, first + step * i + turnJitter[i], rings[layer] * (1 + reachJitter[i]))),
  ];
}

export function along(layout: Layout, { x, y, c }: { x: number; y: number; c: readonly number[] }, t: number) {
  const { W, H } = boards[layout], u = 1 - t;
  const f = (p0: number, p1: number, p2: number, p3: number) => u * u * u * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t * t * t * p3;
  return { x: f(W / 2, c[0], c[2], x), y: f(H / 2, c[1], c[3], y) };
}

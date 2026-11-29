export type Layout = 'wide' | 'tall';
export type Chip = 'message' | 'doc' | 'check';
type Plan = {
  W: number; H: number; hub: number; cx: number; cy: number; kx: number; rings: number[];
  pair: { reach: number; spread: number; gap: number }; layer: number[]; turn: number[]; reach: number[];
  chips: [slot: number, t: number, look: Chip][];
};

export const plans: Record<Layout, Plan> = {
  wide: { W: 1000, H: 616, hub: 67, cx: 472.46, cy: 0.00, kx: 1.7520, rings: [209.035, 246.203, 278.257], pair: { reach: 191.845, spread: 18.273, gap: 14.196 },
    layer: [2, 1, 0, 2, 0, 1, 1, 2, 2, 0, 2, 1, 0, 2, 2, 2, 1, 0, 1, 2, 2, 2],
    turn: [3.816, 2.022, 0.779, 2.256, -0.404, -2.953, -2.78, -4.683, -5, -5, -3.436, 3.534, 4.746, 3.728, 2.254, 2.54, -0.221, -0.555, 0.295, -2.215, -5, -3.69],
    reach: [0.041, -0.005, 0.037, -0.05, -0.05, 0.05, 0.003, 0.02, 0.05, 0.05, -0.007, 0.05, 0.05, 0.05, -0.016, 0.014, 0.031, -0.036, -0.05, -0.047, 0.039, 0.045],
    chips: [[9, 0.6, 'message'], [22, 0.46, 'doc'], [13, 0.68, 'message'], [2, 0.46, 'check']] },
  tall: { W: 1000, H: 1100, hub: 95, cx: 555.17, cy: 0.00, kx: 0.9794, rings: [297.049, 379.882, 478.564], pair: { reach: 329.627, spread: 13.178, gap: 15.465 },
    layer: [2, 2, 1, 2, 1, 2, 2, 1, 2, 1, 0, 1, 0, 1, 2, 1, 2, 1, 2, 2, 1, 2],
    turn: [3.764, 4.05, 0.884, -0.152, -0.799, -1.41, -0.486, -2.586, -4.048, -5, -2.623, -0.552, 2.645, 5, 2.856, 0.478, -2.346, -1.125, -1.847, -1.053, -1.569, -3.814],
    reach: [-0.027, 0.05, -0.032, 0.005, -0.046, -0.007, 0.031, 0.026, -0.01, -0.005, -0.018, -0.011, 0.012, 0.022, 0.041, 0.025, 0.009, 0.023, 0.01, 0.029, 0.009, -0],
    chips: [[19, 0.52, 'message'], [6, 0.4, 'doc'], [2, 0.5, 'message'], [15, 0.48, 'check']] },
};

export type Seat = { x: number; y: number; layer: number; side: 'left' | 'right'; c: [number, number, number, number, number, number] };

const rad = (degrees: number) => degrees * Math.PI / 180;

export function seats(layout: Layout): Seat[] {
  const { W, H, hub, cx, cy: dy, kx, rings, pair, layer, turn, reach } = plans[layout];
  const cy = H / 2 + dy;
  const spot = (degrees: number, rho: number, ring: number) => ({ x: cx + rho * kx * Math.cos(rad(degrees)), y: cy + rho * Math.sin(rad(degrees)), layer: ring });
  const first = 180 + pair.spread + pair.gap, step = (360 - 2 * (pair.spread + pair.gap)) / (layer.length - 1);
  const marks = [
    spot(180 + pair.spread, pair.reach, -1),
    ...layer.map((ring, i) => spot(first + step * i + turn[i], rings[ring] * (1 + reach[i]), ring)),
    spot(180 - pair.spread, pair.reach, -1),
  ];
  return marks.map(({ x, y, layer: ring }, k) => {
    const a = rad(180 + 7.5 + 360 / marks.length * k), sx = cx + hub * Math.cos(a), sy = cy + hub * Math.sin(a);
    const pull = Math.hypot(x - sx, y - sy) * .4, out = Math.hypot(x - cx, y - cy);
    return { x, y, layer: ring, side: x < cx ? 'left' : 'right',
      c: [sx, sy, sx + pull * Math.cos(a), sy + pull * Math.sin(a), x - pull * (x - cx) / out, y - pull * (y - cy) / out] };
  });
}

export function along({ x, y, c }: Seat, t: number) {
  const u = 1 - t, f = (p0: number, p1: number, p2: number, p3: number) => u * u * u * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t * t * t * p3;
  return { x: f(c[0], c[2], c[4], x), y: f(c[1], c[3], c[5], y) };
}

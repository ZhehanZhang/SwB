import { HERO_INITIAL, type HeroApp, type HeroPair } from './live';

export type Point = { x: number; y: number };
export type Spring = Point & { vx: number; vy: number };
export type Pose = Point & { size: number; headline: number; exitAngle?: number };
export type Slot = Point & { size: number };
export const rings: HeroApp[][] = [
  ['grok', 'grok-bot', 'capy', 'claude-code', 'chatgpt', 'codex', 'gemini', 'amp', 'orca', 'paseo', 'conductor', 'openclaw', 'claude', 'claude-project', 'dots', 'muse'],
  ['discord', 'telegram', 'wechat', 'github', 'webhook', 'slack'],
];
export const sockets = rings.flat();
const initialFan: HeroApp[] = [
  'openclaw', 'dots', 'conductor', 'paseo', 'amp', 'claude-code', 'codex', 'claude-project', 'gemini', 'grok-bot', 'grok', 'orca', 'muse', 'capy',
  'discord', 'wechat', 'webhook', 'github', 'slack', 'telegram',
];
export const initialSeats = [...initialFan, HERO_INITIAL.a, HERO_INITIAL.b];

export function exchangeSeats(previous: HeroApp[], pair: HeroPair) {
  const seats = [...previous];
  for (const [seat, kind] of [[20, pair.a], [21, pair.b]] as const) {
    const vacated = seats.indexOf(kind);
    [seats[vacated], seats[seat]] = [seats[seat], seats[vacated]];
  }
  return seats;
}

export const FLOAT_BREATH = .04;
export const SPOKE_GAP = 8;

export function floatAt(bearing: number, time: number, headline: boolean) {
  const half = headline ? .5 : 1, turn = 2 * Math.PI * time;
  return {
    x: 5 * half * Math.sin(turn / 5200 + bearing),
    y: 4 * half * Math.sin(turn / 7800 + bearing + Math.PI / 2),
    breath: Math.sin(turn / 6500 + bearing),
  };
}

export const clamp = (value: number, low = 0, high = 1) => Math.max(low, Math.min(high, value));
export const mix = (a: number, b: number, progress: number) => a + (b - a) * progress;
export const ease = (progress: number) => progress * progress * (3 - 2 * progress);
const radians = Math.PI / 180;
export function hash(kind: HeroApp, cycle = 0) {
  let value = 2166136261;
  for (const char of `${kind}/${cycle}`) value = Math.imul(value ^ char.charCodeAt(0), 16777619);
  value = Math.imul(value ^ (value >>> 16), 0x85ebca6b);
  return ((value ^ (value >>> 13)) >>> 0) / 0x100000000;
}

type FanSeat = readonly [x: number, y: number, angle: number];
type FanFrame = readonly [width: number, right: readonly FanSeat[]];

const phoneFans: readonly FanFrame[] = [
  [320, [
    [128.73, 0, -56], [128.73, 73.8611, 28.1404], [128.73, 161.5743, 42.3404], [125.2531, 234.8326, 49.4404],
    [74.0473, 252.3417, 68.3837], [48.3627, 285.6887, 77.1541], [19.468, 316.3897, 86.45],
    [84.8177, 15.2345, 9.0977], [131.6134, 120.9934, 35.2404], [91.1511, 215.5422, 59.2663],
  ]],
  [322, [
    [129.6057, 0, -56], [129.5304, 74.8675, 27.2663], [129.6029, 164.1519, 41.4725], [127.0828, 242.5781, 48.5725],
    [75.3291, 259.3972, 67.9366], [49.4859, 294.8655, 76.9173], [20.2877, 327.7181, 86.45],
    [84.9105, 14.9202, 9.0977], [132.2747, 122.4379, 34.3663], [92.4392, 220.684, 58.6729],
  ]],
  [327, [
    [131.995, 0, -56], [131.4396, 70.1378, 29.8307], [131.995, 153.6098, 44.0307], [127.0388, 213.7422, 51.1307],
    [75.0935, 233.1195, 69.1499], [49.8534, 270.0324, 77.4323], [20.7026, 304.026, 86.45],
    [85.164, 13.9722, 9.0975], [133.0922, 112.9374, 36.9307], [90.8074, 192.9383, 60.6959],
  ]],
  [330, [
    [133.4286, 0, -56], [130.9627, 67.1081, 30.8177], [133.4286, 150.9551, 45.0177], [127.1238, 204.6051, 52.1177],
    [75.0969, 224.966, 69.6143], [50.0927, 262.6478, 77.6211], [20.9475, 297.3089, 86.45],
    [85.3099, 13.4081, 9.0977], [133.4369, 109.7428, 37.9177], [90.2106, 184.0234, 61.4997],
  ]],
  [335, [
    [135.8179, 0, -56], [130.7486, 64.2678, 31.4162], [135.8179, 149.714, 45.6162], [132.5179, 208.9722, 52.7162],
    [80.5428, 229.7656, 70.5601], [56.3195, 268.9876, 78.6833], [21.3478, 297.3814, 86.45],
    [85.5306, 12.5619, 9.0985], [134.6855, 107.6736, 38.5162], [94.7957, 187.617, 62.3295],
  ]],
  [340, [
    [138.2071, 0, -56], [130.6843, 61.9689, 31.589], [138.1977, 149.0116, 45.789], [137.7723, 213.3701, 52.889],
    [86.1202, 235.11, 71.0793], [62.6936, 275.8221, 79.35], [21.7524, 291.9569, 86.45],
    [85.7408, 11.7286, 9.0977], [135.9701, 106.1185, 38.689], [99.5324, 191.7999, 62.7007],
  ]],
  [350, [
    [142.9857, 0, -56], [130.7997, 57.9995, 32.2158], [142.9857, 147.8458, 46.4158], [141.5389, 206.3176, 53.5158],
    [89.6247, 229.6927, 71.3148], [66.9737, 272.7507, 79.35], [22.5626, 280.7507, 86.45],
    [86.1161, 10.2284, 9.0977], [138.697, 103.494, 39.3158], [101.7081, 184.2885, 63.2689],
  ]],
  [353, [
    [144.4193, 0, -46.1055], [134.3572, 63.4654, 31.2683], [144.4103, 154.4669, 45.4683], [140.6621, 210.3043, 52.7782],
    [87.3891, 231.2769, 70.9591], [64.0894, 274.5378, 78.9745], [22.7902, 296.3898, 86.45],
    [95.1948, 14.7671, 9.0977], [141.2562, 109.5904, 38.3683], [100.0518, 185.5401, 62.6209],
  ]],
  [355, [
    [145.375, 0, -39.5092], [136.8788, 68.4398, 30.4451], [145.3601, 160.2511, 44.6451], [140.0544, 214.4325, 52.1942],
    [84.7634, 230.7777, 70.7211], [60.9095, 274.1033, 78.6759], [22.9448, 303.6009, 86.45],
    [98.7444, 18.1715, 9.0977], [142.7854, 115.0105, 37.5451], [97.8909, 184.8448, 62.1889],
  ]],
  [357, [
    [146.3307, 0, -32.9128], [139.1849, 73.3669, 30.0705], [146.3149, 165.9604, 44.2705], [139.8126, 219.1232, 51.5992],
    [82.4538, 230.393, 70.5032], [58.0944, 273.8066, 78.406], [23.1016, 308.1759, 86.45],
    [102.8966, 21.8923, 9.0977], [144.2508, 120.3634, 37.1705], [96.0021, 184.2536, 61.7568],
  ]],
  [359, [
    [147.2864, 0, -26.3165], [142.3994, 80.328, 28.906], [147.2584, 173.6677, 43.3606], [138.8459, 224.2392, 50.812], [80.8272, 233.3291, 70.0673], [55.9198, 276.8025, 78.0238], [23.2573, 314.2676, 86.45], [106.5653, 25.9879, 9.0977], [146.1999, 127.7369, 36.006], [94.9084, 186.9931, 61.3248],
  ]],
  [360, [
    [147.7643, -59.4495, -56], [145.7643, -12.1548, -43.8025], [129.0741, 37.2712, 44.3479], [145.7643, 84.3012, 51.3479],
    [113.5258, 151.6219, 65.3479], [103.2108, 200.7546, 72.3479], [23.374, 208.7546, 86.45], [86.8648, 2.5944, -21.1111],
    [96.9968, 83.6608, 58.3479], [45.446, 130.2079, 79.45],
  ]],
  [370, [
    [152.5429, -59.7046, -45.6669], [150.5257, -12.0216, -33.836], [133.1417, 44.2201, 31.4272], [150.5429, 91.8543, 38.4272],
    [122.4759, 163.5782, 64.6364], [103.3187, 210.2998, 71.6364], [23.595, 218.2998, 86.45], [100.4584, 6.6193, -15.2631],
    [101.2121, 87.5892, 49.0126], [46.2203, 135.8054, 79.4223],
  ]],
  [390, [
    [162.1, -70, -24.7106], [157.9063, -21.0884, -17.7106], [148.9517, 52.9679, 3.4329], [160.1, 102.5855, 10.4329],
    [158.2131, 209.4233, 64.8795], [109.5452, 217.4233, 71.8795], [23.9925, 225.4233, 86.45], [123.3266, 11.0673, -3.5671],
    [110.4025, 93.6926, 30.3419], [47.4021, 136.4893, 79.45],
  ]],
  [400, [
    [167.1, -70, -26.5201], [165.1, -21.2163, -19.5201], [152.3004, 52.2964, 2.7151], [165.1, 101.6323, 9.7151],
    [138.6426, 168.1634, 65.4489], [89.8372, 176.1634, 72.4489], [24.0637, 184.1634, 86.45], [125.6333, 10.9403, -4.2849],
    [106.2971, 84.0853, 30.3419], [46.4815, 138.6733, 79.45],
  ]],
  [410, [
    [172.1, -70, -27.638], [170.1, -21.2962, -20.638], [157.8715, 57.3689, 1.3966], [170.1, 106.8384, 8.3966],
    [142.3587, 173.1647, 65.45], [93.5416, 181.1647, 72.45], [24.0534, 189.1647, 86.45], [125.8456, 11.3778, -5.6034],
    [103.5893, 80.9817, 30.3419], [46.4685, 135.8759, 79.45],
  ]],
  [420, [
    [177.1, -69.9999, -27.9983], [175.061, -21.3314, -20.9445], [165.1357, 58.7713, 2.1837], [175.1, 108.5313, 9.1838],
    [144.1084, 171.7035, 65.45], [95.2298, 179.7036, 72.45], [24.0564, 187.7036, 86.45], [130.2312, 11.7559, -4.8163],
    [106.3455, 81.8945, 30.3419], [46.6, 133.6473, 79.45],
  ]],
  [430, [
    [182.1, -70, -28.2274], [180.1, -21.3711, -21.2274], [172.4768, 60.2538, 2.9484], [180.1, 110.1054, 9.9484],
    [145.858, 170.2425, 65.45], [96.9181, 178.2425, 72.45], [24.0594, 186.2425, 86.45], [134.7474, 11.8161, -4.0516],
    [109.1018, 82.8073, 30.3419], [46.7315, 131.4186, 79.45],
  ]],
];

const wideFans: readonly FanFrame[] = [
  [768, [
    [338.7323, -37.9949, -7.1702], [329.5542, 84.7813, 14.8414], [308.2924, 141.0275, 24.5819], [240.1101, 234.3218, 44.3015],
    [193.1848, 271.9349, 54.6096], [104.3411, 318.4726, 74.4257], [36.0733, 328.7142, 84.7727],
    [293.8813, 38.2301, 7.7414], [204.7288, 139.2495, 34.2218], [106.5379, 180.8059, 62.3963],
  ]],
  [900, [
    [403.1604, -45.2217, -7.2803], [384.9195, 107.2173, 15.5979], [355.9481, 160.0195, 24.2062], [259.6695, 254.1097, 44.3803],
    [203.5753, 285.7531, 54.5333], [104.7779, 321.8714, 74.5114], [36.073, 329.0979, 84.7788],
    [293.988, 37.7833, 8.1971], [204.7593, 139.2582, 34.2196], [106.4601, 180.8215, 62.4175],
  ]],
  [1100, [
    [499.6352, -56.0431, -7.4829], [458.6712, 140.6125, 17.0986], [417.4634, 187.2627, 24.1986], [280.1086, 275.0631, 44.4798],
    [213.2829, 299.3795, 54.5333], [105.0262, 324.7559, 74.6016], [36.0728, 329.419, 84.7839],
    [293.8635, 38.5939, 8.4146], [205.2042, 139.011, 34.1181], [106.3284, 180.8601, 62.4553],
  ]],
  [1440, [
    [512.063, -57.4371, -7.5198], [467.5015, 144.4951, 17.2063], [424.1159, 190.9399, 24.3063], [282.0732, 277.2294, 44.5076],
    [214.2222, 300.6958, 54.5335], [105.043, 325.0149, 74.6114], [36.0725, 329.4477, 84.784],
    [293.8749, 38.5876, 8.4403], [205.3141, 138.9527, 34.0895], [106.314, 180.868, 62.4601],
  ]],
];

const fanDepth = (frame: FanFrame) => Math.max(...frame[1].map(([, y]) => y));
export const phoneFanDepth = 'calc(' + phoneFans.slice(1).reduce((sum, high, i) => {
  const low = phoneFans[i];
  const delta = fanDepth(high) - fanDepth(low);
  if (!delta) return sum;
  const slope = Math.abs(delta) / (high[0] - low[0]);
  return sum + ` ${delta < 0 ? '-' : '+'} clamp(0px, (${100 * slope}cqw - ${low[0] * slope}px), ${Math.abs(delta)}px)`;
}, `${fanDepth(phoneFans[0])}px`) + ')';

type Survey = { baseline: number; headlineSlots: [Slot, Slot] };

export function layout(width: number, survey?: Survey) {
  const compact = width < 768;
  const mobileScale = clamp((width - 320) / 70);
  const diameter = compact ? 80 : 104;
  const hub = { x: width / 2, y: (survey?.baseline ?? (compact ? 88 : 142)) + (compact ? 64 : 96) + diameter / 2, size: diameter };
  const frames = compact ? phoneFans : wideFans;
  const upper = clamp(frames.findLastIndex(([at]) => at <= width) + 1, 1, frames.length - 1);
  const [lowWidth, near] = frames[upper - 1], [highWidth, far] = frames[upper];
  const u = clamp((width - lowWidth) / (highWidth - lowWidth));
  const right = near.map(([x, y, angle], i): FanSeat => [
    mix(x, far[i][0], u), mix(y, far[i][1], u), radians * mix(angle, far[i][2], u),
  ]);
  const marks: Point[] = [], portAngles: number[] = [];
  for (const ring of [right.slice(0, 7), right.slice(7)]) {
    for (const [x, y, angle] of ring) {
      marks.push({ x: hub.x - x, y: hub.y + y });
      portAngles.push(Math.PI - angle);
    }
    for (const [x, y, angle] of ring.reverse()) {
      marks.push({ x: hub.x + x, y: hub.y + y });
      portAngles.push(angle);
    }
  }
  const headlineSize = compact ? 44 : 84;
  const headlineSlots = survey?.headlineSlots ?? ([-1, 1] as const).map(side => ({
    x: hub.x + side * (compact ? 125 : 220), y: hub.y - diameter / 2 - (compact ? 80 : 120), size: headlineSize,
  }));
  const [a, b] = headlineSlots.map(({ x, y, size }) => Math.atan2(y + size / 2 - hub.y, x - hub.x));
  const first = Math.min(...right.map(([, , angle]) => angle));
  const gap = 7.25 * radians;
  portAngles.push(Math.max(a, -Math.PI - first + gap), Math.min(b, first - gap));
  const mobileBand = mix(4.25, 4.8, mobileScale);
  const innerMin = compact ? mix(28, 30, mobileScale) : 34;
  const innerMax = compact ? innerMin + mobileBand : 44;
  const outerMin = compact ? innerMax + 4 : 44;
  return { hub, marks, headlineSlots, portAngles, compact, depth: Math.max(...right.map(([, y]) => y)),
    ranges: [[outerMin, compact ? outerMin + mobileBand : 58], [innerMin, innerMax]] };
}

export type Diagram = ReturnType<typeof layout>;

export type Rect = { left: number; top: number; right: number; bottom: number };
export type LaneLimits = { width: number; obstacles: Rect[] };


export function baseSize(diagram: Diagram, kind: HeroApp, slot: number, cycle: number) {
  if (slot >= 20) return { size: diagram.headlineSlots[slot - 20].size, min: 0, max: Infinity };
  const [min, max] = diagram.ranges[slot < 14 ? 0 : 1];
  const band = (max - min - 4.2) / 2;
  const lo = slot % 2 ? max - band : min;
  const hi = lo + band;
  return { size: mix(lo, hi, hash(kind, cycle)), min: lo, max: hi };
}

export function cordControl(port: Point, hubPoint: Point, hub: Point) {
  const dx = hubPoint.x - port.x, dy = hubPoint.y - port.y;
  const mid = { x: (port.x + hubPoint.x) / 2, y: (port.y + hubPoint.y) / 2 };
  let side = Math.sign(mid.x - hub.x) * Math.sign(-dy);
  if (!side && (Math.abs(port.x - hub.x) > .001 || Math.abs(hubPoint.x - hub.x) > .001)) {
    side = port.y < hub.y ? Math.sign(dx) : -Math.sign(dx);
  }
  return { x: mid.x - .1 * side * dy, y: mid.y + .1 * side * dx };
}

export function cordPath(port: Point, hubPoint: Point, hub: Point) {
  const control = cordControl(port, hubPoint, hub);
  return `M${port.x} ${port.y} Q${control.x} ${control.y} ${hubPoint.x} ${hubPoint.y}`;
}

export function terminals(mark: Pose, hub: Slot, angle?: number) {
  const bearing = Math.atan2(hub.y - mark.y, hub.x - mark.x);
  const turn = (Math.PI / 2 - bearing + 3 * Math.PI) % (2 * Math.PI) - Math.PI;
  const exit = mark.exitAngle ?? bearing + turn * mark.headline;
  const port = { x: mark.x + mark.size / 2 * Math.cos(exit), y: mark.y + mark.size / 2 * Math.sin(exit) };
  const radial = angle ?? Math.atan2(port.y - hub.y, port.x - hub.x);
  return { port, hubPoint: { x: hub.x + hub.size / 2 * Math.cos(radial), y: hub.y + hub.size / 2 * Math.sin(radial) } };
}

export function spring(): Spring {
  return { x: 0, y: 0, vx: 0, vy: 0 };
}

export function integrate(point: Spring, delta: number) {
  if (Math.max(Math.abs(point.x), Math.abs(point.y), Math.abs(point.vx), Math.abs(point.vy)) < .05) {
    point.x = point.y = point.vx = point.vy = 0;
    return;
  }
  for (let dt = Math.min(delta / 1000, .032); dt > 0;) {
    const step = Math.min(dt, 1 / 120);
    point.vx += (-point.x * 260 - point.vx * 22) * step;
    point.vy += (-point.y * 260 - point.vy * 22) * step;
    point.x += point.vx * step;
    point.y += point.vy * step;
    dt -= step;
  }
}

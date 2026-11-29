import { expect, test } from '@playwright/test';
import { heroBoard } from './hero-geometry';
import { holdHome } from './hero-seed';

type Disc = { x: number; y: number; r: number };

test.beforeEach(async ({ page }) => {
  await holdHome(page);
});

const limits: Record<number, { ratio: number; depth?: number }> = {
  320: { ratio: 4.55, depth: 337 },
  360: { ratio: 2.54 },
  390: { ratio: 2.63, depth: 300 },
  430: { ratio: 2.51 },
};

for (const width of [320, 360, 390, 430]) {
  test(width + 'px fan has no void larger than the limit and stays within its depth', async ({ page }, info) => {
    test.skip(info.project.name !== '1440', 'Widths are set per test');
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    const board = page.locator(heroBoard);
    await expect(board).toHaveAttribute('data-running', '');
    await expect(board).toHaveAttribute('data-phase', 'still');
    const { fan, others, hub } = await board.evaluate((root) => {
      const disc = (box: DOMRect): Disc => ({ x: box.x + box.width / 2, y: box.y + box.height / 2, r: Math.max(box.width, box.height) / 2 });
      const fan = [...root.querySelectorAll<HTMLElement>('.swb-node[data-app]:not([data-live])')]
        .map((node) => disc((node.querySelector('.swb-mark-tile') ?? node).getBoundingClientRect()));
      const others = [...root.querySelectorAll<HTMLElement>('.swb-artifact')]
        .filter((node) => {
          const style = getComputedStyle(node);
          const box = node.getBoundingClientRect();
          return box.width > 0 && box.height > 0 && style.visibility !== 'hidden' && style.display !== 'none' && Number(style.opacity) > .01;
        })
        .map((node) => disc(node.getBoundingClientRect()));
      return { fan, others, hub: disc(root.querySelector('.swb-hub')!.getBoundingClientRect()) };
    });
    expect(fan).toHaveLength(20);
    const discs = [...fan, ...others, hub];

    const points = fan.flatMap(({ x, y, r }) => Array.from({ length: 48 }, (_, i) => ({
      x: x + r * Math.cos(i * Math.PI / 24), y: y + r * Math.sin(i * Math.PI / 24),
    }))).filter(({ y }) => y >= hub.y);
    const cross = (o: Disc, a: Disc, b: Disc) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
    const sorted = points.map((p) => ({ ...p, r: 0 })).sort((a, b) => a.x - b.x || a.y - b.y);
    const half = (list: Disc[]) => {
      const chain: Disc[] = [];
      for (const p of list) {
        while (chain.length > 1 && cross(chain.at(-2)!, chain.at(-1)!, p) <= 0) chain.pop();
        chain.push(p);
      }
      return chain.slice(0, -1);
    };
    const hull = [...half(sorted), ...half([...sorted].reverse())];
    const inside = (x: number, y: number) => y >= hub.y && hull.every((a, i) => {
      const b = hull[(i + 1) % hull.length];
      return (b.x - a.x) * (y - a.y) - (b.y - a.y) * (x - a.x) >= 0;
    });
    const room = (x: number, y: number) => Math.min(...discs.map((d) => Math.hypot(x - d.x, y - d.y) - d.r));
    const left = Math.min(...hull.map(({ x }) => x)), right = Math.max(...hull.map(({ x }) => x));
    const top = hub.y, bottom = Math.max(...hull.map(({ y }) => y));
    let best = { x: 0, y: 0, r: -Infinity };
    for (let y = top; y <= bottom; y++) for (let x = left; x <= right; x++) {
      if (!inside(x, y)) continue;
      const r = room(x, y);
      if (r > best.r) best = { x, y, r };
    }
    for (let step = 1; step > .01; step /= 2) {
      for (let moved = true; moved;) {
        moved = false;
        for (const [dx, dy] of [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, -1], [1, -1], [-1, 1]]) {
          const x = best.x + dx * step, y = best.y + dy * step;
          const r = inside(x, y) ? room(x, y) : -Infinity;
          if (r > best.r) { best = { x, y, r }; moved = true; }
        }
      }
    }
    const sizes = fan.map(({ r }) => 2 * r).sort((a, b) => a - b);
    const median = (sizes[9] + sizes[10]) / 2;
    const ratio = 2 * best.r / median;
    const depth = Math.max(...fan.map(({ y, r }) => y + r)) - hub.y;
    console.log('NOVOID', width, JSON.stringify({ ratio: +ratio.toFixed(3), void: +(2 * best.r).toFixed(1), median: +median.toFixed(1), depth: +depth.toFixed(1), at: [Math.round(best.x), Math.round(best.y)] }));
    expect(ratio, 'largest empty disc over median mark diameter').toBeLessThanOrEqual(limits[width].ratio);
    if (limits[width].depth) expect(depth, 'fan depth below the hub centre').toBeLessThanOrEqual(limits[width].depth!);
  });
}

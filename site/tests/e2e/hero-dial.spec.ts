import { expect, test, type Page } from '@playwright/test';
import { EXCHANGE_SETTLE_MS } from '../../lib/hero-exchange';
import { PAIR_CYCLE_MS } from '../../lib/live';
import { heroBoard } from './hero-geometry';
import { holdHome, pauseHeroClock, seedHero } from './hero-seed';

const desktop = [[1440, 900], [1280, 800], [1024, 768]] as const;

async function open(page: Page, width: number, height: number) {
  await page.setViewportSize({ width, height });
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await seedHero(page);
  await pauseHeroClock(page);
  await page.goto('/');
  await expect(page.locator(heroBoard)).toHaveAttribute('data-measured', '');
}

const visibleLines = (page: Page) => page.evaluate(() =>
  [...document.querySelectorAll('.swb-board path, .swb-board line, .swb-board polyline')].filter((shape) => !shape.closest('.swb-node')).length);

for (const [width, height] of [...desktop, [390, 844], [320, 640]] as const) {
  test(`${width}x${height} draws no lines at rest and through a switch`, async ({ page }, info) => {
    test.skip(info.project.name !== (width < 768 ? '390' : '1440'), 'This test sets its own viewport');
    await open(page, width, height);
    expect(await visibleLines(page)).toBe(0);
    await page.clock.fastForward(PAIR_CYCLE_MS);
    for (let t = 0; t < EXCHANGE_SETTLE_MS + 1400; t += 120) {
      await page.clock.runFor(120);
      expect(await visibleLines(page), `${t} ms`).toBe(0);
    }
  });
}

for (const [width, height] of desktop) {
  test(`${width}x${height} keeps every mark edge at least 16 px apart`, async ({ page }, info) => {
    test.skip(info.project.name !== '1440', 'This test sets its own desktop viewports');
    await holdHome(page);
    await open(page, width, height);
    const { least, pair } = await page.evaluate(() => {
      const circles = [...document.querySelectorAll<HTMLElement>('.swb-node:not([data-live]), .swb-hub')].map((node) => {
        const r = node.getBoundingClientRect();
        return { id: node.dataset.app ?? 'hub', x: r.left + r.width / 2, y: r.top + r.height / 2, d: r.width };
      });
      let least = Infinity, pair = '';
      circles.forEach((p, i) => circles.slice(i + 1).forEach((q) => {
        const gap = Math.hypot(p.x - q.x, p.y - q.y) - (p.d + q.d) / 2;
        if (gap < least) { least = gap; pair = p.id + '/' + q.id; }
      }));
      return { least, pair };
    });
    expect(least, pair).toBeGreaterThanOrEqual(16);
  });

  test(`${width}x${height} leaves no void inside the field hull wider than 1.2 mark sizes`, async ({ page }, info) => {
    test.skip(info.project.name !== '1440', 'This test sets its own desktop viewports');
    await holdHome(page);
    await open(page, width, height);
    const worst = await page.evaluate(() => {
      const circle = (node: Element) => { const r = node.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, d: r.width }; };
      const marks = [...document.querySelectorAll('.swb-node:not([data-live]), .swb-hub')].map(circle);
      const sorted = [...marks].sort((a, b) => a.x - b.x || a.y - b.y);
      const cross = (o: typeof marks[0], a: typeof marks[0], b: typeof marks[0]) => (a.x - o.x) * (b.y - o.y) - (a.y - o.y) * (b.x - o.x);
      const half = (list: typeof marks) => list.reduce<typeof marks>((hull, p) => {
        while (hull.length >= 2 && cross(hull[hull.length - 2], hull[hull.length - 1], p) <= 0) hull.pop();
        return [...hull, p];
      }, []);
      const lower = half(sorted), upper = half([...sorted].reverse());
      const hull = [...lower.slice(0, -1), ...upper.slice(0, -1)];
      const inset = marks.reduce((sum, { d }) => sum + d, 0) / marks.length / 2;
      const inside = (x: number, y: number) => hull.every((a, k) => {
        const b = hull[(k + 1) % hull.length], length = Math.hypot(b.x - a.x, b.y - a.y);
        return ((b.x - a.x) * (y - a.y) - (b.y - a.y) * (x - a.x)) / length >= inset;
      });
      const xs = hull.map(({ x }) => x), ys = hull.map(({ y }) => y);
      const [left, right, top, bottom] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
      let worst = { ratio: 0, at: '', samples: 0 };
      for (let row = 0; row < 12; row++) for (let col = 0; col < 24; col++) {
        const x = left + (right - left) * (col + .5) / 24, y = top + (bottom - top) * (row + .5) / 12;
        if (!inside(x, y)) continue;
        worst.samples++;
        const ratio = Math.min(...marks.map((m) => Math.max(0, Math.hypot(x - m.x, y - m.y) - m.d / 2) / m.d));
        if (ratio > worst.ratio) worst = { ...worst, ratio, at: Math.round(x) + ',' + Math.round(y) };
      }
      return worst;
    });
    expect(worst.samples).toBeGreaterThan(20);
    expect(worst.ratio, worst.at).toBeLessThanOrEqual(1.2);
  });
}

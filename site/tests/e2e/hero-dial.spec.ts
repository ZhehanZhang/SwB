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

  test(`${width}x${height} leaves no void wider than 1.2 mark sizes`, async ({ page }, info) => {
    test.skip(info.project.name !== '1440', 'This test sets its own desktop viewports');
    await holdHome(page);
    await open(page, width, height);
    const worst = await page.evaluate(() => {
      const circle = (node: Element) => { const r = node.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2, d: r.width, live: node.hasAttribute('data-live') }; };
      const marks = [...document.querySelectorAll('.swb-node, .swb-hub')].map(circle);
      const board = document.querySelector('.swb-board')!.getBoundingClientRect();
      const top = Math.max(...marks.filter(({ live }) => live).map(({ y, d }) => y + d / 2)), width = Math.min(1200, innerWidth - 80), left = (innerWidth - width) / 2;
      let worst = { ratio: 0, at: '' };
      for (let row = 0; row < 4; row++) for (let col = 0; col < 6; col++) {
        const x = left + width * (col + .5) / 6, y = top + (board.bottom - top) * (row + .5) / 4;
        const ratio = Math.min(...marks.map((m) => Math.max(0, Math.hypot(x - m.x, y - m.y) - m.d / 2) / m.d));
        if (ratio > worst.ratio) worst = { ratio, at: Math.round(x) + ',' + Math.round(y) };
      }
      return worst;
    });
    expect(worst.ratio, worst.at).toBeLessThanOrEqual(1.2);
  });
}

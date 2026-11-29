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
  [...document.querySelectorAll<SVGGeometryElement>('.swb-board-art path, .swb-board-art line, .swb-board-art polyline')].filter((shape) => {
    const style = getComputedStyle(shape);
    return style.display !== 'none' && Number(style.opacity) > 0 && parseFloat(style.strokeWidth) > 0;
  }).length);

for (const [width, height] of [...desktop, [390, 844], [320, 640]] as const) {
  test(`${width}x${height} draws ${width < 768 ? 0 : 2} lines at rest and through a switch`, async ({ page }, info) => {
    test.skip(info.project.name !== (width < 768 ? '390' : '1440'), 'This test sets its own viewport');
    await open(page, width, height);
    expect(await visibleLines(page)).toBe(width < 768 ? 0 : 2);
    await page.clock.fastForward(PAIR_CYCLE_MS);
    for (let t = 0; t < EXCHANGE_SETTLE_MS + 1400; t += 120) {
      await page.clock.runFor(120);
      expect(await visibleLines(page), `${t} ms`).toBe(width < 768 ? 0 : 2);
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

  test(`${width}x${height} cords stay pinned through switches and a press`, async ({ page }, info) => {
    test.skip(info.project.name !== '1440', 'This test sets its own desktop viewports');
    await open(page, width, height);
    const read = () => page.locator('[data-slot-cord]').evaluateAll((cords) => cords.map((cord) => cord.getAttribute('d')));
    const pinned = await read();
    expect(pinned.every(Boolean)).toBe(true);
    const widths: number[] = [];
    for (let n = 0; n < 3; n++) {
      if (n === 2) await page.locator('.swb-node:not([data-live])').first().click();
      else await page.clock.fastForward(PAIR_CYCLE_MS);
      for (let t = 0; t < EXCHANGE_SETTLE_MS + 1400; t += 40) {
        await page.clock.runFor(40);
        expect(await read(), `switch ${n} at ${t} ms`).toEqual(pinned);
        widths.push(...await page.locator('[data-slot-cord]').evaluateAll((cords) => cords.map((cord) => parseFloat(getComputedStyle(cord).strokeWidth))));
      }
    }
    expect(Math.min(...widths)).toBeCloseTo(2.5, 1);
    expect(Math.max(...widths)).toBeGreaterThan(3);
    expect(Math.max(...widths)).toBeLessThanOrEqual(3.5 + .01);
  });
}

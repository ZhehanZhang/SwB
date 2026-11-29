import { expect, test } from '@playwright/test';
import { heroBoard } from './hero-geometry';
import { holdHome } from './hero-seed';

test.beforeEach(async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== '390', 'This test sets its own phone viewports');
  await holdHome(page);
});

test('phones show only the live cords, keep 12px between marks, stay centered and never overflow', async ({ page }) => {
  test.setTimeout(240_000);
  const failures: string[] = [];
  for (let width = 320; width <= 767; width += 10) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto('/');
    const board = page.locator(heroBoard);
    await expect(board).toHaveAttribute('data-measured', '');
    const shot = await page.evaluate(() => {
      const root = document.querySelector('.swb-board')!.getBoundingClientRect();
      const cords = [...document.querySelectorAll<SVGPathElement>('[data-cord]')].filter((path) => {
        const style = getComputedStyle(path);
        return Number(style.opacity) > .01 && parseFloat(style.strokeWidth) > .01 && style.display !== 'none';
      }).length;
      const marks = [...document.querySelectorAll<HTMLElement>('.swb-node:not([data-live])')].map((node) => {
        const r = node.querySelector('.swb-mark-tile, img, svg')?.getBoundingClientRect() ?? node.getBoundingClientRect();
        return { x: r.left + r.width / 2, y: r.top + r.height / 2, d: Math.max(r.width, r.height), left: r.left, right: r.right };
      });
      const live = [...document.querySelectorAll<SVGPathElement>('[data-cord]')].filter((path) => Number(getComputedStyle(path).opacity) > .5);
      const svg = document.querySelector('.swb-board-art')!.getBoundingClientRect();
      const samples = live.flatMap((path) => Array.from({ length: 41 }, (_, k) => {
        const p = path.getPointAtLength(path.getTotalLength() * k / 40);
        return { x: p.x + svg.left, y: p.y + svg.top };
      }));
      const hub = document.querySelector('.swb-hub')!.getBoundingClientRect();
      return { cords, samples, marks, hubX: hub.left + hub.width / 2, rootLeft: root.left, width: innerWidth, scroll: document.documentElement.scrollWidth };
    });
    if (shot.cords !== 2) failures.push(width + 'px shows ' + shot.cords + ' cords');
    let gap = Infinity;
    for (const [i, a] of shot.marks.entries()) for (const b of shot.marks.slice(i + 1)) gap = Math.min(gap, Math.hypot(a.x - b.x, a.y - b.y) - (a.d + b.d) / 2);
    if (gap < 12) failures.push(width + 'px edge gap ' + gap.toFixed(2));
    let clear = Infinity;
    for (const m of shot.marks) for (const p of shot.samples) clear = Math.min(clear, Math.hypot(m.x - p.x, m.y - p.y) - m.d / 2);
    if (clear < 12) failures.push(width + 'px live cord passes ' + clear.toFixed(2) + 'px from a mark');
    const left = Math.min(...shot.marks.map((m) => m.left)), right = Math.max(...shot.marks.map((m) => m.right));
    if (Math.abs((left + right) / 2 - shot.width / 2) > 4 || Math.abs(shot.hubX - shot.width / 2) > 1) failures.push(width + 'px is off centre');
    if (left < 0 || right > shot.width || shot.scroll > shot.width) failures.push(width + 'px overflows');
  }
  expect(failures).toEqual([]);
});

for (const [width, height] of [[390, 844], [360, 780]]) {
  test(`${width}x${height} keeps the primary button visible`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto('/');
    await expect(page.locator(heroBoard)).toHaveAttribute('data-measured', '');
    const button = page.locator('.swb-hero-controls a, .swb-hero-controls button').filter({ visible: true }).first();
    const box = (await button.boundingBox())!;
    expect(box.y + box.height).toBeLessThanOrEqual(height);
  });
}

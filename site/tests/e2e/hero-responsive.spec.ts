import { expect, test } from '@playwright/test';
import { expectAttached, expectClearance, heroArt, heroBoard, measureBoard } from './hero-geometry';

for (const path of ['/', '/zh-Hans', '/de', '/ja']) {
  test(`${path} keeps the slots, real marks and controls fitted from 320px to 1600px`, async ({ page }) => {
    test.setTimeout(60_000);
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto(path);
    await page.evaluate(() => document.fonts.ready);
    const heading = page.locator('#landing-heading');
    const art = page.locator(heroArt);
    await expect(heading.locator(':scope > .swb-between-text')).toHaveCount(0);
    await expect(heading.locator('.swb-slot').locator('*')).toHaveCount(0);
    await expect(page.locator(`${heroBoard} .swb-node`)).toHaveCount(22);

    const widths = [...Array.from({ length: 65 }, (_, index) => 320 + 20 * index), 430, 639, 767, 768].sort((a, b) => a - b);
    for (const width of widths) {
      await page.setViewportSize({ width, height: 900 });
      const at = `${path} at ${width}px`;
      await expect(art, at).toHaveAttribute('data-layout', width < 768 ? 'compact' : 'wide');
      const { copy, actions, license, command, row, links, slots, activeMarks, conjunction, suffix, suffixRects } = await heading.evaluate((line) => {
        const box = (node: Element) => node.getBoundingClientRect().toJSON();
        const copy = line.closest('.swb-hero-copy')!;
        const find = (selector: string) => copy.querySelector(selector)!;
        const suffix = line.querySelector('.swb-pair-suffix');
        const suffixRange = document.createRange();
        if (suffix) suffixRange.selectNodeContents(suffix);
        return {
          copy: box(copy), actions: box(find('[data-hero-actions]')), license: box(find('[data-hero-license]')),
          command: box(find('[data-install-chip]')), row: box(find('.swb-hero-controls')),
          links: [...find('[data-hero-actions]').querySelectorAll('a')].map(box),
          slots: [...line.querySelectorAll('.swb-slot')].map(box),
          activeMarks: [...copy.querySelectorAll('.swb-node[data-live] .swb-mark-tile')].map((mark) => ({
            opacity: Number(getComputedStyle(mark).opacity), bounds: box(mark),
          })),
          conjunction: box(line.querySelector('.swb-pair-row .swb-between-text')!),
          suffix: suffix ? box(suffix) : null,
          suffixRects: suffix ? Array.from(suffixRange.getClientRects(), ({ left, right }) => ({ left, right })) : [],
        };
      });
      const centerX = ({ left, right }: { left: number; right: number }) => (left + right) / 2;
      const centerY = ({ top, bottom }: { top: number; bottom: number }) => (top + bottom) / 2;
      expect(links, at).toHaveLength(2);
      if (width >= 768) {
        expect(links[1].left, at).toBeGreaterThan(links[0].right);
        expect(Math.abs(centerY(links[0]) - centerY(links[1])), at).toBeLessThanOrEqual(1);
        expect(command.left, at).toBeGreaterThan(actions.right);
        expect(command.top, at).toBeGreaterThanOrEqual(actions.top);
        expect(command.bottom, at).toBeLessThanOrEqual(actions.bottom);
        expect(license.top, at).toBeGreaterThan(Math.max(actions.bottom, command.bottom));
        expect(Math.abs(centerX({ left: actions.left, right: command.right }) - centerX(license)), at).toBeLessThanOrEqual(1);
      } else {
        expect(links[1].top, at).toBeGreaterThan(links[0].bottom);
        expect(command.top, at).toBeGreaterThan(actions.bottom);
        expect(license.top, at).toBeGreaterThan(command.bottom);
        expect(Math.abs(centerX(command) - width / 2), at).toBeLessThanOrEqual(1);
        for (const item of links) {
          expect(Math.abs(item.left - row.left), at).toBeLessThanOrEqual(1);
          expect(Math.abs(item.right - row.right), at).toBeLessThanOrEqual(1);
        }
      }
      expect(Math.abs(centerX(license) - centerX(copy)), at).toBeLessThanOrEqual(1);
      expect(slots, at).toHaveLength(2);
      const [a, b] = slots;
      const gap = conjunction.left - a.right;
      expect(gap, at).toBeGreaterThan(0);
      expect(Math.abs(gap - (b.left - conjunction.right)), at).toBeLessThanOrEqual(1);
      expect(Math.abs(centerY(a) - centerY(b)), at).toBeLessThanOrEqual(1);
      expect(Math.abs(centerY(a) - centerY(conjunction)), at).toBeLessThanOrEqual(1);
      expect([a.height, b.width, b.height], at).toEqual([a.width, a.width, a.width]);
      expect(activeMarks.map(({ opacity }) => opacity), at).toEqual([1, 1]);
      for (const { bounds } of activeMarks) {
        expect(Math.abs(bounds.width - bounds.height), at).toBeLessThanOrEqual(.1);
        expect(bounds.left, at).toBeGreaterThanOrEqual(0);
        expect(bounds.right, at).toBeLessThanOrEqual(width);
      }
      expect(suffixRects, at).toHaveLength(path === '/zh-Hans' || path === '/ja' ? 1 : 0);
      if (suffix) {
        const followsPair = Math.abs(centerY(suffix) - centerY(b)) <= 1 && suffix.left > b.right;
        expect(followsPair || suffix.top >= b.bottom, at).toBe(true);
      }
      for (const item of [actions, license, command, ...slots, conjunction, ...suffixRects]) {
        expect(item.left, at).toBeGreaterThanOrEqual(copy.left - 1);
        expect(item.right, at).toBeLessThanOrEqual(copy.right + 1);
      }
    }
  });
}

test('the mobile fan stays symmetric, separated and attached through the compact width range', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== '390', 'This test explicitly sets compact viewports');
  test.setTimeout(60_000);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  await page.evaluate(() => document.fonts.ready);
  const board = page.locator(heroBoard);
  await expect(board).toHaveAttribute('data-measured', '');
  const widths = [...Array.from({ length: 23 }, (_, i) => 320 + i * 20), 390, 430, 767].sort((a, b) => a - b);
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    const at = `${width}px`;
    await expect.poll(async () => (await measureBoard(board)).cords.every(({ markError, hubError }) =>
      markError <= 1 && hubError <= 1), { message: at }).toBe(true);
    const frame = await measureBoard(board, true);
    expectAttached(frame, at);
    expectClearance(frame, at);
    expect(Math.abs(frame.hub.center.x - width / 2), at).toBeLessThanOrEqual(1);
    const fan = frame.marks.filter(({ side }) => !side).sort((a, b) => a.index! - b.index!);
    const [outer, inner] = [fan.slice(0, 14), fan.slice(14)];
    expect(outer, at).toHaveLength(14);
    expect(inner, at).toHaveLength(6);
    for (const arc of [outer, inner]) {
      for (let i = 0; i < arc.length / 2; i++) {
        const center = arc[i].center;
        const mirror = arc[arc.length - i - 1].center;
        expect(Math.abs(center.x + mirror.x - 2 * frame.hub.center.x), at).toBeLessThanOrEqual(1);
        expect(Math.abs(center.y - mirror.y), at).toBeLessThanOrEqual(1);
      }
    }
    if (width === 320 || width === 390) {
      const min = width === 320 ? 28 : 30;
      for (const mark of inner) {
        expect(mark.width, `${at}: ${mark.id}`).toBeGreaterThanOrEqual(min - .05);
        expect(mark.width, `${at}: ${mark.id}`).toBeLessThanOrEqual(min + 8.05);
      }
    }
    for (const [i, a] of frame.marks.entries()) {
      const floor = width === 320 ? 28 : width >= 390 ? 30 : null;
      if (floor) expect(a.width, `${at}: ${a.id}`).toBeGreaterThanOrEqual(floor - .05);
      expect(a.center.x - a.width / 2, `${at}: ${a.id} left edge`).toBeGreaterThanOrEqual(-.1);
      expect(a.center.x + a.width / 2, `${at}: ${a.id} right edge`).toBeLessThanOrEqual(width + .1);
      for (const b of frame.marks.slice(i + 1)) {
        const gap = Math.hypot(a.center.x - b.center.x, a.center.y - b.center.y) - (a.width + b.width) / 2;
        expect(gap, `${at}: ${a.id} and ${b.id}`).toBeGreaterThanOrEqual(0);
      }
    }
  }
});

test('the compact fan stays within its depth cap and keeps the primary action above the fold', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== '390', 'This test explicitly sets compact viewports');
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const board = page.locator(heroBoard);
  for (const [width, height] of [[320, 780], [360, 780], [390, 844]]) {
    await page.setViewportSize({ width, height });
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    await expect(board).toHaveAttribute('data-measured', '');
    const at = `${width} × ${height}`;
    if (width === 320) {
      const { hub, marks } = await measureBoard(board);
      const depth = Math.max(...marks.filter(({ side }) => !side).map(({ center, height }) => center.y + height / 2)) - hub.center.y;
      expect.soft(depth, at).toBeLessThanOrEqual(340.1);
    } else {
      const action = page.locator('[data-hero-actions]').getByRole('link', { name: 'Set up with agent' });
      const box = (await action.boundingBox())!;
      expect.soft(await page.evaluate(() => window.scrollY), at).toBe(0);
      expect.soft(box.y, at).toBeGreaterThanOrEqual(0);
      expect.soft(box.y + box.height, at).toBeLessThanOrEqual(height);
    }
  }
});

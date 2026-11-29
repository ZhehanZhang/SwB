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

test('the phone field stays centered, separated and attached through the compact width range', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== '390', 'This test explicitly sets compact viewports');
  test.setTimeout(90_000);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  await page.evaluate(() => document.fonts.ready);
  const board = page.locator(heroBoard);
  await expect(board).toHaveAttribute('data-measured', '');
  const widths = Array.from({ length: 45 }, (_, i) => 320 + i * 10);
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    const at = `${width}px`;
    await expect.poll(async () => (await measureBoard(board)).cords.every(({ visible }) => !visible), { message: at }).toBe(true);
    const frame = await measureBoard(board, true);
    expectAttached(frame, at);
    expectClearance(frame, at);
    expect(frame.layout, at).toBe('compact');
    expect(frame.cords.filter(({ visible }) => visible).map(({ id }) => id), `${at}: phones draw no lines`).toEqual([]);
    expect(frame.ports, at).toBe(22);
    expect(frame.artifactsShown, `${at}: no artifacts`).toBe(0);
    expect(Math.abs(frame.hub.center.x - width / 2), `${at}: centered`).toBeLessThanOrEqual(1);
    const fan = frame.marks.filter(({ side }) => !side).sort((a, b) => a.index! - b.index!);
    expect(fan, at).toHaveLength(20);
    expect(await page.evaluate(() => document.documentElement.scrollWidth), `${at}: no horizontal overflow`).toBeLessThanOrEqual(width);
    for (const [i, a] of frame.marks.entries()) {
      expect(a.center.x - a.width / 2, `${at}: ${a.id} left edge`).toBeGreaterThanOrEqual(-.1);
      expect(a.center.x + a.width / 2, `${at}: ${a.id} right edge`).toBeLessThanOrEqual(width + .1);
      for (const b of frame.marks.slice(i + 1)) {
        if (a.side && b.side) continue;
        const gap = Math.hypot(a.center.x - b.center.x, a.center.y - b.center.y) - (a.width + b.width) / 2;
        expect(gap, `${at}: ${a.id} and ${b.id} edge gap`).toBeGreaterThanOrEqual(a.side || b.side ? 0 : 12 - .05);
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

for (const [width, height] of [[1440, 900], [1280, 800], [1024, 768]]) {
  test(`the primary button is fully visible at ${width} × ${height}`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== '1440', 'This test explicitly sets desktop viewports');
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.setViewportSize({ width, height });
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    await expect(page.locator(heroBoard)).toHaveAttribute('data-measured', '');
    const box = (await page.locator('[data-hero-actions]').getByRole('link', { name: 'Set up with agent' }).boundingBox())!;
    expect(await page.evaluate(() => window.scrollY)).toBe(0);
    expect(box.y).toBeGreaterThanOrEqual(0);
    expect(box.y + box.height).toBeLessThanOrEqual(height);
  });
}

for (const path of ['/', '/zh-Hans', '/de', '/ja']) {
  test(`${path} ends no hero line with a hyphen that is not in the source text`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== '390', 'Hyphenation is checked on phone widths');
    await page.emulateMedia({ reducedMotion: 'reduce' });
    for (const width of [320, 360, 390]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto(path);
      await page.evaluate(() => document.fonts.ready);
      const broken = await page.evaluate(() => {
        const root = document.querySelector('[data-hero-lead-in]')!.parentElement!;
        const found: string[] = [];
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        for (let node = walker.nextNode(); node; node = walker.nextNode()) {
          const text = node.textContent ?? '';
          const range = document.createRange();
          let line = -1, start = 0;
          for (let i = 0; i <= text.length; i++) {
            range.setStart(node, Math.min(i, text.length));
            range.setEnd(node, Math.min(i + 1, text.length));
            const top = i < text.length ? Math.round(range.getBoundingClientRect().top) : Infinity;
            if (top !== line) {
              if (i > start && text[i - 1] === '-' && text[i] !== undefined && text[i] !== ' ') found.push(text.slice(Math.max(0, i - 12), i + 6));
              line = top;
              start = i;
            }
          }
          if (/\w-\s*$/.test(text) === false && text.includes('\u00ad')) found.push('soft hyphen in ' + text.slice(0, 20));
        }
        return found;
      });
      expect(broken, `${path} at ${width}px`).toEqual([]);
    }
  });
}

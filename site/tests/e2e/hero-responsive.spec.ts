import { expect, test } from '@playwright/test';
import { heroApps } from '../../lib/live';
import { seedHero } from './hero-seed';

for (const path of ['/', '/zh-Hans', '/de', '/ja']) {
  test(`${path} keeps two hero arrangements and fully opaque settled marks from 320px to 1600px`, async ({ page }) => {
    test.setTimeout(60_000);
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await seedHero(page);
    await page.goto(path);
    await page.evaluate(() => document.fonts.ready);
    const heading = page.locator('#landing-heading');
    const active = heading.locator('.swb-chip-on');
    const chips = heading.locator('.swb-chip');
    const art = page.locator('.swb-board-art:visible');
    await expect(heading.locator(':scope > .swb-between-text')).toHaveCount(0);
    await expect(active.first()).toHaveCSS('transition-duration', '0.22s, 0.22s');

    const widths = [...Array.from({ length: 65 }, (_, index) => 320 + 20 * index), 430, 639].sort((a, b) => a - b);
    for (const width of widths) {
      await page.setViewportSize({ width, height: 900 });
      const at = `${path} at ${width}px`;
      await expect.poll(() => chips.evaluateAll((items) => items.every((item) => {
        const opacity = Number(getComputedStyle(item).opacity);
        return item.classList.contains('swb-chip-on') ? opacity === 1 : opacity === 0;
      })), { message: at, timeout: 1400 }).toBe(true);
      await expect(art, at).toHaveAttribute('data-layout', width < 640 ? 'compact' : 'wide');
      const { copy, actions, license, command, links, slots, marks, conjunction, suffix, suffixRects } = await heading.evaluate((line) => {
        const box = (node: Element) => node.getBoundingClientRect().toJSON();
        const copy = line.closest('.swb-hero-copy')!;
        const find = (selector: string) => copy.querySelector(selector)!;
        const suffix = line.querySelector('.swb-pair-suffix');
        const suffixRange = document.createRange();
        if (suffix) suffixRange.selectNodeContents(suffix);
        return {
          copy: box(copy), actions: box(find('[data-hero-actions]')), license: box(find('[data-hero-license]')),
          command: box(find('[data-install-chip]')),
          links: [...find('[data-hero-actions]').children].map(box),
          slots: [...line.querySelectorAll('.swb-slot')].map(box),
          marks: [...line.querySelectorAll('.swb-chip-mark')].map((mark) => {
            const { width, height, borderRadius } = getComputedStyle(mark);
            return { width: parseFloat(width), height: parseFloat(height), borderRadius };
          }),
          conjunction: box(line.querySelector('.swb-pair-row .swb-between-text')!),
          suffix: suffix ? box(suffix) : null,
          suffixRects: suffix ? Array.from(suffixRange.getClientRects(), ({ left, right }) => ({ left, right })) : [],
        };
      });
      const centerX = ({ left, right }: { left: number; right: number }) => (left + right) / 2;
      const centerY = ({ top, bottom }: { top: number; bottom: number }) => (top + bottom) / 2;
      expect(links, at).toHaveLength(2);
      if (width >= 640) {
        expect(links[1].left, at).toBeGreaterThan(links[0].right);
        expect(Math.abs(centerY(links[0]) - centerY(links[1])), at).toBeLessThanOrEqual(1);
        expect(command.left, at).toBeGreaterThan(actions.right);
        expect(Math.abs(centerY(command) - centerY(actions)), at).toBeLessThanOrEqual(1);
        expect(license.top, at).toBeGreaterThan(Math.max(actions.bottom, command.bottom));
        expect(Math.abs(centerX({ left: actions.left, right: command.right }) - centerX(license)), at).toBeLessThanOrEqual(1);
      } else {
        expect(links[1].top, at).toBeGreaterThan(links[0].bottom);
        expect(command.top, at).toBeGreaterThan(actions.bottom);
        expect(license.top, at).toBeGreaterThan(command.bottom);
        for (const item of [...links, command]) {
          expect(Math.abs(item.left - copy.left), at).toBeLessThanOrEqual(1);
          expect(Math.abs(item.right - copy.right), at).toBeLessThanOrEqual(1);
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
      expect(marks, at).toHaveLength(2 * heroApps.length);
      expect(marks.filter((mark) => Math.abs(mark.width - a.width) > 0.1 || Math.abs(mark.height - a.height) > 0.1 || mark.borderRadius !== '50%'), at).toEqual([]);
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
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await expect(active.first()).toHaveCSS('transition-duration', '0s');
  });
}

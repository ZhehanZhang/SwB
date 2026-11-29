import { expect, type Locator, type Page } from '@playwright/test';
import { PAIR_ACTIVE_MS, PAIR_RELEASE_MS } from '../../lib/live';

export async function seedHero(page: Page, seed = 47) {
  await page.addInitScript((state) => {
    Math.random = () => {
      state = (Math.imul(1664525, state) + 1013904223) >>> 0;
      return state / 0x100000000;
    };
  }, seed);
}

export async function pauseHeroClock(page: Page) {
  const time = new Date('2026-01-01T00:00:00Z');
  await page.clock.install({ time });
  await page.clock.pauseAt(new Date(time.getTime() + 1000));
}

export async function advanceHeroPair(page: Page) {
  await page.clock.fastForward(PAIR_ACTIVE_MS);
  await page.clock.fastForward(PAIR_RELEASE_MS);
}

export async function expectHeadingFits(heading: Locator, at: string) {
  const layout = await heading.evaluate((node) => {
    const { left, right } = node.getBoundingClientRect();
    const parts = [...node.querySelectorAll('.swb-chip-on, .swb-between-text, .swb-pair-suffix')];
    const groups = parts.map((part) => {
      const range = document.createRange();
      const text = part.lastChild!;
      range.setStart(text, 0);
      range.setEnd(text, text.textContent!.length);
      return {
        rects: [...range.getClientRects()].map(({ top, left, right }) => ({ top, left, right })),
        text: text.textContent!.trim(),
      };
    });
    return { left, right, groups };
  });
  expect(layout.groups.length, at).toBeGreaterThanOrEqual(3);
  for (const { rects, text } of layout.groups) {
    expect(rects, `${at} ${text}`).toHaveLength(1);
    expect(text.match(/[\p{L}\p{N}]/gu)?.length ?? 0, at).toBeGreaterThan(0);
    expect(rects[0].left, at).toBeGreaterThanOrEqual(layout.left - 1);
    expect(rects[0].right, at).toBeLessThanOrEqual(layout.right + 1);
  }
  const inlineTops = layout.groups.slice(0, 3).map(({ rects }) => rects[0].top);
  expect(Math.max(...inlineTops) - Math.min(...inlineTops), at).toBeLessThanOrEqual(6);
}

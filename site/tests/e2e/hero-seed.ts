import { expect, type Locator, type Page } from '@playwright/test';
import { heroNames, PAIR_CYCLE_MS, type HeroApp } from '../../lib/live';

export async function seedHero(page: Page, seed = 47) {
  await page.addInitScript((state) => {
    Math.random = () => {
      state = (Math.imul(1664525, state) + 1013904223) >>> 0;
      return state / 0x100000000;
    };
  }, seed);
}

export async function holdHome(page: Page) {
  await page.addInitScript(() => {
    const hold = () => document.documentElement?.setAttribute('data-hero-home', '');
    hold();
    new MutationObserver(hold).observe(document, { childList: true });
  });
}

export async function pauseHeroClock(page: Page) {
  const time = new Date('2026-01-01T00:00:00Z');
  await page.clock.install({ time });
  await page.clock.pauseAt(new Date(time.getTime() + 1000));
}

export async function advanceHeroPair(page: Page) {
  await page.clock.fastForward(PAIR_CYCLE_MS);
}

export function liveMark(page: Page, side: 'a' | 'b') {
  return page.locator(`.swb-board .swb-node[data-live="${side}"]`);
}

export async function heroPairNames(page: Page) {
  return Promise.all((['a', 'b'] as const).map(async (side) => {
    const id = await liveMark(page, side).getAttribute('data-app');
    return heroNames[id as HeroApp];
  }));
}

export async function expectHeadingFits(heading: Locator, at: string) {
  const layout = await heading.evaluate((node) => {
    const { left, right } = node.getBoundingClientRect();
    const parts = [...node.querySelectorAll('.swb-slot, .swb-between-text, .swb-pair-suffix')];
    return {
      left, right, groups: parts.map((part) => {
        const ranges = [...part.getClientRects()];
        return {
          rects: ranges.map(({ top, left, right, height }) => ({ top, left, right, height })),
          icon: part.matches('.swb-slot'),
        };
      }),
    };
  });
  expect(layout.groups.length, at).toBeGreaterThanOrEqual(3);
  expect(layout.groups.filter(({ icon }) => icon), at).toHaveLength(2);
  for (const { rects } of layout.groups) {
    expect(rects, at).toHaveLength(1);
    expect(rects[0].left, at).toBeGreaterThanOrEqual(layout.left - 1);
    expect(rects[0].right, at).toBeLessThanOrEqual(layout.right + 1);
  }
  const centers = layout.groups.slice(0, 3).map(({ rects }) => rects[0].top + rects[0].height / 2);
  expect(Math.max(...centers) - Math.min(...centers), at).toBeLessThanOrEqual(3);
}

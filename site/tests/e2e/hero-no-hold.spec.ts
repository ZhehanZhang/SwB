import { expect, test } from '@playwright/test';
import { EXCHANGE_SETTLE_MS } from '../../lib/hero-exchange';
import { PAIR_CYCLE_MS } from '../../lib/live';
import { heroBoard } from './hero-geometry';
import { pauseHeroClock, seedHero } from './hero-seed';

for (const width of [320, 360, 390, 430, 1024, 1440]) {
  test(`${width}px plays 60 seeded exchanges with no hold`, async ({ page, viewport }, testInfo) => {
    test.skip(testInfo.project.name !== (width < 768 ? '390' : '1440'), 'This test sets its own viewport width');
    test.setTimeout(240_000);
    await page.setViewportSize({ width, height: viewport!.height });
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await seedHero(page);
    await pauseHeroClock(page);
    await page.goto('/');
    const board = page.locator(heroBoard);
    await expect(board).toHaveAttribute('data-running', '');
    await expect(board).toHaveAttribute('data-phase', 'still');
    let sinceCycle = 0, flyovers = 0;
    for (let n = 1; n <= 60; n++) {
      await page.clock.fastForward(PAIR_CYCLE_MS - sinceCycle);
      await expect(board, `${width}px exchange ${n} starts`).toHaveAttribute('data-phase', 'lift');
      expect(await board.getAttribute('data-flight-unavailable'), `${width}px exchange ${n} holds`).toBeNull();
      if (await board.getAttribute('data-flight-flyover') !== null) flyovers++;
      await page.clock.runFor(EXCHANGE_SETTLE_MS);
      await page.clock.fastForward(1420);
      await expect(board).toHaveAttribute('data-phase', 'still');
      sinceCycle = EXCHANGE_SETTLE_MS + 1420;
    }
    console.log('NOHOLD', width, JSON.stringify({ exchanges: 60, flyovers }));
  });
}

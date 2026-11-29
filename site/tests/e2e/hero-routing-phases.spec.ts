import { expect, test } from '@playwright/test';
import { writeFile } from 'node:fs/promises';
import { sockets } from '../../lib/hero-diagram';
import { EXCHANGE_SETTLE_MS } from '../../lib/hero-exchange';
import { PAIR_CYCLE_MS } from '../../lib/live';
import { heroBoard } from './hero-geometry';
import { flightSweepDefects, installFlightCapture, type CompletedFlight } from './hero-routing';
import { holdHome, pauseHeroClock, seedHero } from './hero-seed';

test.beforeEach(async ({ page }) => {
  await holdHome(page);
});

for (const width of [320, 360, 390, 1440]) for (const seed of [47, 602, 1337]) {
  test(`${width}px seed ${seed} keeps the fan clear across RAF phases`, async ({ page, viewport }, testInfo) => {
    test.skip((width > 767) !== (testInfo.project.name === '1440'), 'This test sets its own viewport width');
    test.setTimeout(60_000);
    await page.setViewportSize({ width, height: viewport!.height });
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
    await seedHero(page, seed);
    await installFlightCapture(page);
    await pauseHeroClock(page);
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    const board = page.locator(heroBoard), heading = page.locator('#landing-heading');
    await expect(board).toHaveAttribute('data-running', '');
    await expect(board).toHaveAttribute('data-phase', 'still');
    const failures: (CompletedFlight & { exchange: number; pair: string; defects: string[] })[] = [];
    const liftAndLanding = EXCHANGE_SETTLE_MS + 25, postLandingRest = 1420;
    let pairNumber = 1, sinceCycle = 0;
    for (let n = 1; n <= 12; n++) {
      await page.clock.fastForward(PAIR_CYCLE_MS - sinceCycle - 30);
      await page.clock.fastForward(30);
      await expect.poll(() => page.evaluate(() => window.swbCompletedFlights.length)).toBe(n);
      const { job, tracks } = await page.evaluate((index) => window.swbCompletedFlights[index], n - 1);
      const pair = job.moves.map(({ index }) => sockets[index]).join('/');
      expect(job.limits.width).toBe(width);
      expect(job.fixed).toHaveLength(sockets.length);
      if (tracks) {
        await expect(heading).toHaveAttribute('data-hero-pair', String(++pairNumber));
        await expect(board).toHaveAttribute('data-phase', 'lift');
      }
      const plan = new Map(tracks ?? []);
      const complete = tracks?.length === 4 && plan.size === 4 && job.moves.length === 4 && job.moves.every(({ index }) => {
        const rim = plan.get(index)?.rim;
        return rim && rim.length > 2 && rim.every(Number.isFinite);
      });
      const flyover = [...plan.values()].some((track) => track.flyover);
      const defects = flyover ? [] : complete ? flightSweepDefects(job, plan) : ['has no four-mark rim plan'];
      if (defects.length) failures.push({ exchange: n, pair, job, tracks, defects });
      await page.clock.runFor(liftAndLanding);
      await page.clock.fastForward(postLandingRest);
      await expect(board).toHaveAttribute('data-phase', 'still');
      sinceCycle = liftAndLanding + postLandingRest;
    }
    if (failures.length) {
      const path = testInfo.outputPath('failed-flight-jobs.json');
      await writeFile(path, JSON.stringify(failures, null, 2));
      await testInfo.attach('failed-flight-jobs', { path, contentType: 'application/json' });
    }
    expect(failures.flatMap(({ exchange, pair, defects }) =>
      defects.map((defect) => `exchange ${exchange} (${pair}) ${defect}`))).toEqual([]);
  });
}

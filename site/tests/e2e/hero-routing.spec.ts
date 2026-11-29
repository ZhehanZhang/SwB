import { expect, test } from '@playwright/test';
import { PAIR_CYCLE_MS } from '../../lib/live';
import { heroBoard } from './hero-geometry';
import { exchangeDefects, installRoutingCapture, routingDefects } from './hero-routing';
import { pauseHeroClock, seedHero } from './hero-seed';

for (const width of [320, 360, 390, 1440]) {
  test(`${width}px keeps the fan clear at rest and through 20 seeded exchanges`, async ({ page, viewport }, testInfo) => {
    test.skip((width > 767) !== (testInfo.project.name === '1440'), 'This test sets its own viewport width');
    test.setTimeout(120_000);
    await page.setViewportSize({ width, height: viewport!.height });
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
    await seedHero(page);
    await pauseHeroClock(page);
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    const board = page.locator(heroBoard);
    const heading = page.locator('#landing-heading');
    await expect(board).toHaveAttribute('data-running', '');
    await expect(board).toHaveAttribute('data-phase', 'still');
    const html = page.locator('html');
    await expect(html).toHaveClass(/\blight\b/);
    await installRoutingCapture(page);
    const initial = await page.evaluate(() => window.swbRoutingCapture.take());
    expect(initial.cords).toHaveLength(22);
    let sinceCycle = 0;
    let firstRegressions = routingDefects(initial).map((defect) => `initial rest: ${defect}`);
    const firstLiftRegressions = new Map<string, string>();
    for (let n = 1; n <= 20; n++) {
      const colorScheme = n % 2 ? 'light' : 'dark';
      await page.emulateMedia({ colorScheme });
      await expect(html).toHaveClass(new RegExp(`\\b${colorScheme}\\b`));
      await page.clock.fastForward(PAIR_CYCLE_MS - sinceCycle - 30);
      const before = await page.evaluate(() => window.swbRoutingCapture.take());
      await page.clock.fastForward(30);
      if (await board.getAttribute('data-flight-unavailable') !== null) {
        expect([...firstRegressions, ...firstLiftRegressions.values(), `seeded exchange ${n} has no flight`]).toEqual([]);
      }
      await expect(heading).toHaveAttribute('data-hero-pair', String(n + 1));
      await expect(board).toHaveAttribute('data-phase', 'lift');
      const started = await page.evaluate(() => window.swbRoutingCapture.take());
      await page.evaluate(() => window.swbRoutingCapture.record());
      await page.clock.runFor(315);
      const frames = await page.evaluate(() => window.swbRoutingCapture.frames);
      expect(frames, `${width}px, exchange ${n}`).toHaveLength(12);
      expect(new Set(frames.map(({ time }) => time)).size).toBe(12);
      expect(frames.map(({ phase }) => phase)).toEqual(Array(12).fill('lift'));
      expect(frames.map(({ dark }) => dark)).toEqual(Array(12).fill(colorScheme === 'dark'));
      await page.clock.runFor(30);
      await expect(board).toHaveAttribute('data-phase', 'packet-a');
      const landed = await page.evaluate(() => window.swbRoutingCapture.take());
      expect(landed.marks.filter(({ exchanging, shadows }) => exchanging || shadows.length), 'flight effects end at landing').toEqual([]);
      const outgoing = before.marks.filter(({ side }) => side).map(({ id }) => id);
      const incoming = landed.marks.filter(({ side }) => side).map(({ id }) => id);
      const moving = new Set([...incoming, ...outgoing]);
      expect(moving.size, `exchange ${n} changes both marks`).toBe(4);
      const issues = exchangeDefects(before, started, frames, landed, moving);
      for (const issue of issues) {
        const rule = issue.replace(/^frame \d+: /, '').split(':')[0];
        if (!firstLiftRegressions.has(rule)) {
          firstLiftRegressions.set(rule, `exchange ${n} (${outgoing.join('/')} → ${incoming.join('/')}), ${issue}`);
        }
      }
      await page.clock.fastForward(1420);
      await expect(board).toHaveAttribute('data-phase', 'still');
      sinceCycle = 1765;
      const rest = await page.evaluate(() => window.swbRoutingCapture.take());
      const defects = routingDefects(rest);
      if (defects.length && !firstRegressions.length) firstRegressions = defects.map((defect) => `rest after exchange ${n}: ${defect}`);
    }
    expect([...firstRegressions, ...firstLiftRegressions.values()]).toEqual([]);
  });
}

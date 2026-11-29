import { expect, test } from '@playwright/test';
import { heroBoard } from './hero-geometry';
import { angularChanges, floatedFloorDefects, floorGaps, floorOnlyDefects, installRoutingCapture } from './hero-routing';

type Frames = Parameters<typeof floatedFloorDefects>[0][];

const JOINT_CYCLE_MS = 78_000;
const SWEEP_SAMPLES = 520;

const sweep = ([count, span]: [number, number]) => new Promise<unknown[]>((resolve) => {
  const frames: unknown[] = [];
  const { take } = (window as unknown as { swbRoutingCapture: { take(): unknown } }).swbRoutingCapture;
  const root = document.documentElement;
  const next = () => {
    if (frames.length === count) {
      root.removeAttribute('data-hero-float');
      resolve(frames);
      return;
    }
    root.setAttribute('data-hero-float', String(Math.round(frames.length * span / count)));
    requestAnimationFrame(() => requestAnimationFrame(() => {
      frames.push(take());
      next();
    }));
  };
  next();
});

const sample = ([count, pace]: [number, number]) => new Promise<unknown[]>((resolve) => {
  const frames: unknown[] = [];
  const { take } = (window as unknown as { swbRoutingCapture: { take(): unknown } }).swbRoutingCapture;
  let last = -Infinity;
  const next = (now: number) => {
    if (now - last >= pace) {
      frames.push(take());
      last = now;
    }
    if (frames.length < count) requestAnimationFrame(next);
    else resolve(frames);
  };
  requestAnimationFrame(next);
});

const least = (list: { gap: number }[][]) => Math.min(...list.flat().map(({ gap }) => gap)).toFixed(2);

for (const width of [1440, 390, 320]) {
  test(width + 'px float never drops a frame below the floors across the whole float cycle or while exchanging', async ({ page }, info) => {
    test.skip(info.project.name !== '1440', 'Widths are set per test');
    test.setTimeout(180_000);
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    const board = page.locator(heroBoard);
    await expect(board).toHaveAttribute('data-running', '');
    await expect(board).toHaveAttribute('data-phase', 'still');
    await installRoutingCapture(page);
    const cycle = await page.evaluate(sweep, [SWEEP_SAMPLES, JOINT_CYCLE_MS] as [number, number]) as unknown as Frames;
    expect(cycle).toHaveLength(SWEEP_SAMPLES);
    expect(cycle.flatMap((frame, i) => floorOnlyDefects(frame).map((issue) => 'cycle sample ' + i + ': ' + issue))).toEqual([]);

    await page.getByRole('button', { name: 'Orca', exact: true }).press('Enter');
    await expect(board).toHaveAttribute('data-phase', 'lift');
    const flight = await page.evaluate(sample, [60, 0] as [number, number]) as unknown as Frames;
    expect(flight).toHaveLength(60);
    const moving = new Set(flight.flatMap((frame) => frame.marks.filter(({ exchanging }) => exchanging).map(({ id }) => id)));
    expect(moving.size).toBeGreaterThan(0);
    const changes = angularChanges(flight, moving);
    const movingAt = (frame: Frames[number]) => new Set(frame.marks.filter(({ exchanging }) => exchanging).map(({ id }) => id));
    const defects = flight.flatMap((frame, i) => floatedFloorDefects(frame, movingAt(frame), changes).map((issue) => 'exchange frame ' + i + ': ' + issue));
    expect(defects).toEqual([]);
    const cycleGaps = cycle.map((frame) => floorGaps(frame));
    console.log('FLOOR', width, JSON.stringify({
      cycleSpoke: least(cycleGaps.map(({ spokes }) => spokes)), cycleCord: least(cycleGaps.map(({ cords }) => cords)),
      flightSpoke: least(flight.map((frame) => floorGaps(frame, changes).spokes)),
      flightCord: least(flight.map((frame) => floorGaps(frame, changes, movingAt(frame)).cords)),
    }));
  });
}

import { expect, test, type Page } from '@playwright/test';
import { sockets } from '../../lib/hero-diagram';
import { EXCHANGE_PACKET_MS, EXCHANGE_SETTLE_MS, flightAt, springAt, type Track } from '../../lib/hero-exchange';
import { PAIR_ACTIVE_MS } from '../../lib/live';
import { heroBoard } from './hero-geometry';
import { measureBoard } from './hero-geometry';
import { installFlightCapture } from './hero-routing';
import { holdHome, liveMark, pauseHeroClock, seedHero } from './hero-seed';

const mark = (page: Page, name: string) => page.locator(heroBoard).getByRole('button', { name, exact: true });
const heading = (page: Page) => page.locator('#landing-heading');
const center = (page: Page, id: string) => page.locator(`.swb-node[data-app="${id}"] .swb-mark-tile`).evaluate((tile) => {
  const { left, top, width, height } = tile.getBoundingClientRect();
  return { x: left + width / 2, y: top + height / 2, size: width };
});

test('the exchange spring is the 190 / 25 critically-ish damped curve', () => {
  expect(springAt(0).u).toBe(0);
  expect(springAt(0, 3).rate).toBe(3);
  expect(Math.abs(springAt(EXCHANGE_SETTLE_MS).u - 1)).toBeLessThan(.001);
  expect(EXCHANGE_SETTLE_MS).toBeGreaterThan(450);
  expect(EXCHANGE_SETTLE_MS).toBeLessThan(800);
  expect(EXCHANGE_PACKET_MS).toBeGreaterThan(350);
  expect(EXCHANGE_PACKET_MS).toBeLessThan(EXCHANGE_SETTLE_MS);
  expect(Math.abs(springAt(EXCHANGE_PACKET_MS).u - 1)).toBeLessThan(.01);
  expect(Math.abs(springAt(EXCHANGE_PACKET_MS).rate)).toBeLessThan(.02);
  const curve = Array.from({ length: EXCHANGE_SETTLE_MS }, (_, ms) => springAt(ms).u);
  const peak = Math.max(...curve);
  expect(peak).toBeGreaterThan(1);
  expect(peak).toBeLessThan(1.03);
  expect(Math.max(...curve.slice(0, 460).map((u, i) => i && u < curve[i - 1] ? 1 : 0))).toBe(0);
  const h = 1e-3, ms = 137;
  expect(springAt(ms).rate).toBeCloseTo((springAt(ms + h).u - springAt(ms - h).u) / (2 * h) * 1000, 3);
  const [k, c, dt] = [190, 25, 1e-4];
  let x = 0, v = 0;
  for (let t = 0; t < 0.137; t += dt) {
    v += (k * (1 - x) - c * v) * dt;
    x += v * dt;
  }
  expect(springAt(137).u).toBeCloseTo(x, 2);
});

test('one spring progress value drives position, size, cord width and cord colour in lockstep', async ({ page }, info) => {
  test.skip(info.project.name !== '1440', 'Geometry is checked on the desktop board');
  await holdHome(page);
  await installFlightCapture(page);
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
  await seedHero(page);
  await pauseHeroClock(page);
  await page.goto('/');
  await page.evaluate(() => document.fonts.ready);
  const board = page.locator(heroBoard);
  await expect(board).toHaveAttribute('data-running', '');
  await mark(page, 'Orca').press('Enter');
  await expect(board).toHaveAttribute('data-phase', 'lift');
  const { tracks } = await page.evaluate(() => window.swbCompletedFlights[0]);
  const track: Track = new Map(tracks!).get(sockets.indexOf('orca'))!;
  const samples: number[] = [];
  let clamped = 0, overshoot = 0;
  for (let step = 1; step <= 14; step++) {
    await page.clock.runFor(48);
    const frame = await measureBoard(board);
    const orca = frame.marks.find(({ id }) => id === 'orca')!;
    const cord = frame.cords.find(({ id }) => id === 'orca')!;
    const u = (cord.width - 1.25) / 1.25;
    samples.push(u);
    expect(Math.abs(u - springAt(48 * step).u), `progress at ${48 * step} ms`).toBeLessThan(.06);
    const pose = flightAt(track, u);
    expect(Math.hypot(orca.center.x - frame.boardOrigin.x - pose.x, orca.center.y - frame.boardOrigin.y - pose.y), 'position follows the same progress').toBeLessThan(.6);
    expect(Math.abs(orca.width - pose.size), 'size follows the same progress').toBeLessThan(.3);
    expect(orca.width).toBeLessThanOrEqual(track.end.size + .01);
    const colours = await page.evaluate(({ stroke, u: progress }) => {
      const p = Math.max(0, Math.min(1, progress));
      const element = document.createElement('i');
      document.querySelector('.swb-board')!.appendChild(element);
      element.style.color = p >= .9999 ? 'var(--cord-intake)' : `color-mix(in oklab, ${(1 - p) * 100}% var(--cord-idle), var(--cord-intake))`;
      const expected = getComputedStyle(element).color;
      element.remove();
      return [stroke, expected].map((value) => value.match(/-?\d*\.?\d+(?:e-?\d+)?/g)!.map(Number));
    }, { stroke: cord.stroke, u });
    expect(colours[0], 'colour space matches').toHaveLength(colours[1].length);
    colours[0].forEach((value, i) => expect(Math.abs(value - colours[1][i]), 'colour follows the same progress').toBeLessThanOrEqual(value > 2 ? 1.5 : .004));
    clamped += Number(orca.width <= track.end.size + .01);
    overshoot += Number(u > 1);
  }
  expect(samples.some((u) => u > 1.001 && u < 1.01), 'progress overshoots slightly').toBe(true);
  expect(overshoot).toBeGreaterThan(0);
  expect(clamped).toBe(14);
  await page.clock.runFor(EXCHANGE_SETTLE_MS);
  await expect(board).not.toHaveAttribute('data-phase', 'lift');
  const settled = await measureBoard(board);
  expect(settled.cords.find(({ id }) => id === 'orca')!.width).toBeCloseTo(2.5, 2);
});

test.describe('press', () => {
  test.beforeEach(async ({ page }) => {
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
    await seedHero(page);
    await pauseHeroClock(page);
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    await expect(page.locator(heroBoard)).toHaveAttribute('data-running', '');
  });

  test('a click patches the headline at once, alternating A and B, and announces each pair', async ({ page }) => {
    const board = page.locator(heroBoard);
    const status = page.locator('.swb-hero-heading [role="status"]');
    await expect(heading(page)).toHaveAccessibleName('Claude talks to ChatGPT');
    await mark(page, 'Orca').click();
    await expect(board).toHaveAttribute('data-phase', 'lift');
    await expect(heading(page)).toHaveAccessibleName('Orca talks to ChatGPT');
    await expect(status).toHaveText('Orca talks to ChatGPT');
    await expect(liveMark(page, 'a')).toHaveAttribute('data-app', 'orca');
    await mark(page, 'Slack').click();
    await expect(heading(page)).toHaveAccessibleName('Orca talks to Slack');
    await expect(status).toHaveText('Orca talks to Slack');
    await expect(liveMark(page, 'b')).toHaveAttribute('data-app', 'slack');
    await page.clock.runFor(EXCHANGE_SETTLE_MS + 50);
    await mark(page, 'Amp').click();
    await expect(heading(page)).toHaveAccessibleName('Amp talks to Slack');
    await expect(status).toHaveText('Amp talks to Slack');
    await page.clock.runFor(EXCHANGE_SETTLE_MS + 50);
    await mark(page, 'Paseo').click();
    await expect(heading(page)).toHaveAccessibleName('Amp talks to Paseo');
    await expect(heading(page)).toHaveAttribute('data-hero-pair', '5');
  });

  test('a press on a live mark does nothing', async ({ page }) => {
    const board = page.locator(heroBoard);
    await mark(page, 'ChatGPT').click();
    await mark(page, 'Claude').press('Enter');
    await page.clock.runFor(100);
    await expect(heading(page)).toHaveAttribute('data-hero-pair', '1');
    await expect(board).toHaveAttribute('data-phase', 'still');
    await expect(page.locator('.swb-hero-heading [role="status"]')).toHaveText('');
  });

  test('a press mid-exchange retargets from the painted poses without a snap or a queue', async ({ page }) => {
    const board = page.locator(heroBoard);
    await mark(page, 'Orca').click();
    await expect(board).toHaveAttribute('data-phase', 'lift');
    await page.clock.runFor(128);
    const ids = ['orca', 'claude', 'slack', 'conductor', 'amp'];
    const earlier = await Promise.all(ids.map((id) => center(page, id)));
    await page.clock.runFor(16);
    const before = await Promise.all(ids.map((id) => center(page, id)));
    expect(Math.hypot(before[0].x - before[1].x, before[0].y - before[1].y)).toBeGreaterThan(20);
    await mark(page, 'Slack').click();
    let previous = before, step = before.map((c, i) => Math.hypot(c.x - earlier[i].x, c.y - earlier[i].y));
    let sizeStep = before.map((c, i) => Math.abs(c.size - earlier[i].size));
    for (let frames = 0; frames < 120; frames++) {
      if (await heading(page).getAttribute('data-hero-pair') === '3') break;
      await page.waitForTimeout(25);
      await page.clock.runFor(16);
      previous = await Promise.all(ids.map((id) => center(page, id)));
      step = previous.map((c, i) => Math.hypot(c.x - before[i].x, c.y - before[i].y));
      before.splice(0, before.length, ...previous);
    }
    await expect(heading(page)).toHaveAttribute('data-hero-pair', '3');
    await expect(heading(page)).toHaveAccessibleName('Orca talks to Slack');
    await page.clock.runFor(16);
    const after = await Promise.all(ids.map((id) => center(page, id)));
    const slots = await measureBoard(board);
    await page.clock.runFor(EXCHANGE_SETTLE_MS + 40);
    const landed = await measureBoard(board);
    const resting = await Promise.all(ids.map((id) => center(page, id)));
    for (const [i, id] of ids.entries()) {
      const spring = springAt(32).u * 1.3 * Math.hypot(resting[i].x - previous[i].x, resting[i].y - previous[i].y);
      expect(Math.hypot(after[i].x - previous[i].x, after[i].y - previous[i].y), `${id} continues from where it was painted`).toBeLessThan(step[i] + .6 + spring + 2);
      expect(Math.abs(after[i].size - previous[i].size), `${id} keeps its painted size`).toBeLessThan(sizeStep[i] + 1);
    }
    for (const [id, slot] of [['orca', 0], ['slack', 1]] as const) {
      const placed = landed.marks.find((m) => m.id === id)!;
      expect(Math.hypot(placed.center.x - landed.slots[slot].center.x, placed.center.y - landed.slots[slot].center.y), id).toBeLessThan(3.4);
    }
    expect(slots.cords).toHaveLength(22);
    await expect(board).toHaveAttribute('data-phase', 'packet-a');
  });

  test('presses pause the cycle for eight seconds', async ({ page }) => {
    await mark(page, 'Orca').press('Enter');
    await expect(heading(page)).toHaveAttribute('data-hero-pair', '2');
    await page.clock.runFor(7900);
    await expect(heading(page)).toHaveAttribute('data-hero-pair', '2');
    await page.clock.runFor(200);
    await expect(heading(page)).toHaveAttribute('data-hero-pair', '3');
    expect(PAIR_ACTIVE_MS).toBeLessThan(8000);
  });
});

test.describe('float', () => {
  test('every fan mark floats at least 3 px over two seconds and the headline marks float too', async ({ page }, info) => {
    test.skip(info.project.name !== '1440', 'Sampling runs once on the production build');
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    await expect(page.locator(heroBoard)).toHaveAttribute('data-running', '');
    await liveMark(page, 'a').hover();
    const track = await page.evaluate(async () => {
      const nodes = [...document.querySelectorAll<HTMLElement>('.swb-node')];
      const paths = new Map([...document.querySelectorAll<SVGPathElement>('path[data-cord]')].map((path) => [path.dataset.mark, path]));
      const series = new Map(nodes.map((node) => [node.dataset.app!, { live: !!node.dataset.live, points: [] as number[][], cords: new Set<string>() }]));
      const start = performance.now();
      await new Promise<void>((resolve) => {
        const next = (now: number) => {
          for (const node of nodes) {
            const box = node.querySelector('.swb-mark-tile')!.getBoundingClientRect();
            const entry = series.get(node.dataset.app!)!;
            entry.points.push([box.left + box.width / 2, box.top + box.height / 2]);
            entry.cords.add(paths.get(node.dataset.app!)!.getAttribute('d')!);
          }
          if (now - start < 2000) requestAnimationFrame(next);
          else resolve();
        };
        requestAnimationFrame(next);
      });
      return [...series].map(([id, { live, points, cords }]) => {
        let extent = 0;
        for (const a of points) for (const b of points) extent = Math.max(extent, Math.hypot(a[0] - b[0], a[1] - b[1]));
        return { id, live, extent, cords: cords.size };
      });
    });
    const fan = track.filter(({ live }) => !live), headline = track.filter(({ live }) => live);
    expect(fan).toHaveLength(20);
    expect(headline).toHaveLength(2);
    expect(await liveMark(page, 'a').getAttribute('data-app')).toBeTruthy();
    for (const { id, extent, cords } of fan) {
      expect(extent, `${id} moves across two seconds`).toBeGreaterThanOrEqual(3);
      expect(cords, `${id} cord follows`).toBeGreaterThan(20);
    }
    for (const { id, extent } of headline) expect(extent, `${id} floats`).toBeGreaterThan(1);
  });

  test('reduced motion holds every mark still', async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    await expect(page.locator(heroBoard)).toHaveAttribute('data-measured', '');
    await page.waitForTimeout(300);
    const read = () => page.locator('.swb-node .swb-mark-tile').evaluateAll((tiles) =>
      tiles.map((tile) => JSON.stringify(tile.getBoundingClientRect())));
    const first = await read();
    await page.waitForTimeout(1200);
    expect(await read()).toEqual(first);
  });
});

test.describe('home pose and float envelope', () => {
  test('a mover sits on its planned lane from 60 ms after launch', async ({ page }, info) => {
    test.skip(info.project.name !== '1440', 'Geometry is checked on the desktop board');
    await installFlightCapture(page);
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
    await seedHero(page);
    await pauseHeroClock(page);
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    const board = page.locator(heroBoard);
    await expect(board).toHaveAttribute('data-running', '');
    await mark(page, 'Orca').press('Enter');
    await expect(board).toHaveAttribute('data-phase', 'lift');
    const { tracks } = await page.evaluate(() => window.swbCompletedFlights[0]);
    const origin = (await board.boundingBox())!;
    const lanes = [...new Map(tracks!)].map(([index, track]) => ({
      id: sockets[index],
      points: Array.from({ length: 4097 }, (_, i) => flightAt(track, i / 4096 * 1.004)).map(({ x, y }) => ({ x: x + origin.x, y: y + origin.y })),
    }));
    expect(lanes.length).toBeGreaterThanOrEqual(2);
    let checked = 0;
    for (let frame = 1; frame <= 38; frame++) {
      await page.clock.runFor(16);
      if (frame < 6) continue;
      for (const { id, points } of lanes) {
        const at = await center(page, id);
        const gap = Math.min(...points.map(({ x, y }) => Math.hypot(x - at.x, y - at.y)));
        expect(gap, id + ' on its lane at frame ' + frame).toBeLessThanOrEqual(.5);
        checked++;
      }
    }
    expect(checked).toBeGreaterThan(60);
  });

  test('a released mark settles on its floated rest pose', async ({ page }, info) => {
    test.skip(info.project.name !== '1440', 'Geometry is checked on the desktop board');
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
    await seedHero(page);
    await pauseHeroClock(page);
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    const board = page.locator(heroBoard);
    await expect(board).toHaveAttribute('data-running', '');
    await page.evaluate(() => document.documentElement.setAttribute('data-hero-float', '2600'));
    await page.clock.runFor(16);
    const rest = await center(page, 'conductor');
    const hub = (await board.locator('.swb-hub').boundingBox())!;
    const hubCenter = { x: hub.x + hub.width / 2, y: hub.y + hub.height / 2 };
    const radius = Math.hypot(rest.x - hubCenter.x, rest.y - hubCenter.y);
    const tangent = { x: (rest.y - hubCenter.y) / radius, y: (hubCenter.x - rest.x) / radius };
    const direction = rest.x > hubCenter.x ? -1 : 1;
    await page.mouse.move(rest.x, rest.y);
    await page.mouse.down();
    await page.mouse.move(rest.x + direction * 28 * tangent.x, rest.y + direction * 28 * tangent.y, { steps: 5 });
    await page.clock.runFor(20);
    await page.waitForTimeout(150);
    await expect(board).toHaveAttribute('data-dragging', /^\d+$/);
    await page.mouse.up();
    await page.clock.runFor(600);
    const settled = await center(page, 'conductor');
    expect(Math.abs((settled.x - rest.x) * tangent.x + (settled.y - rest.y) * tangent.y), 'signed offset from the floated rest pose').toBeLessThanOrEqual(1);
    expect(Math.hypot(settled.x - rest.x, settled.y - rest.y), 'distance from the floated rest pose').toBeLessThanOrEqual(3);
  });
});

test.describe('frame and latency budgets', () => {
  test('a 120-move drag keeps the mark on the pointer every frame with no long frames and no React churn', async ({ page }, info) => {
    test.skip(info.project.name !== '1440', 'Frame budget is measured on the desktop profile');
    test.setTimeout(60_000);
    await page.addInitScript(() => {
      const raf = window.requestAnimationFrame.bind(window);
      const stats = { frames: 0, work: [] as { blocking: number; main: number }[], churn: [] as string[] };
      Object.assign(window, { swbDrag: stats });
      window.requestAnimationFrame = (callback) => raf((time) => {
        stats.frames++;
        callback(time);
      });
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries() as unknown as { startTime: number; duration: number; blockingDuration: number; renderStart: number; scripts: { duration: number }[] }[]) {
          const script = entry.scripts.reduce((total, { duration }) => total + duration, 0);
          const render = entry.renderStart ? entry.startTime + entry.duration - entry.renderStart : 0;
          stats.work.push({ blocking: entry.blockingDuration, main: script + render });
        }
      }).observe({ type: 'long-animation-frame', buffered: false });
      document.addEventListener('DOMContentLoaded', () => {
        new MutationObserver((records) => {
          for (const { attributeName, target } of records) {
            if (['data-preview', 'aria-pressed', 'tabindex', 'data-live'].includes(attributeName!)) stats.churn.push(`${(target as HTMLElement).dataset.app}/${attributeName}`);
          }
        }).observe(document.querySelector('.swb-board')!, { attributes: true, subtree: true });
      });
    });
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    const board = page.locator(heroBoard);
    await expect(board).toHaveAttribute('data-running', '');
    const dragged = mark(page, 'Conductor');
    await dragged.evaluate((node) => node.scrollIntoView({ block: 'center', behavior: 'instant' }));
    await page.waitForTimeout(300);
    const home = await center(page, 'conductor');
    const hub = await board.locator('.swb-hub').boundingBox();
    const direction = home.x > hub!.x + hub!.width / 2 ? -1 : 1;
    await page.mouse.move(home.x, home.y);
    await page.mouse.down();
    const grab = await center(page, 'conductor');
    const frame = () => page.evaluate(() => new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
    let started = -1;
    const misses: string[] = [];
    for (let i = 1; i <= 120; i++) {
      const x = home.x + direction * i * .8, y = home.y + i * .5;
      await page.mouse.move(x, y);
      await frame();
      if (started < 0) {
        if (await board.getAttribute('data-dragging') === null) continue;
        started = i;
        await page.evaluate(() => Object.assign((window as unknown as { swbDrag: object }).swbDrag, { frames: 0, work: [], churn: [] }));
      }
      const now = await center(page, 'conductor');
      const error = Math.hypot(now.x - (x + grab.x - home.x), now.y - (y + grab.y - home.y));
      if (error > 1) misses.push(`move ${i}: ${error.toFixed(2)} px`);
    }
    expect(started, 'the drag starts within a few pixels').toBeGreaterThan(0);
    expect(started).toBeLessThanOrEqual(8);
    expect(misses).toEqual([]);
    const stats = await page.evaluate(() => (window as unknown as { swbDrag: { frames: number; work: { blocking: number; main: number }[]; churn: string[] } }).swbDrag);
    console.log('DRAG', JSON.stringify(stats));
    expect(stats.frames).toBeGreaterThan(100);
    expect(Math.max(0, ...stats.work.map(({ blocking }) => blocking)), 'longest blocking time in a long animation frame').toBeLessThanOrEqual(16.7);
    expect(Math.max(0, ...stats.work.map(({ main }) => main)), 'longest script plus render time in a long animation frame').toBeLessThanOrEqual(16.7);
    expect(stats.churn).toEqual([]);
    await page.waitForTimeout(150);
    await page.mouse.up();
  });

  for (const width of [320, 390, 1440]) test(`${width}px pressed exchanges are planned off the main thread within the latency budget`, async ({ page }, info) => {
    test.skip(info.project.name !== '1440', 'Widths are set per test');
    test.setTimeout(120_000);
    await page.addInitScript(() => {
      const post = Worker.prototype.postMessage;
      const log: { posted: number; done: { ms: number; plan: boolean; retarget: boolean }[] } = { posted: 0, done: [] };
      Object.assign(window, { swbPlanLatency: log });
      Worker.prototype.postMessage = function (message: unknown, ...rest: [Transferable[]] | [StructuredSerializeOptions?]) {
        const job = message as { moves?: unknown[]; budget?: number };
        if (Array.isArray(job?.moves)) {
          const start = performance.now();
          log.posted++;
          this.addEventListener('message', (event: MessageEvent) => {
            log.done.push({ ms: performance.now() - start, plan: !!event.data, retarget: job.budget !== undefined });
          }, { once: true });
        }
        Reflect.apply(post, this, [message, ...rest]);
      };
    });
    await page.setViewportSize({ width, height: 900 });
    await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    const board = page.locator(heroBoard);
    await expect(board).toHaveAttribute('data-running', '');
    const names = ['Orca', 'Slack', 'Amp', 'Telegram', 'Gemini CLI', 'Discord', 'Codex', 'WeChat ClawBot', 'Grok', 'Webhooks',
      'Paseo', 'GitHub', 'Muse', 'Conductor', 'OpenClaw', 'Grok Bot', 'Claude Projects', 'ChatGPT dots', 'Capy Captains', 'Claude Code'];
    for (const [i, name] of names.entries()) {
      await mark(page, name).dispatchEvent('click');
      if (i % 2) await page.waitForTimeout(900);
      else await page.waitForTimeout(60 + 40 * i);
    }
    await page.waitForTimeout(2500);
    await expect(heading(page)).toHaveAccessibleName(new RegExp(`\\b${names.at(-1)}\\b`));
    const log = await page.evaluate(() => (window as unknown as { swbPlanLatency: { posted: number; done: { ms: number; plan: boolean; retarget: boolean }[] } }).swbPlanLatency);
    const quantiles = (rows: { ms: number }[]) => {
      const sorted = rows.map(({ ms }) => ms).sort((x, y) => x - y);
      const at = (q: number) => Math.round(sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))] ?? 0);
      return { n: sorted.length, p50: at(.5), p95: at(.95), max: at(1) };
    };
    const fromRest = log.done.filter(({ retarget }) => !retarget);
    const retargets = log.done.filter(({ retarget }) => retarget);
    const stats = {
      posted: log.posted, superseded: log.posted - log.done.length, fromRest: quantiles(fromRest),
      retargetsPlanned: retargets.filter(({ plan }) => plan).length, retargetsDeferred: retargets.filter(({ plan }) => !plan).length,
      retargets: quantiles(retargets),
    };
    info.annotations.push({ type: `worker latency ${width}px (ms)`, description: JSON.stringify(stats) });
    console.log('LATENCY', width, JSON.stringify(stats));
    expect(fromRest.every(({ plan }) => plan), 'a plan from rest poses is always found').toBe(true);
    expect(stats.fromRest.p95).toBeLessThan(400);
  });
});

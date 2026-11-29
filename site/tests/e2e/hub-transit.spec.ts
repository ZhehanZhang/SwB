import { expect, test } from '@playwright/test';
import { boards } from '../../lib/hero-diagram';
import { heroApps, PAIR_ACTIVE_MS, PAIR_DRAW_MS, PAIR_LEG_MS, PAIR_MARK_MS, PAIR_PULSE_MS, PAIR_RELEASE_MS } from '../../lib/live';
import { pauseHeroClock } from './hero-seed';

test('the old cords retract into SwB before the marks settle and the new cords redraw', async ({ page }) => {
  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator('.swb-board');
  const art = board.locator('.swb-board-art:visible');
  const heading = page.locator('#landing-heading');
  const cords = art.locator('.swb-transit');
  const offsets = () => cords.evaluateAll((paths) => paths.map((path) => Number(path.getAttribute('stroke-dashoffset'))));
  await expect(board).toHaveAttribute('data-running', '');
  await expect(board).toHaveAttribute('data-phase', 'still');
  const original = await cords.evaluateAll((paths) => paths.map((path) => path.getAttribute('d')));
  await page.clock.runFor(PAIR_ACTIVE_MS);
  await expect(board).toHaveAttribute('data-phase', 'retract');
  await expect(heading).toHaveAttribute('data-hero-pair', '1');
  await page.clock.runFor(140);
  for (const dash of await offsets()) {
    expect(dash).toBeLessThan(-.15);
    expect(dash).toBeGreaterThan(-.36);
  }
  expect(await cords.evaluateAll((paths) => paths.map((path) => path.getAttribute('d')))).toEqual(original);
  await page.clock.runFor(PAIR_RELEASE_MS - 140);
  await expect(heading).toHaveAttribute('data-hero-pair', '2');
  await expect(board).toHaveAttribute('data-phase', 'settle');
  expect(await offsets()).toEqual([1, 1]);
  await page.clock.runFor(PAIR_MARK_MS + 120);
  await expect(board).toHaveAttribute('data-phase', 'redraw');
  for (const dash of await offsets()) {
    expect(dash).toBeGreaterThan(0);
    expect(dash).toBeLessThan(.5);
  }
  await page.clock.runFor(PAIR_DRAW_MS - 120 + 25);
  await expect(board).toHaveAttribute('data-phase', 'packet-a');
  expect(await offsets()).toEqual([0, 0]);
});

test('one packet follows both cords with a 120 ms hub pulse between its 600 ms legs', async ({ page }) => {
  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator('.swb-board');
  const art = board.locator('.swb-board-art:visible');
  const hub = board.locator('.swb-hub');
  const packet = art.locator('.swb-hub-pulse');
  await expect(board).toHaveAttribute('data-running', '');
  await page.clock.runFor(PAIR_ACTIVE_MS);
  await expect(board).toHaveAttribute('data-phase', 'retract');
  await page.clock.runFor(PAIR_RELEASE_MS);
  await expect(board).toHaveAttribute('data-phase', 'settle');
  await page.clock.runFor(PAIR_MARK_MS + PAIR_DRAW_MS + 100);
  await expect(board).toHaveAttribute('data-phase', 'packet-a');
  const sample = () => packet.evaluate((point) => {
    const path = point.parentElement!.querySelector<SVGPathElement>('.swb-transit[data-flow]')!;
    const x = Number(point.getAttribute('cx'));
    const y = Number(point.getAttribute('cy'));
    return { x, y, length: path.getTotalLength(), onPath: path.isPointInStroke(new DOMPoint(x, y)) };
  });
  const first = await sample();
  await page.clock.runFor(300);
  const second = await sample();
  expect(first.onPath && second.onPath).toBe(true);
  expect(Math.hypot(second.x - first.x, second.y - first.y)).toBeGreaterThan(first.length * .4);
  await page.clock.runFor(PAIR_LEG_MS - 400 + 60);
  await expect(board).toHaveAttribute('data-phase', 'hub');
  await expect(packet).not.toHaveAttribute('data-flow', '');
  expect(Number(await hub.evaluate((root) => (root as HTMLElement).style.scale))).toBeCloseTo(1.06, 2);
  await page.clock.runFor(PAIR_PULSE_MS - 60 + 100);
  await expect(board).toHaveAttribute('data-phase', 'packet-b');
  await expect(packet).toHaveAttribute('data-leg', '1');
  expect((await sample()).onPath).toBe(true);
  await page.clock.runFor(PAIR_LEG_MS - 80);
  await expect(board).toHaveAttribute('data-phase', 'still');
  await expect(packet).not.toHaveAttribute('data-flow', '');
});

for (const [theme, idle, a, b] of [
  ['light', 'rgb(228, 228, 231)', 'rgb(47, 91, 211)', 'rgb(46, 125, 79)'],
  ['dark', 'rgb(39, 39, 42)', 'rgb(107, 143, 240)', 'rgb(79, 174, 120)'],
] as const) {
  test(`${theme} keeps 22 faint spokes and 2 solid colored side cords`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' });
    await page.goto('/');
    const board = page.locator('.swb-board');
    const art = board.locator('.swb-board-art:visible');
    await expect(page.locator('html')).toHaveClass(new RegExp(`\\b${theme}\\b`));
    await expect(art.locator('.swb-fan line')).toHaveCount(heroApps.length);
    expect(await art.locator('.swb-fan line').evaluateAll((lines) => lines.map((line) => getComputedStyle(line).stroke)))
      .toEqual(Array(heroApps.length).fill(idle));
    await expect(board.locator('.swb-node[data-live]')).toHaveCount(2);
    for (const [side, stroke] of [['a', a], ['b', b]]) {
      const mark = board.locator(`.swb-node[data-live="${side}"] .swb-mark-tile`);
      await expect(mark).toHaveCSS('opacity', '1');
      await expect(mark).toHaveCSS('box-shadow', `${stroke} 0px 0px 0px 2px`);
    }
    for (const [index, stroke] of [a, b].entries()) {
      const active = art.locator(`[data-cord-side="${index}"] .swb-transit`);
      await expect(active).toHaveCSS('stroke', stroke);
      await expect(active).toHaveCSS('fill', 'none');
      await expect(active).toHaveCSS('stroke-dashoffset', '0px');
    }
  });
}

test('two rings meet their round marks and the live cables start at the two panel marks', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  const board = page.locator('.swb-board');
  const wide = page.viewportSize()!.width >= 640;
  await expect(board).toHaveAttribute('data-phase', 'still');
  const geometry = await board.evaluate((element, layout) => {
    const svg = element.querySelector<SVGSVGElement>(`[data-layout="${layout}"]`)!;
    const matrix = svg.getScreenCTM()!;
    const center = (node: Element) => {
      const { x, y, width, height } = node.getBoundingClientRect();
      return { x: x + width / 2, y: y + height / 2 };
    };
    const markOffsets = [...svg.querySelectorAll('.swb-fan line')].map((line, index) => {
      const node = element.querySelectorAll('.swb-node .swb-mark-tile')[index];
      const end = new DOMPoint(Number(line.getAttribute('x2')), Number(line.getAttribute('y2'))).matrixTransform(matrix);
      const point = center(node);
      const box = node.getBoundingClientRect();
      const radius = getComputedStyle(node).borderRadius;
      const pixels = parseFloat(radius) * (radius.endsWith('%') ? box.width / 100 : 1);
      return { offset: Math.hypot(end.x - point.x, end.y - point.y), round: box.width === box.height && pixels >= box.width / 2 };
    });
    const hub = element.querySelector('.swb-hub')!;
    const hubMark = center(hub);
    const hubWidth = hub.getBoundingClientRect().width;
    const cords = [...svg.querySelectorAll<SVGPathElement>('.swb-transit')].map((path) => {
      const mark = element.querySelector(`.swb-node[data-app="${path.dataset.app}"]`)!.getBoundingClientRect();
      const from = path.getPointAtLength(0).matrixTransform(matrix);
      const to = path.getPointAtLength(path.getTotalLength()).matrixTransform(matrix);
      return {
        cubic: path.getAttribute('d')?.includes(' C'),
        markOffset: Math.abs(Math.hypot(from.x - mark.x - mark.width / 2, from.y - mark.y - mark.height / 2) - (mark.width / 2 + 1)),
        hubOffset: Math.abs(Math.hypot(to.x - hubMark.x, to.y - hubMark.y) - (hubWidth / 2 + 3)),
      };
    });
    return { markOffsets, cords, width: svg.viewBox.baseVal.width, height: svg.viewBox.baseVal.height };
  }, wide ? 'wide' : 'compact');
  const layout = wide ? boards.wide : boards.compact;
  expect([geometry.width, geometry.height]).toEqual([layout.width, layout.height]);
  expect(geometry.markOffsets).toHaveLength(heroApps.length);
  for (const mark of geometry.markOffsets) {
    expect(mark.round).toBe(true);
    expect(mark.offset).toBeLessThan(1);
  }
  expect(geometry.cords).toHaveLength(2);
  for (const cord of geometry.cords) {
    expect(cord.cubic).toBe(true);
    expect(cord.markOffset).toBeLessThan(1);
    expect(cord.hubOffset).toBeLessThan(1);
  }
});

test('live cord bounds never intersect the lead-in, headline or line stack', async ({ page }) => {
  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator('.swb-board');
  await expect(board).toHaveAttribute('data-running', '');
  await page.clock.runFor(PAIR_ACTIVE_MS);
  await expect(board).toHaveAttribute('data-phase', 'retract');
  await page.clock.runFor(PAIR_RELEASE_MS);
  await expect(board).toHaveAttribute('data-phase', 'settle');
  await page.clock.runFor(PAIR_MARK_MS + PAIR_DRAW_MS + 80);
  await expect(board).toHaveAttribute('data-phase', 'packet-a');
  const paths = board.locator('.swb-board-art:visible .swb-transit');
  await expect(paths).toHaveCount(2);
  expect(await paths.evaluateAll((cords) => {
    const text = document.querySelector('.swb-hero-heading')!.getBoundingClientRect();
    const panel = document.querySelector('.swb-board')!.getBoundingClientRect();
    return cords.every((cord) => {
      const path = cord.getBoundingClientRect();
      return path.top > text.bottom && path.top >= panel.top && path.bottom <= panel.bottom &&
        path.left >= panel.left && path.right <= panel.right;
    });
  })).toBe(true);
});

test('the line stack and controls frame the board without a setup caption', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  await expect(page.locator('.swb-hero figcaption')).toHaveCount(0);
  const stack = (await page.locator('.swb-line-stack').boundingBox())!;
  const board = (await page.locator('.swb-board').boundingBox())!;
  const actions = (await page.locator('[data-hero-actions]').boundingBox())!;
  expect(board.y).toBeGreaterThan(stack.y + stack.height);
  expect(actions.y).toBeGreaterThan(board.y + board.height);
});

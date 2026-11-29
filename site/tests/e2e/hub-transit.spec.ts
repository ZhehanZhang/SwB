import { expect, test } from '@playwright/test';
import { BOARD } from '../../lib/hero-diagram';
import { heroApps, PAIR_ACTIVE_MS } from '../../lib/live';
import { pauseHeroClock } from './hero-seed';

test('active cords draw to full contrast and retract on the same curve', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'light', reducedMotion: 'no-preference' });
  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator('.swb-board');
  await expect(board).toHaveAttribute('data-running', '');
  const cords = board.locator('.swb-transit[data-active]');
  const paths = board.locator('.swb-retract[data-retract]');
  const offset = (path: Element) => Number(path.getAttribute('stroke-dashoffset'));
  const shape = (path: Element) => path.getAttribute('d');
  await page.clock.runFor(140);
  for (const amount of await cords.evaluateAll((items) => items.map((path) => Number(path.getAttribute('stroke-dashoffset'))))) {
    expect(amount).toBeGreaterThan(0);
    expect(amount).toBeLessThan(1);
  }
  await page.clock.runFor(400);
  expect(await cords.evaluateAll((items) => items.map((path) => getComputedStyle(path).stroke)).then((colors) => colors.sort()))
    .toEqual(['rgb(46, 125, 79)', 'rgb(47, 91, 211)']);
  expect(await cords.evaluateAll((items) => items.map((path) => Number(path.getAttribute('stroke-dashoffset'))))).toEqual([0, 0]);
  const original = await cords.evaluateAll((items) => items.map((path) => path.getAttribute('d')).sort());
  await page.clock.runFor(PAIR_ACTIVE_MS - 540);
  await expect(paths).toHaveCount(2);
  await expect(cords).toHaveCount(0);
  expect(await paths.evaluateAll((items) => items.map((path) => path.getAttribute('d')).sort())).toEqual(original);
  const retract = await paths.evaluateAll((items) => items.map((path) => Number(path.getAttribute('stroke-dashoffset'))));
  await page.clock.runFor(140);
  for (const [i, path] of (await paths.all()).entries()) {
    const amount = await path.evaluate(offset);
    expect(amount).toBeGreaterThan(retract[i]);
    expect(amount).toBeLessThan(1);
  }
  expect((await Promise.all((await paths.all()).map((path) => path.evaluate(shape)))).sort()).toEqual(original);
  await page.clock.runFor(180);
  await expect(paths).toHaveCount(0);
});

test('the same DOM packet follows each cord and crosses the hub', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.goto('/');
  const board = page.locator('.swb-board');
  await expect(board.locator('.swb-hub-pulse:visible')).toBeVisible();
  const hub = board.locator('.swb-hub');
  const before = await hub.boundingBox();
  const travel = await board.evaluate((element, center) => new Promise<{ movement: number; crossed: boolean; followsCord: boolean }>((resolve) => {
    const svg = element.querySelector('svg')!;
    const pulse = svg.querySelector('.swb-hub-pulse')!;
    let start: { x: number; y: number; time: number } | undefined;
    let phase = 0;
    let movement = 0;
    let crossed = false;
    let followsCord = true;
    const end = performance.now() + 4500;
    const sample = (time: number) => {
      if (pulse.hasAttribute('data-flow')) {
        const x = Number(pulse.getAttribute('cx'));
        const y = Number(pulse.getAttribute('cy'));
        const cord = svg.querySelector<SVGPathElement>('.swb-transit[data-flow]')!;
        followsCord &&= cord.isPointInStroke(new DOMPoint(x, y));
        const distance = Math.hypot(x - center.x, y - center.y);
        if (distance > 65 && phase === 0) phase = 1;
        if (distance < 30 && phase === 1) phase = 2;
        if (distance > 65 && phase === 2) crossed = true;
        if (!start) start = { x, y, time };
        else if (time - start.time >= 300) {
          movement = Math.max(movement, Math.hypot(x - start.x, y - start.y));
          start = { x, y, time };
        }
      } else {
        start = undefined;
        phase = 0;
      }
      if ((crossed && movement > 50) || time >= end) resolve({ crossed, movement, followsCord });
      else requestAnimationFrame(sample);
    };
    requestAnimationFrame(sample);
  }), BOARD.hub);
  expect(travel.movement).toBeGreaterThan(50);
  expect(travel.crossed).toBe(true);
  expect(travel.followsCord).toBe(true);
  expect(await hub.boundingBox()).toEqual(before);
});

test('reduced motion shows only still hub connections', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.clock.install();
  await page.goto('/');
  const board = page.locator('.swb-board');
  const active = board.locator('.swb-transit[data-active]');
  await expect(active).toHaveCount(2);
  await expect(board.locator('.swb-transit[data-flow]')).toHaveCount(0);
  await expect(board.locator('.swb-hub-pulse:visible')).toHaveCount(0);
  await expect(board.getByRole('button', { name: 'Claude', exact: true })).toHaveCSS('animation-name', 'none');
  await expect(board.getByRole('button', { name: 'Claude', exact: true }).locator('.swb-mark-tile')).toHaveCSS('animation-name', 'none');
  const pair = () => active.evaluateAll((items) => items.map((path) => path.getAttribute('data-app')).sort());
  const first = await pair();
  const chips = await page.locator('.swb-chip-on').evaluateAll((items) => items.map((chip) => chip.getAttribute('data-hero-app')).sort());
  expect(first).toEqual(chips);
  const orientation = await board.locator('.swb-rotation').getAttribute('transform');
  await page.clock.fastForward(5000);
  expect(await pair()).toEqual(first);
  await expect(board.locator('.swb-rotation')).toHaveAttribute('transform', orientation!);
  await expect(board.locator('.swb-hub-pulse:visible')).toHaveCount(0);
});

for (const [theme, idle, a, b] of [
  ['light', 'rgb(228, 228, 231)', 'rgb(47, 91, 211)', 'rgb(46, 125, 79)'],
  ['dark', 'rgb(63, 63, 70)', 'rgb(107, 143, 240)', 'rgb(79, 174, 120)'],
] as const) {
  test(`${theme} hub keeps the fan faint and emphasizes the two active cords`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' });
    await page.goto('/');
    await expect(page.locator('html')).toHaveClass(new RegExp(`\\b${theme}\\b`));
    const board = page.locator('.swb-board');
    await expect(board.locator('.swb-fan line')).toHaveCount(heroApps.length);
    expect(await board.locator('.swb-fan line').evaluateAll((lines) => lines.map((line) => getComputedStyle(line).stroke)))
      .toEqual(Array(heroApps.length).fill(idle));
    await expect(board.locator('.swb-transit[data-active]')).toHaveCount(2);
    const idleCords = board.locator('.swb-transit:not([data-active])');
    await expect(idleCords).toHaveCount(heroApps.length - 2);
    expect(await idleCords.evaluateAll((paths) => paths.every((path) => getComputedStyle(path).visibility === 'hidden'))).toBe(true);
    for (const [index, stroke] of [a, b].entries()) {
      const active = board.locator(`.swb-transit[data-endpoint="${index}"][data-active]`);
      await expect(active).toHaveCSS('stroke', stroke);
      await expect(active).toHaveCSS('fill', 'none');
      await expect(active).toHaveCSS('visibility', 'visible');
      await expect(active).toHaveCSS('stroke-dashoffset', '0px');
    }
  });
}

test('the fan meets every round mark and the cubic cords meet the title and hub', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  const board = page.locator('.swb-board');
  const geometry = await board.evaluate((element, { width, height, hub }) => {
    const svg = element.querySelector('svg')!;
    const matrix = svg.getScreenCTM()!;
    const center = (node: Element) => {
      const { x, y, width, height } = node.getBoundingClientRect();
      return { x: x + width / 2, y: y + height / 2 };
    };
    const markOffsets = [...element.querySelectorAll('.swb-fan line')].map((line, index) => {
      const node = element.querySelectorAll('.swb-node .swb-mark-tile')[index];
      const end = new DOMPoint(Number(line.getAttribute('x2')), Number(line.getAttribute('y2'))).matrixTransform(matrix);
      const point = center(node);
      const box = node.getBoundingClientRect();
      const radius = getComputedStyle(node).borderRadius;
      const pixels = parseFloat(radius) * (radius.endsWith('%') ? box.width / 100 : 1);
      return { offset: Math.hypot(end.x - point.x, end.y - point.y), round: box.width === box.height && pixels >= box.width / 2 };
    });
    const centerPoint = new DOMPoint(hub.x, hub.y).matrixTransform(matrix);
    const hubMark = center(element.querySelector('.swb-hub')!);
    const cords = [...svg.querySelectorAll<SVGPathElement>('.swb-transit[data-active]')].map((path) => {
      const index = Number(path.getAttribute('data-endpoint'));
      const mark = document.querySelectorAll('.swb-chip-on .swb-chip-mark')[index].getBoundingClientRect();
      const from = path.getPointAtLength(0).matrixTransform(matrix);
      const to = path.getPointAtLength(path.getTotalLength()).matrixTransform(matrix);
      return {
        cubic: path.getAttribute('d')?.includes(' C'),
        titleOffset: Math.hypot(from.x - mark.x - mark.width / 2, from.y - mark.bottom - 2),
        hubOffset: Math.hypot(to.x - centerPoint.x, to.y - centerPoint.y),
      };
    });
    return {
      viewBoxCorrect: svg.viewBox.baseVal.width === width && svg.viewBox.baseVal.height === height,
      hubOffset: Math.hypot(hubMark.x - centerPoint.x, hubMark.y - centerPoint.y),
      markOffsets, cords,
    };
  }, BOARD);
  expect(geometry.viewBoxCorrect).toBe(true);
  expect(geometry.hubOffset).toBeLessThan(1);
  expect(geometry.markOffsets).toHaveLength(heroApps.length);
  for (const mark of geometry.markOffsets) {
    expect(mark.round).toBe(true);
    expect(mark.offset).toBeLessThan(1);
  }
  expect(geometry.cords).toHaveLength(2);
  for (const cord of geometry.cords) {
    expect(cord.cubic).toBe(true);
    expect(cord.titleOffset).toBeLessThan(1);
    expect(cord.hubOffset).toBeLessThan(24);
  }
});

test('the pair heading and the CTA frame the diagram without a setup caption', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  await expect(page.locator('.swb-hero figcaption')).toHaveCount(0);
  const heading = (await page.locator('#landing-heading').boundingBox())!;
  const board = (await page.locator('.swb-board').boundingBox())!;
  const actions = (await page.locator('[data-hero-actions]').boundingBox())!;
  expect(board.y).toBeGreaterThan(heading.y + heading.height);
  expect(actions.y).toBeGreaterThan(board.y + board.height);
});

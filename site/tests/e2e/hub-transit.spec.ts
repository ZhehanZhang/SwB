import { expect, test } from '@playwright/test';
import { EXCHANGE_PACKET_MS } from '../../lib/hero-exchange';
import { PAIR_ACTIVE_MS, PAIR_LEG_MS, PAIR_PULSE_MS } from '../../lib/live';
import { expectAttached, heroArt, heroBoard, lineSlot, measureBoard } from './hero-geometry';
import { holdHome, pauseHeroClock } from './hero-seed';

test.beforeEach(async ({ page }) => {
  await holdHome(page);
});

test('one packet travels from A through a 120 ms hub pulse to B and then leaves the SVG', async ({ page }, info) => {
  test.skip(info.project.name === '390', 'Phones run no packet');
  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator(heroBoard);
  const art = board.locator(heroArt);
  const packet = art.locator('.swb-hub-pulse');
  await expect(board).toHaveAttribute('data-running', '');
  await expect(packet).toHaveCount(0);
  const resting = await measureBoard(board);
  await page.clock.runFor(PAIR_ACTIVE_MS);
  await expect(board).toHaveAttribute('data-phase', 'lift');
  await expect(packet).toHaveCount(0);
  await page.clock.runFor(EXCHANGE_PACKET_MS + 100);
  await expect(board).toHaveAttribute('data-phase', 'packet-a');
  const sample = async (side: 'a' | 'b') => {
    await expect(packet).toHaveCount(1);
    return packet.evaluate((element, id) => {
      const shape = element as SVGCircleElement | SVGEllipseElement;
      const path = shape.ownerSVGElement!.querySelector<SVGPathElement>(`path[data-slot-cord="${id}"]`)!;
      const p = new DOMPoint(shape.cx.baseVal.value, shape.cy.baseVal.value)
        .matrixTransform(shape.getScreenCTM()!).matrixTransform(path.getScreenCTM()!.inverse());
      const { x, y } = p;
      const length = path.getTotalLength();
      const steps = Math.ceil(length * 2);
      let gap = Infinity;
      for (let i = 0; i <= steps; i++) {
        const q = path.getPointAtLength(length * i / steps);
        gap = Math.min(gap, Math.hypot(x - q.x, y - q.y));
      }
      return { x, y, length, onPath: gap <= .5 };
    }, side);
  };
  const first = await sample('a');
  await page.clock.runFor(300);
  const second = await sample('a');
  expect(first.onPath && second.onPath).toBe(true);
  expect(Math.hypot(second.x - first.x, second.y - first.y)).toBeGreaterThan(first.length * .4);
  await page.clock.runFor(PAIR_LEG_MS - 400 + 60);
  await expect(board).toHaveAttribute('data-phase', 'hub');
  await expect(packet).toHaveCount(0);
  const pulsed = await measureBoard(board);
  expect(pulsed.hub.diameter / resting.hub.diameter).toBeCloseTo(1.06, 2);
  expectAttached(pulsed, 'hub pulse');
  await page.clock.runFor(PAIR_PULSE_MS - 60 + 100);
  await expect(board).toHaveAttribute('data-phase', 'packet-b');
  const third = await sample('b');
  await page.clock.runFor(300);
  const fourth = await sample('b');
  expect(third.onPath && fourth.onPath).toBe(true);
  expect(Math.hypot(fourth.x - third.x, fourth.y - third.y)).toBeGreaterThan(third.length * .4);
  await page.clock.runFor(PAIR_LEG_MS - 400 + 40);
  await expect(board).toHaveAttribute('data-phase', 'still');
  await expect(packet).toHaveCount(0);
});

test('the line slot sits between the board and controls without a setup caption', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await page.goto('/');
  await expect(page.locator('.swb-hero figcaption')).toHaveCount(0);
  const slot = (await page.locator(lineSlot).boundingBox())!;
  const board = (await page.locator(heroBoard).boundingBox())!;
  const actions = (await page.locator('[data-hero-actions]').boundingBox())!;
  expect(slot.y).toBeGreaterThan(board.y + board.height);
  expect(actions.y).toBeGreaterThan(slot.y + slot.height);
});

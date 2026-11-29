import { expect, test } from '@playwright/test';
import { heroApps, PAIR_ACTIVE_MS, PAIR_RELEASE_MS } from '../../lib/live';
import { pauseHeroClock, seedHero } from './hero-seed';

test('every endpoint is reachable and hover then keyboard updates the two named ends', async ({ page }) => {
  await page.goto('/');
  const board = page.locator('.swb-board');
  const caption = page.locator('[data-hero-pair]');
  const chips = caption.locator('.swb-chip-on');
  await expect(caption.locator('.swb-between-text')).toHaveText('talks to');
  const actions = page.locator('[data-hero-actions]');
  await expect(actions.locator('a > svg')).toHaveCount(2);
  await expect(actions.locator('.swb-mark-tile')).toHaveCount(0);
  expect(await actions.locator('a > svg').evaluateAll((icons) =>
    icons.map((icon) => [icon.getBoundingClientRect().width, icon.getBoundingClientRect().height]),
  )).toEqual([[16, 16], [16, 16]]);
  await expect(board.getByRole('button')).toHaveCount(heroApps.length);
  for (const { label } of heroApps) await expect(board.getByRole('button', { name: label, exact: true })).toBeVisible();
  expect(await board.locator('img').evaluateAll((images) =>
    Promise.all(images.map((image) => (image as HTMLImageElement).decode().then(() => true, () => false))),
  )).toEqual(Array(await board.locator('img').count()).fill(true));
  expect(await board.getByRole('button', { name: 'GitHub' }).locator('.swb-mark-tile').evaluate(
    (tile) => getComputedStyle(tile).borderRadius,
  )).toBe('50%');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(page.viewportSize()!.width);

  await board.getByRole('button', { name: 'Claude Projects' }).hover();
  await expect(chips.first()).toHaveText('Claude Projects');
  await board.getByRole('button', { name: 'Paseo' }).focus();
  await page.keyboard.press('Space');
  await expect(chips.last()).toHaveText('Paseo');
  await expect(board.getByRole('button', { name: 'Paseo', pressed: true })).toBeVisible();
  await expect(board.getByRole('button', { pressed: true })).toHaveCount(2);
});

test('the cord retracts, redraws the new pair and sends a packet', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await seedHero(page);
  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator('.swb-board');
  await expect(board).toHaveAttribute('data-running', '');
  const pair = page.locator('[data-hero-pair]');
  const rotation = board.locator('.swb-rotation');
  const before = await rotation.getAttribute('transform');
  await page.clock.runFor(PAIR_ACTIVE_MS);
  await expect(board.locator('.swb-transit[data-active]')).toHaveCount(0);
  await expect(board.locator('.swb-retract[data-retract]')).toHaveCount(2);
  await expect(rotation).not.toHaveAttribute('transform', before!);
  await page.clock.runFor(PAIR_RELEASE_MS);
  await expect(pair).toHaveAttribute('data-hero-pair', '2');
  await expect(board.locator('.swb-transit[data-active]')).toHaveCount(2);
  await page.clock.runFor(PAIR_RELEASE_MS + 40);
  const packet = board.locator('.swb-hub-pulse[data-flow]');
  await expect(packet).toHaveCount(1);
  const first = await packet.getAttribute('cx');
  await page.clock.runFor(180);
  await expect(packet).not.toHaveAttribute('cx', first!);
});

test('the node and scene follow pointer drags and spring back', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await page.goto('/');
  const board = page.locator('.swb-board');
  const node = board.getByRole('button', { name: 'Slack', exact: true });
  const scene = board.locator('.swb-scene');
  await board.scrollIntoViewIfNeeded();
  const point = (box: { x: number; y: number; width: number; height: number }) => ({ x: box.x + box.width / 2, y: box.y + box.height / 2 });
  for (const [target, origin] of [[node, point((await node.boundingBox())!)], [scene, point((await board.locator('.swb-hub').boundingBox())!)]] as const) {
    const start = (await target.boundingBox())!;
    await page.mouse.move(origin.x, origin.y);
    await page.mouse.down();
    await page.mouse.move(origin.x - 30, origin.y + 20, { steps: 6 });
    await expect(board).toHaveAttribute('data-dragging', '');
    await expect.poll(async () => Math.abs((await target.boundingBox())!.x - start.x)).toBeGreaterThan(15);
    await page.mouse.up();
    await expect(board).not.toHaveAttribute('data-dragging', '');
    await expect.poll(async () => Math.abs((await target.boundingBox())!.x - start.x)).toBeLessThan(1);
  }
});

test('motion and idle cycling pause offscreen and with a hidden tab', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator('.swb-board');
  const pair = page.locator('[data-hero-pair]');
  await expect(board).toHaveAttribute('data-running', '');
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  await expect(board).not.toHaveAttribute('data-running', '');
  const rotation = board.locator('.swb-rotation');
  const before = await rotation.getAttribute('transform');
  await page.clock.fastForward(PAIR_ACTIVE_MS + PAIR_RELEASE_MS);
  await expect(pair).toHaveAttribute('data-hero-pair', '1');
  await expect(rotation).toHaveAttribute('transform', before!);
  await board.scrollIntoViewIfNeeded();
  await expect(board).toHaveAttribute('data-running', '');
  await page.evaluate(() => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: true });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await expect(board).not.toHaveAttribute('data-running', '');
  await page.clock.fastForward(PAIR_ACTIVE_MS + PAIR_RELEASE_MS);
  await expect(pair).toHaveAttribute('data-hero-pair', '1');
  await page.evaluate(() => {
    Reflect.deleteProperty(document, 'hidden');
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await expect(board).toHaveAttribute('data-running', '');
});

test.describe('touch with reduced motion', () => {
  test.use({ hasTouch: true, reducedMotion: 'reduce' });

  test('taps change A and B instantly while rotation and idle cycling stay stopped', async ({ page }) => {
    await pauseHeroClock(page);
    await page.goto('/');
    const board = page.locator('.swb-board');
    const caption = page.locator('[data-hero-pair]');
    const rotation = board.locator('.swb-rotation');
    const before = await rotation.getAttribute('transform');
    await board.getByRole('button', { name: 'OpenClaw', exact: true }).tap();
    await board.getByRole('button', { name: 'WeChat ClawBot', exact: true }).tap();
    await expect(caption.locator('.swb-chip-on')).toHaveText(['OpenClaw', 'WeChat ClawBot']);
    await expect(board.locator('.swb-transit[data-active]')).toHaveCount(2);
    await expect(board.locator('.swb-transit[data-active]').first()).toHaveCSS('stroke-dashoffset', '0px');
    await expect(board.locator('[data-flow], [data-retract]')).toHaveCount(0);
    await page.clock.fastForward(PAIR_ACTIVE_MS + PAIR_RELEASE_MS);
    await expect(caption.locator('.swb-chip-on')).toHaveText(['OpenClaw', 'WeChat ClawBot']);
    await expect(rotation).toHaveAttribute('transform', before!);
  });

  test('a finger drags a node and reduced motion returns it instantly on release', async ({ page }) => {
    await page.goto('/');
    const board = page.locator('.swb-board');
    const node = board.getByRole('button', { name: 'Slack', exact: true });
    await node.scrollIntoViewIfNeeded();
    const box = (await node.boundingBox())!;
    const x = box.x + box.width / 2;
    const y = box.y + box.height / 2;
    const cdp = await page.context().newCDPSession(page);
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [{ x, y }] });
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: x - 30, y: y + 15 }] });
    await expect(board).toHaveAttribute('data-dragging', '');
    expect((await node.boundingBox())!.x).toBeCloseTo(box.x - 30);
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await expect(board).not.toHaveAttribute('data-dragging', '');
    expect((await node.boundingBox())!.x).toBeCloseTo(box.x);
  });
});

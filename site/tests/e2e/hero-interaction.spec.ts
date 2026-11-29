import { expect, test } from '@playwright/test';
import { integrate } from '../../lib/hero-diagram';
import { heroApps, PAIR_ACTIVE_MS, PAIR_CYCLE_MS, PAIR_IDLE_MS } from '../../lib/live';
import { heroCord, lineSlot } from './hero-geometry';
import { liveMark, pauseHeroClock, seedHero } from './hero-seed';

test('every mark is reachable, hover previews it, and keyboard presses patch the headline at once and announce the pair', async ({ page }) => {
  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator('.swb-board');
  const heading = page.locator('#landing-heading');
  const actions = page.locator('[data-hero-actions]');
  await expect(actions.locator('a > svg')).toHaveCount(2);
  await expect(actions.locator('svg.lucide-bot')).toHaveCount(1);
  await expect(actions.locator('svg.lucide-bot')).toHaveAttribute('stroke-width', '2');
  await expect(actions.locator('.swb-mark-tile')).toHaveCount(0);
  expect(await actions.locator('a > svg').evaluateAll((icons) =>
    icons.map((icon) => [icon.getBoundingClientRect().width, icon.getBoundingClientRect().height]),
  )).toEqual([[16, 16], [16, 16]]);
  await expect(board.locator('.swb-node')).toHaveCount(heroApps.length);
  for (const { label } of heroApps) await expect(board.getByRole('button', { name: label, exact: true })).toBeVisible();
  expect(await board.locator('img').evaluateAll((images) =>
    Promise.all(images.map((image) => (image as HTMLImageElement).decode().then(() => true, () => false))),
  )).toEqual(Array(await board.locator('img').count()).fill(true));
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(page.viewportSize()!.width);

  const orca = board.getByRole('button', { name: 'Orca', exact: true });
  await orca.hover();
  await expect(orca).toHaveAttribute('data-preview', 'a');
  await expect(orca.locator('.swb-node-label')).toHaveCSS('font-size', '13px');
  const orcaCord = board.locator(`${heroCord}[data-mark="orca"]`);
  await expect(orcaCord).toHaveCSS('stroke-width', '1.75px');
  const hoverColor = await orcaCord.evaluate((path) => {
    const context = document.createElement('canvas').getContext('2d')!;
    context.fillStyle = getComputedStyle(path).stroke;
    context.fillRect(0, 0, 1, 1);
    return [...context.getImageData(0, 0, 1, 1).data];
  });
  for (const [value, expected] of hoverColor.map((value, i) => [value, [47, 91, 211, 179][i]])) {
    expect(Math.abs(value - expected)).toBeLessThanOrEqual(2);
  }
  await expect(heading).toHaveAccessibleName('Claude talks to ChatGPT');

  await orca.focus();
  await page.keyboard.press('ArrowRight');
  await expect(board.getByRole('button', { name: 'Paseo' })).toBeFocused();
  await page.keyboard.press('ArrowLeft');
  await expect(orca).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(orca).toHaveAttribute('aria-pressed', 'true');
  await expect(heading).toHaveAttribute('data-hero-pair', '2');
  await expect(board).toHaveAttribute('data-phase', 'lift');
  await expect(heading).toHaveAccessibleName('Orca talks to ChatGPT');
  await expect(page.locator('.swb-hero-heading [role="status"]')).toHaveText('Orca talks to ChatGPT');
  await board.getByRole('button', { name: 'Slack', exact: true }).press('Enter');
  await expect(heading).toHaveAttribute('data-hero-pair', '3');
  await expect(heading).toHaveAccessibleName('Orca talks to Slack');
  await expect(page.locator('.swb-hero-heading [role="status"]')).toHaveText('Orca talks to Slack');
});

test('a press pauses the cycle for eight seconds', async ({ page }) => {
  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator('.swb-board');
  const heading = page.locator('#landing-heading');
  await board.getByRole('button', { name: 'Orca' }).press('Enter');
  await expect(board).toHaveAttribute('data-phase', 'lift');
  await expect(heading).toHaveAccessibleName('Orca talks to ChatGPT');
  await page.clock.runFor(PAIR_IDLE_MS - 1);
  await expect(heading).toHaveAttribute('data-hero-pair', '2');
  await page.clock.runFor(1);
  await expect(heading).toHaveAttribute('data-hero-pair', '3');
  await expect(board).toHaveAttribute('data-phase', 'lift');
});

for (const resume of ['Escape', 'SwB'] as const) {
  test(`${resume} resumes the auto-cycle after a press`, async ({ page }) => {
    await pauseHeroClock(page);
    await page.goto('/');
    const board = page.locator('.swb-board');
    const heading = page.locator('#landing-heading');
    const orca = board.getByRole('button', { name: 'Orca' });
    await orca.press('Enter');
    await expect(heading).toHaveAttribute('data-hero-pair', '2');
    await page.clock.runFor(2000);
    if (resume === 'Escape') await page.keyboard.press('Escape');
    else await board.getByRole('button', { name: 'SwB', exact: true }).click();
    await page.clock.runFor(PAIR_ACTIVE_MS - 1);
    await expect(heading).toHaveAttribute('data-hero-pair', '2');
    await page.clock.runFor(1);
    await expect(heading).toHaveAttribute('data-hero-pair', '3');
  });
}

test('a node lifts to 1.05, stretches its spoke, and springs back with the specified constants', async ({ page }) => {
  const spring = { x: 10, y: 0, vx: 0, vy: 0 };
  integrate(spring, 1000 / 120);
  expect(spring.vx).toBeCloseTo(-2600 / 120, 8);
  const { x, vx } = spring;
  integrate(spring, 1000 / 120);
  expect(spring.vx).toBeCloseTo(vx + (-260 * x - 22 * vx) / 120, 8);

  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator('.swb-board');
  await expect(board).toHaveAttribute('data-running', '');
  const node = board.getByRole('button', { name: 'Slack', exact: true });
  const fan = board.locator(`${heroCord}[data-mark="slack"]`);
  await node.evaluate(element => element.scrollIntoView({ block: 'center', behavior: 'instant' }));
  const box = (await node.boundingBox())!;
  const d = await fan.getAttribute('d');
  const x0 = box.x + box.width / 2;
  const y0 = box.y + box.height / 2;
  await page.mouse.move(x0, y0);
  await page.mouse.down();
  await page.mouse.move(x0 - 30, y0 + 20, { steps: 6 });
  await page.clock.runFor(32);
  await expect(board).toHaveAttribute('data-dragging', /\d+/);
  const held = (await node.boundingBox())!;
  expect(held.width / box.width).toBeCloseTo(1.05, 1);
  await expect.poll(async () => Math.abs((await node.boundingBox())!.x - box.x)).toBeGreaterThan(25);
  await expect(fan).not.toHaveAttribute('d', d!);
  await page.mouse.up();
  await expect(board).not.toHaveAttribute('data-dragging', /\d+/);
  await page.clock.runFor(600);
  await expect.poll(async () => Math.abs((await node.boundingBox())!.x - box.x)).toBeLessThan(4);
});

test('the clock and rotating lines pause offscreen and in a hidden tab', async ({ page }) => {
  await seedHero(page);
  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator('.swb-board');
  const heading = page.locator('#landing-heading');
  const stack = page.locator(lineSlot);
  await expect(board).toHaveAttribute('data-running', '');
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
  await expect(board).not.toHaveAttribute('data-running', '');
  await page.clock.fastForward(PAIR_CYCLE_MS * 2);
  await expect(heading).toHaveAttribute('data-hero-pair', '1');
  await expect(stack).toHaveAttribute('data-line-turn', '0');
  await board.scrollIntoViewIfNeeded();
  await expect(board).toHaveAttribute('data-running', '');
  await page.evaluate(() => {
    Object.defineProperty(document, 'hidden', { configurable: true, value: true });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await expect(board).not.toHaveAttribute('data-running', '');
  await page.clock.fastForward(PAIR_CYCLE_MS * 2);
  await expect(heading).toHaveAttribute('data-hero-pair', '1');
  await expect(stack).toHaveAttribute('data-line-turn', '0');
  await page.evaluate(() => {
    Reflect.deleteProperty(document, 'hidden');
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await expect(board).toHaveAttribute('data-running', '');
  await page.clock.runFor(PAIR_ACTIVE_MS);
  await expect(board).toHaveAttribute('data-phase', 'lift');
});

test.describe('touch with reduced motion', () => {
  test.use({ hasTouch: true, reducedMotion: 'reduce' });

  test('each tap updates the pair instantly and keeps the stack and packet still', async ({ page }) => {
    await pauseHeroClock(page);
    await page.goto('/');
    const board = page.locator('.swb-board');
    const heading = page.locator('#landing-heading');
    const openclaw = board.getByRole('button', { name: 'OpenClaw' });
    await openclaw.tap();
    await expect(heading).toHaveAccessibleName('OpenClaw talks to ChatGPT');
    await board.getByRole('button', { name: 'WeChat ClawBot' }).tap();
    await expect(heading).toHaveAccessibleName('OpenClaw talks to WeChat ClawBot');
    for (const [side, id] of [['a', 'openclaw'], ['b', 'wechat']] as const) {
      await expect(liveMark(page, side)).toHaveAttribute('data-app', id);
      await expect(board.locator(`${heroCord}[data-mark="${id}"]`)).toHaveCSS('stroke-dashoffset', '0px');
    }
    await expect(board.locator('.swb-hub-pulse')).toHaveCount(0);
    await page.clock.fastForward(PAIR_CYCLE_MS * 2);
    await expect(heading).toHaveAccessibleName('OpenClaw talks to WeChat ClawBot');
    await expect(page.locator(lineSlot)).toHaveAttribute('data-line-turn', '0');
  });

  test('horizontal touch pans after 8 px, clamps at 120, and leaves vertical scroll to the page', async ({ page }) => {
    await page.goto('/');
    const board = page.locator('.swb-board');
    await board.scrollIntoViewIfNeeded();
    const node = board.getByRole('button', { name: 'Slack', exact: true });
    const box = (await board.boundingBox())!;
    const origin = (await node.boundingBox())!;
    const hub = await board.locator('.swb-hub').boundingBox();
    const x = box.x + box.width * .22;
    const y = box.y + box.height * .28;
    const cdp = await page.context().newCDPSession(page);
    const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', dx = 0, dy = 0) =>
      cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x: x + dx, y: y + dy }] });
    await touch('touchStart');
    await touch('touchMove', 7);
    await expect(board).not.toHaveAttribute('data-dragging', '-1');
    await touch('touchMove', 8);
    await expect(board).toHaveAttribute('data-dragging', '-1');
    await touch('touchMove', 150);
    await expect.poll(async () => (await node.boundingBox())!.x - origin.x).toBeCloseTo(120, 0);
    expect(await board.locator('.swb-hub').boundingBox()).toEqual(hub);
    expect(await board.locator('.swb-hub').evaluate(node => {
      const box = node.getBoundingClientRect();
      return [[.2, .5], [.5, .5], [.5, .75], [.8, .5]].every(([x, y]) =>
        node.contains(document.elementFromPoint(box.x + x * box.width, box.y + y * box.height)));
    })).toBe(true);
    await touch('touchEnd');
    await expect(board).not.toHaveAttribute('data-dragging', '-1');
    expect((await node.boundingBox())!.x).toBeCloseTo(origin.x, 0);

    const before = await page.evaluate(() => window.scrollY);
    await touch('touchStart');
    await touch('touchMove', 2, -40);
    await touch('touchMove', 4, -110);
    await touch('touchEnd');
    await expect(board).not.toHaveAttribute('data-dragging', '-1');
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(before);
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
    await expect(board).toHaveAttribute('data-dragging', /\d+/);
    await expect.poll(async () => {
      const moved = (await node.boundingBox())!;
      return Math.abs((moved.x + moved.width / 2) - (x - 30));
    }).toBeLessThanOrEqual(1);
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ x: x - 42, y: y + 19 }] });
    await expect(board).toHaveAttribute('data-dragging', /\d+/);
    await expect.poll(async () => {
      const held = (await node.boundingBox())!;
      return Math.abs(held.x + held.width / 2 - (x - 42));
    }).toBeLessThanOrEqual(1);
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await expect(board).not.toHaveAttribute('data-dragging', /\d+/);
    expect((await node.boundingBox())!.x).toBeCloseTo(box.x);
  });
});

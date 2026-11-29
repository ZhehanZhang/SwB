import { expect, test } from '@playwright/test';
import { EXCHANGE_PACKET_MS } from '../../lib/hero-exchange';
import { heroApps } from '../../lib/live';
import { circleGap, expectAttached, expectClearance, heroArt, heroBoard, heroCord, measureBoard } from './hero-geometry';
import { holdHome, pauseHeroClock, seedHero } from './hero-seed';

test.beforeEach(async ({ page }) => {
  await holdHome(page);
});

const themes = [
  ['light', { idle: 'rgb(212, 212, 216)', a: 'rgb(47, 91, 211)', b: 'rgb(46, 125, 79)' }],
  ['dark', { idle: 'rgb(63, 63, 70)', a: 'rgb(107, 143, 240)', b: 'rgb(79, 174, 120)' }],
] as const;

const distance = (a: { x: number; y: number }, b: { x: number; y: number }) => Math.hypot(a.x - b.x, a.y - b.y);

for (const [theme, colors] of themes) {
  test(`${theme} uses one attached cord primitive with a varied, clear fan at rest`, async ({ page, viewport }) => {
    const mobile = viewport!.width === 390;
    await page.emulateMedia({ colorScheme: theme, reducedMotion: 'reduce' });
    await pauseHeroClock(page);
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    const board = page.locator(heroBoard);
    await expect(board).toHaveAttribute('data-measured', '');
    await expect(page.locator('html')).toHaveClass(new RegExp(`\\b${theme}\\b`));
    await expect(board.locator(heroArt)).toHaveAttribute('data-layout', mobile ? 'compact' : 'wide');
    await expect.poll(async () => (await measureBoard(board)).cords.every(({ live, visible, portError, markError, hubError }) =>
      mobile ? !visible : (!live || portError <= 1) && (!live && !visible || (markError <= 1 && hubError <= 1)))).toBe(true);
    const frame = await measureBoard(board, true);
    expectAttached(frame, 'rest');
    expectClearance(frame, 'rest');
    expect(frame.packetCount).toBe(0);
    expect(frame.marks.map(({ id }) => id).sort()).toEqual(heroApps.map(({ kind }) => kind).sort());
    expect(frame.marks.filter(({ side }) => !side)).toHaveLength(20);
    expect(Math.abs(frame.hub.diameter - (mobile ? 80 : 120))).toBeLessThanOrEqual(1);
    expect(Math.abs(frame.hub.diameter - frame.hub.height)).toBeLessThanOrEqual(1);
    if (!mobile) expect(Math.abs(frame.hub.baselineGap - 96)).toBeLessThanOrEqual(1);
    const shown = frame.cords.filter(({ visible }) => visible);
    if (mobile) {
      expect(shown.map(({ id }) => id), 'phones draw no lines').toEqual([]);
      expect(frame.artifactsShown, 'phones show no artifacts').toBe(0);
    } else {
      for (const mark of frame.marks.filter(({ side }) => side)) expect(mark.width, 'headline mark ' + mark.id).toBeCloseTo(96, 0);
      const rx = Math.min(640, (frame.viewportWidth - 80) / 2), scale = .94 * Math.min(1, rx / 640);
      const fan = frame.marks.filter(({ side }) => !side).sort((a, b) => a.index! - b.index!);
      for (const mark of fan.slice(0, 14)) {
        expect(mark.width, 'outer mark ' + mark.id).toBeGreaterThanOrEqual(64 * scale - .1);
        expect(mark.width, 'outer mark ' + mark.id).toBeLessThanOrEqual(80 * scale + .1);
      }
      for (const mark of fan.slice(14)) {
        expect(mark.width, 'inner mark ' + mark.id).toBeGreaterThanOrEqual(48 * scale - .1);
        expect(mark.width, 'inner mark ' + mark.id).toBeLessThanOrEqual(60 * scale + .1);
      }
      for (const cord of frame.cords.filter(({ live }) => !live)) {
        expect(cord.width, 'idle spoke ' + cord.id).toBeCloseTo(1, 1);
        expect(cord.opacity, 'idle spoke ' + cord.id).toBeCloseTo(.55, 2);
      }
      await expect(board.locator('[data-artifact]:visible')).toHaveCount(4);
      for (const artifact of frame.artifacts) {
        expect(Math.min(...frame.cords.map(({ artifactPoint }) => distance(artifact, artifactPoint)))).toBeLessThanOrEqual(1);
      }
    }
    const command = page.locator('[data-install-chip] code');
    await expect(command).toHaveText('$ uvx swb.one up');
    await expect(command).toHaveCSS('font-size', '14px');
    const boxed = await command.evaluate((code) => {
      const violations: string[] = [];
      for (let node: Element | null = code; node; node = node.parentElement) {
        const style = getComputedStyle(node);
        const sides = ['Top', 'Right', 'Bottom', 'Left'] as const;
        if (style.backgroundColor !== 'rgba(0, 0, 0, 0)' || style.backgroundImage !== 'none' || style.boxShadow !== 'none' ||
            sides.some((side) => parseFloat(style[`border${side}Width`]) || parseFloat(style[`padding${side}`]))) {
          violations.push(node.getAttribute('class') ?? node.tagName);
        }
        if (node.matches('.swb-hero-controls')) return violations;
      }
      return [...violations, 'missing actions row'];
    });
    expect(boxed).toEqual([]);

    for (const cord of frame.cords) {
      const side = frame.marks.find(({ id }) => id === cord.id)!.side as 'a' | 'b' | null;
      expect(cord.bearingError, cord.id).toBeLessThanOrEqual(1);
      expect(cord.formulaError ?? Infinity, cord.id).toBeLessThanOrEqual(.5);
      expect(cord.linecap, cord.id).toBe('round');
      expect(cord.vectorEffect, cord.id).toBe('non-scaling-stroke');
      expect(cord.fill, cord.id).toBe('none');
      expect(cord.stroke, cord.id).toBe(colors[side ?? 'idle']);
      expect(cord.width, cord.id).toBeCloseTo(mobile ? 0 : side ? 2.5 : 1, 2);
      if (side) {
        expect(cord.portRadius, cord.id).toBeCloseTo(4, 2);
        expect(cord.portColor, cord.id).toBe(cord.stroke);
      }
    }
    expect(frame.marks.filter(({ side }) => side).map(({ side }) => side).sort()).toEqual(['a', 'b']);
    for (const { id, side, center, width, height, round, opacity } of frame.marks) {
      expect(round, id).toBe(true);
      expect(Math.abs(width - height), id).toBeLessThanOrEqual(.1);
      expect(opacity, id).toBe(1);
      if (side) {
        expect(Math.abs(width - (mobile ? 44 : 96)), id).toBeLessThanOrEqual(1);
        expect(distance(center, frame.slots[side === 'a' ? 0 : 1].center), id).toBeLessThanOrEqual(1);
      }
    }

    const fan = frame.marks.filter(({ side }) => !side).sort((one, two) => one.index! - two.index!);
    expect(fan.map(({ index }) => index)).toEqual(Array.from({ length: 20 }, (_, i) => i));
    expect(new Set(fan.map(({ width }) => Math.round(width * 10))).size).toBeGreaterThanOrEqual(6);
    if (mobile) {
      for (const [arc, min, max] of [[fan.slice(0, 12), 40, 52], [fan.slice(12), 34, 42]] as const) {
        for (const mark of arc) {
          expect(mark.width, mark.id).toBeGreaterThanOrEqual(min - .05);
          expect(mark.width, mark.id).toBeLessThanOrEqual(max + .05);
        }
      }
    }
    const restingSizes = frame.marks.map(({ id, width }) => [id, width]);
    await page.clock.fastForward(10_000);
    expect((await measureBoard(board)).marks.map(({ id, width }) => [id, width])).toEqual(restingSizes);
    await page.reload();
    await page.evaluate(() => document.fonts.ready);
    await expect.poll(async () => (await measureBoard(board)).marks.map(({ id, width }) => [id, width])).toEqual(restingSizes);
  });

  test(`${theme} keeps the same ports and cords attached through six moving frames, then a drag and spring`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: 'no-preference' });
    await seedHero(page);
    await pauseHeroClock(page);
    await page.goto('/');
    await page.evaluate(() => document.fonts.ready);
    const board = page.locator(heroBoard);
    const art = board.locator(heroArt);
    await expect(board).toHaveAttribute('data-running', '');
    await page.evaluate(() => document.documentElement.removeAttribute('data-hero-home'));
    await page.clock.runFor(16);
    const fresh = await measureBoard(board);
    await page.clock.runFor(550);
    const before = await measureBoard(board);
    expectAttached(before, 'before the pair change');
    const drifting = before.marks.filter(({ side }) => !side).map((mark) => {
      const old = fresh.marks.find(({ id }) => id === mark.id)!;
      return { move: distance(mark.center, old.center), growth: Math.abs(mark.width / old.width - 1) };
    });
    expect(drifting.some(({ move, growth }) => move > .25 && growth > .002)).toBe(true);
    expect(Math.max(...drifting.map(({ move }) => move))).toBeLessThanOrEqual(Math.hypot(5 * 2 * Math.PI * .55 / 5.2, 4 * 2 * Math.PI * .55 / 7.8) + .1);
    await page.evaluate(() => document.documentElement.setAttribute('data-hero-home', ''));
    const incoming = ['orca'] as const;
    const outgoing = (['a', 'b'] as const).map((side) => before.marks.find((mark) => mark.side === side)!.id);
    const paths = await Promise.all([...incoming, ...outgoing].map(async (id) => ({
      id, handle: await art.locator(`${heroCord}[data-mark="${id}"]`).elementHandle(),
    })));
    for (const id of incoming) {
      await board.locator(`.swb-node[data-app="${id}"]`).evaluate((node) => (node as HTMLElement).focus({ preventScroll: true }));
      await page.keyboard.press('Enter');
    }
    await expect(board).toHaveAttribute('data-phase', 'lift');
    await expect(page.locator('#landing-heading')).toHaveAccessibleName('Orca talks to ChatGPT');
    const target = before.slots[0].center;
    const orca = (frame: typeof before) => frame.marks.find(({ id }) => id === 'orca')!;
    const atStart = distance(orca(before).center, target);
    expect(atStart).toBeGreaterThan(40);
    let lastCenter = orca(before).center;
    const widths: number[] = [];
    const strokes: string[] = [];
    const fades: { inWidth: number; outWidth: number }[] = [];
    for (const [i, delta] of [40, 40, 40, 40, 40, 80].entries()) {
      await page.clock.runFor(delta);
      const frame = await measureBoard(board);
      expectAttached(frame, `lift frame ${i + 1}`);
      expect(frame.packetCount).toBe(0);
      expect(distance(orca(frame).center, target), `lift frame ${i + 1}`).toBeGreaterThan(1);
      expect(distance(orca(frame).center, lastCenter), `lift frame ${i + 1}`).toBeGreaterThan(.25);
      lastCenter = orca(frame).center;
      for (const [j, id] of incoming.entries()) {
        const inMark = frame.marks.find((mark) => mark.id === id)!;
        const outMark = frame.marks.find((mark) => mark.id === outgoing[j])!;
        const label = `lift frame ${i + 1}, ${id}/${outMark.id}`;
        expect(distance(inMark.center, outMark.center), label).toBeGreaterThanOrEqual((inMark.width + outMark.width) / 2 - .1);
        expect(inMark.z, label).toBeGreaterThan(outMark.z);
        for (const mark of [inMark, outMark]) {
          const { x } = mark.center;
          expect(Math.min(x, frame.viewportWidth - x) - mark.width / 2, `${label}: ${mark.id} clears viewport edges`).toBeGreaterThanOrEqual(7.9);
          for (const obstacle of frame.laneObstacles) {
            expect(circleGap({ ...mark.center, size: mark.width }, obstacle), `${label}: ${mark.id} clears text`).toBeGreaterThanOrEqual(7.9);
          }
        }
        const inCord = frame.cords.find((cord) => cord.id === id)!;
        const outCord = frame.cords.find((cord) => cord.id === outMark.id)!;
        if (frame.layout === 'compact') {
          expect([inCord.width, outCord.width], label + ' draws no lines').toEqual([0, 0]);
        } else {
          expect(inCord.width, label).toBeGreaterThan(1.25);
          expect(inCord.width, label).toBeLessThan(2.5);
          expect(inCord.width + outCord.width, label).toBeCloseTo(3.75, 3);
        }
        if (j === 0) {
          widths.push(inCord.width);
          strokes.push(inCord.stroke);
        }
      }
    }
    expect(new Set(widths).size).toBe(6);
    expect(new Set(strokes).size).toBe(6);
    await page.clock.runFor(EXCHANGE_PACKET_MS - 280 - 20);
    await expect(board).toHaveAttribute('data-phase', 'lift');
    await page.clock.runFor(40);
    await expect(board).toHaveAttribute('data-phase', 'packet-a');
    const moved = await measureBoard(board, true);
    expectAttached(moved, 'after the pair change');
    expectClearance(moved, 'after the pair change');
    expect(distance(orca(moved).center, moved.slots[0].center)).toBeLessThanOrEqual(1);
    expect(moved.marks.filter(({ side }) => side).map(({ id }) => id).sort()).toEqual([...incoming, 'chatgpt'].sort());
    for (const [slot, side] of incoming.map((id, i) => [before.marks.find((mark) => mark.id === id)!.index, i === 0 ? 'a' : 'b'])) {
      const id = before.marks.find((mark) => mark.side === side)!.id;
      expect(moved.marks.find((mark) => mark.id === id)?.index, id).toBe(slot);
    }
    for (const { id, handle } of paths) {
      expect(await art.locator(`${heroCord}[data-mark="${id}"]`).evaluate((node, original) => node === original, handle), id).toBe(true);
    }
    await page.clock.runFor(2200);

    const dragged = board.locator('.swb-node[data-app="conductor"]');
    await dragged.evaluate((node) => node.scrollIntoView({ block: 'center', behavior: 'instant' }));
    const rest = await measureBoard(board);
    const mark = (frame: typeof before) => frame.marks.find(({ id }) => id === 'conductor')!;
    const cord = (frame: typeof before) => frame.cords.find(({ id }) => id === 'conductor')!;
    const home = mark(rest).center;
    const hub = rest.hub.center;
    const radius = distance(home, hub);
    const tangent = { x: (home.y - hub.y) / radius, y: (hub.x - home.x) / radius };
    const signedOffset = ({ x, y }: typeof home) => (x - home.x) * tangent.x + (y - home.y) * tangent.y;
    const direction = home.x > hub.x ? -1 : 1;
    expect(await dragged.evaluate((node, { x, y }) => node.contains(document.elementFromPoint(x, y)), home)).toBe(true);
    await page.mouse.move(home.x, home.y);
    await page.mouse.down();
    await page.mouse.move(home.x + direction * 28 * tangent.x, home.y + direction * 28 * tangent.y, { steps: 5 });
    await page.clock.runFor(20);
    await page.waitForTimeout(150);
    await expect(board).toHaveAttribute('data-dragging', /^\d+$/);
    const held = await measureBoard(board);
    const dragOffset = Math.abs(signedOffset(mark(held).center));
    expect(dragOffset).toBeGreaterThan(24);
    expect(mark(held).width / mark(rest).width).toBeCloseTo(1.05, 2);
    expect(cord(held).d).not.toBe(cord(rest).d);
    expectAttached(held, 'mid-drag');
    await page.mouse.up();
    await expect(board).not.toHaveAttribute('data-dragging', /^\d+$/);
    await page.clock.runFor(80);
    const returning = await measureBoard(board);
    const springOffset = Math.abs(signedOffset(mark(returning).center));
    expect(springOffset).toBeGreaterThan(2);
    expect(springOffset).toBeLessThan(dragOffset);
    expectAttached(returning, 'mid-spring');
    await page.clock.runFor(520);
    const released = await measureBoard(board);
    expect(Math.abs(signedOffset(mark(released).center))).toBeLessThanOrEqual(1);
    expect(distance(mark(released).center, home)).toBeLessThanOrEqual(3);
    expectAttached(released, '600 ms after release');
  });
}

import { expect, test } from '@playwright/test';
import { locales, localize } from '../../lib/i18n';
import { exchangeLanes, layout, type Point, type Slot } from '../../lib/hero-diagram';
import { circleGap, heroBoard, measureBoard } from './hero-geometry';

function pose(from: Slot, to: Slot, midpoint: Point, t: number): Slot {
  const bend = 4 * t * (1 - t);
  return {
    x: (1 - t) * from.x + t * to.x + bend * midpoint.x,
    y: (1 - t) * from.y + t * to.y + bend * midpoint.y,
    size: (1 - t) * from.size + t * to.size,
  };
}

for (const locale of locales) test(`${locale}: all fan positions can exchange with either headline slot without clipping or touching`, async ({ page, viewport }) => {
  test.setTimeout(60_000);
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const widths = viewport!.width === 390 ? [320, 390] : [1440];
  for (const width of widths) {
    await page.setViewportSize({ width, height: viewport!.height });
    await page.goto(localize(locale, '/'));
    await page.evaluate(() => document.fonts.ready);
    const board = page.locator(heroBoard);
    await expect(board).toHaveAttribute('data-measured', '');
    const frame = await measureBoard(board);
    const fan = frame.marks.filter(({ index }) => index !== null).sort((a, b) => a.index! - b.index!);
    expect(fan.map(({ index }) => index)).toEqual(Array.from({ length: 20 }, (_, i) => i));
    expect(frame.slots).toHaveLength(2);
    expect(frame.laneObstacles.length).toBeGreaterThanOrEqual(2);
    expect(frame.viewportWidth).toBe(width);
    expect(frame.boardOrigin.x).toBe(0);
    const relative = ({ x, y }: Point, size: number): Slot => ({ x, y: y - frame.boardOrigin.y, size });
    const hub = relative(frame.hub.center, frame.hub.diameter);
    const obstacles = frame.laneObstacles.map(({ left, top, right, bottom }) =>
      ({ left, top: top - frame.boardOrigin.y, right, bottom: bottom - frame.boardOrigin.y }));
    const { ranges } = layout(width);
    for (const { index, center, width: renderedDiameter } of fan) {
      const diameter = Math.max(renderedDiameter, ranges[index! < 14 ? 0 : 1][1]);
      const seat = relative(center, diameter);
      for (const [side, slot] of frame.slots.entries()) {
        const headline = relative(slot.center, slot.width);
        const { inward, outward } = exchangeLanes(seat, headline, hub, { width, obstacles });
        const minimum = { sides: { gap: Infinity, t: 0 }, text: { gap: Infinity, t: 0 }, pair: { gap: Infinity, t: 0 } };
        for (let sample = 0; sample <= 256; sample++) {
          const t = sample / 256;
          const incoming = pose(seat, headline, outward, t);
          const outgoing = pose(headline, seat, inward, t);
          for (const mark of [incoming, outgoing]) {
            const sides = Math.min(mark.x, width - mark.x) - mark.size / 2;
            if (sides < minimum.sides.gap) minimum.sides = { gap: sides, t };
            const text = Math.min(...obstacles.map((box) => circleGap(mark, box)));
            if (text < minimum.text.gap) minimum.text = { gap: text, t };
          }
          const pair = Math.hypot(incoming.x - outgoing.x, incoming.y - outgoing.y) - (incoming.size + outgoing.size) / 2;
          if (pair < minimum.pair.gap) minimum.pair = { gap: pair, t };
        }
        const at = `${width}px fan position ${index} to slot ${side ? 'B' : 'A'}`;
        expect.soft(minimum.sides.gap, `${at}: viewport clearance at t=${minimum.sides.t}`).toBeGreaterThanOrEqual(7.9);
        expect.soft(minimum.text.gap, `${at}: text clearance at t=${minimum.text.t}`).toBeGreaterThanOrEqual(7.9);
        expect.soft(minimum.pair.gap, `${at}: moving mark separation at t=${minimum.pair.t}`).toBeGreaterThanOrEqual(-.1);
      }
    }
  }
});

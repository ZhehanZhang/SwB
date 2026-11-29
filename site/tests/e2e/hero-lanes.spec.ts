import { expect, test } from '@playwright/test';
import { locales, localize } from '../../lib/i18n';
import { layout, type Point, type Slot } from '../../lib/hero-diagram';
import { flightAt, planExchange, type FlightPose } from '../../lib/hero-exchange';
import { circleGap, heroBoard, measureBoard } from './hero-geometry';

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
    const flightEnd = (center: Point, size: number, headline: number): FlightPose => {
      const pos = relative(center, size);
      return { ...pos, headline, angle: Math.atan2(pos.y - hub.y, pos.x - hub.x) };
    };
    const obstacles = frame.laneObstacles.map(({ left, top, right, bottom }) =>
      ({ left, top: top - frame.boardOrigin.y, right, bottom: bottom - frame.boardOrigin.y }));
    const { ranges } = layout(width);
    for (const { index, center, width: renderedDiameter } of fan) {
      const diameter = Math.max(renderedDiameter, ranges[index! < 14 ? 0 : 1][1]);
      const seat = flightEnd(center, diameter, 0);
      for (const [side, slot] of frame.slots.entries()) {
        const headline = flightEnd(slot.center, slot.width, 1);
        const at = `${width}px fan position ${index} to slot ${side ? 'B' : 'A'}`;
        const routes = planExchange([{ index: 0, start: seat, end: headline }, { index: 1, start: headline, end: seat }], hub, { width, obstacles });
        expect.soft(routes?.size, at).toBe(2);
        if (routes?.size !== 2) continue;
        const arrival = routes.get(0)!;
        const departure = routes.get(1)!;
        const middle = [flightAt(arrival, .5), flightAt(departure, .5)];
        const minimum = { sides: { gap: Infinity, t: 0 }, text: { gap: Infinity, t: 0 }, pair: { gap: Infinity, t: 0 } };
        let quadraticError = 0;
        for (let sample = 0; sample <= 256; sample++) {
          const t = sample / 256;
          const incoming = flightAt(arrival, t);
          const outgoing = flightAt(departure, t);
          for (const [i, mark] of [incoming, outgoing].entries()) {
            const sides = Math.min(mark.x, width - mark.x) - mark.size / 2;
            if (sides < minimum.sides.gap) minimum.sides = { gap: sides, t };
            const text = Math.min(...obstacles.map((box) => circleGap(mark, box)));
            if (text < minimum.text.gap) minimum.text = { gap: text, t };
            const start = i ? headline : seat;
            const end = i ? seat : headline;
            const bend = 4 * t * (1 - t);
            const x = (1 - t) * start.x + t * end.x + bend * (middle[i].x - (start.x + end.x) / 2);
            const y = (1 - t) * start.y + t * end.y + bend * (middle[i].y - (start.y + end.y) / 2);
            quadraticError = Math.max(quadraticError, Math.hypot(mark.x - x, mark.y - y));
          }
          const pair = Math.hypot(incoming.x - outgoing.x, incoming.y - outgoing.y) - (incoming.size + outgoing.size) / 2;
          if (pair < minimum.pair.gap) minimum.pair = { gap: pair, t };
        }
        expect.soft(minimum.sides.gap, `${at}: viewport clearance at t=${minimum.sides.t}`).toBeGreaterThanOrEqual(7.9);
        expect.soft(minimum.text.gap, `${at}: text clearance at t=${minimum.text.t}`).toBeGreaterThanOrEqual(7.9);
        expect.soft(minimum.pair.gap, `${at}: moving mark separation at t=${minimum.pair.t}`).toBeGreaterThanOrEqual(-.1);
        expect.soft(quadraticError, `${at}: quadratic flight`).toBeLessThanOrEqual(.1);
      }
    }
  }
});

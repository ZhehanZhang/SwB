import { expect, test } from '@playwright/test';
import { landingCopy } from '../../lib/landing-copy';
import { heroApps, heroNames, PAIR_ACTIVE_MS, PAIRS_PER_ROUND, type HeroApp } from '../../lib/live';
import { heroArt, heroCord } from './hero-geometry';
import { heroPairNames, liveMark, pauseHeroClock, seedHero } from './hero-seed';

test('a seeded hero draws every app fairly and matches the heading and cords through every release', async ({ page }) => {
  test.setTimeout(90_000);
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await seedHero(page);
  await pauseHeroClock(page);
  await page.goto('/');
  const board = page.locator('.swb-board');
  const art = board.locator(heroArt);
  const packet = art.locator('.swb-hub-pulse');
  const caption = page.locator('[data-hero-pair]');
  const appearances = new Map(heroApps.map(({ kind }) => [kind, 0]));
  const appOrder = heroApps.map(({ kind }) => kind);
  const cycles = PAIRS_PER_ROUND * 20;
  const recent: HeroApp[][] = [];
  const round = new Set<HeroApp>();

  for (let i = 0; i < cycles; i++) {
    await expect(caption).toHaveAttribute('data-hero-pair', String(i + 1));
    const painted = await Promise.all((['a', 'b'] as const).map(async (side) => {
      const id = await liveMark(page, side).getAttribute('data-app') as HeroApp;
      await expect(art.locator(`${heroCord}[data-mark="${id}"]`)).toHaveCount(1);
      return id;
    }));
    await expect(caption).toHaveAccessibleName(`${heroNames[painted[0]]} talks to ${heroNames[painted[1]]}`);
    expect(painted.some((app) => recent.flat().includes(app))).toBe(false);
    const distance = Math.abs(appOrder.indexOf(painted[0]) - appOrder.indexOf(painted[1]));
    expect(distance).toBeGreaterThan(1);
    expect(distance).toBeLessThan(heroApps.length - 1);
    for (const app of painted) {
      expect(round.has(app)).toBe(false);
      round.add(app);
      appearances.set(app, appearances.get(app)! + 1);
    }
    if ((i + 1) % PAIRS_PER_ROUND === 0) {
      expect([...round].sort()).toEqual([...appOrder].sort());
      round.clear();
    }
    recent.push(painted);
    if (recent.length > 3) recent.shift();
    await page.clock.fastForward(PAIR_ACTIVE_MS);
    await expect(board).toHaveAttribute('data-phase', 'lift');
    await expect(art.locator(heroCord)).toHaveCount(heroApps.length);
    await expect(packet).toHaveCount(0);
  }
  expect([...appearances.values()]).toEqual(appOrder.map(() => cycles / PAIRS_PER_ROUND));
});

test('the server paints the same active pair on the board and in the heading before hydration', async ({ page }) => {
  await page.route('**/_next/static/**/*.js', (route) => route.abort());
  for (const [path, locale] of [['/', 'en'], ['/zh-Hans', 'zh-Hans'], ['/de', 'de']] as const) {
    await page.goto(path);
    const [a, b] = await heroPairNames(page);
    const { between: [lead, conjunction, tail] } = landingCopy[locale].hero;
    await expect(page.locator('#landing-heading')).toHaveAccessibleName(`${lead}${a}${conjunction}${b}${tail}`);
    for (const side of ['a', 'b'] as const) {
      await expect(liveMark(page, side)).toBeVisible();
      await expect(page.locator(`${heroArt} ${heroCord}[data-mark="${await liveMark(page, side).getAttribute('data-app')}"]`)).toHaveCount(1);
    }
  }
});

import { expect, test } from '@playwright/test';
import { localize, locales } from '../../lib/i18n';
import { landingCopy } from '../../lib/landing-copy';
import { LINE_CYCLE_MS, PAIR_CYCLE_MS, PAIRS_PER_ROUND } from '../../lib/live';
import { lineSlot } from './hero-geometry';
import { advanceHeroPair, expectHeadingFits, heroPairNames, pauseHeroClock, seedHero } from './hero-seed';

for (const locale of locales) {
  test(`${locale} has a lead-in and an accessible pair heading that fits each width`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto(localize(locale, '/'));
    await page.evaluate(() => document.fonts.ready);
    const heading = page.getByRole('heading', { level: 1 });
    await expect(page.locator('.swb-board')).toHaveAttribute('data-measured', '');
    const { between: [lead, between, tail], leadIn } = landingCopy[locale].hero;
    const [a, b] = await heroPairNames(page);
    await expect(heading).toHaveAccessibleName(`${lead}${a}${between}${b}${tail}`);
    await expect(page.locator('[data-hero-lead-in]')).toHaveText(leadIn);
    for (const width of [320, 360, 390, 430, 900, 1024, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      const at = `${locale} at ${width}px`;
      await expectHeadingFits(heading, at);
      const layout = await page.evaluate(() => {
        const mid = (selector: string) => {
          const { x, width } = document.querySelector(selector)!.getBoundingClientRect();
          return x + width / 2;
        };
        const { scrollWidth, clientWidth } = document.documentElement;
        return { scrollWidth, clientWidth, hubX: mid('.swb-hub'), headingX: mid('.swb-pair-row') };
      });
      expect(layout.scrollWidth, at).toBe(layout.clientWidth);
      if (width < 768) {
        expect(Math.abs(layout.hubX - width / 2), at).toBeLessThanOrEqual(1);
        expect(Math.abs(layout.headingX - width / 2), at).toBeLessThanOrEqual(2);
      }
    }
  });

  test(`${locale} keeps the action buttons fixed as all four lines take their turn`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await seedHero(page);
    await pauseHeroClock(page);
    await page.goto(localize(locale, '/'));
    await page.evaluate(() => document.fonts.ready);
    await expect(page.locator('.swb-board')).toHaveAttribute('data-running', '');
    const slot = page.locator(lineSlot);
    const current = slot.locator('.swb-line-current');
    const { lines, sentence } = landingCopy[locale].hero;
    await expect(slot).toHaveAttribute('aria-hidden', 'true');
    await expect(page.locator('.swb-hero-content').getByRole('paragraph').filter({ hasText: sentence })).toHaveCount(1);

    const buttons = page.locator('[data-hero-actions] > a');
    const actionTop = () => buttons.evaluateAll((links) => links.map((link) => link.getBoundingClientRect().top));
    const initial = await actionTop();
    expect(initial).toHaveLength(2);
    const height = (await slot.boundingBox())!.height;
    for (let turn = 0; turn <= 4; turn++) {
      const step = turn % 4;
      await expect(slot).toHaveAttribute('data-line-turn', String(step));
      await expect(current).toHaveCount(1);
      await expect(current).toHaveText(lines[step]);
      expect(await actionTop(), `${locale} turn ${turn}`).toEqual(initial);
      expect((await slot.boundingBox())!.height).toBe(height);
      if (turn < 4) await page.clock.fastForward(LINE_CYCLE_MS);
    }
  });
}

for (const path of ['/', '/zh-Hans', '/zh-Hant']) {
  test(`${path} keeps both headline slots fixed while their real marks trade places`, async ({ page, viewport }) => {
    await seedHero(page);
    await pauseHeroClock(page);
    await page.goto(path);
    await page.evaluate(() => document.fonts.ready);
    const heading = page.locator('#landing-heading');
    const slots = heading.locator('.swb-slot');
    const boxes = () => slots.evaluateAll((nodes) => nodes.map((slot) => slot.getBoundingClientRect().toJSON()));
    const before = await boxes();
    expect(before).toHaveLength(2);
    for (const { width, height } of before) {
      expect(width).toBe(height);
      expect(width).toBe(viewport!.width === 390 ? 44 : 84);
    }
    await expect(page.locator('.swb-board')).toHaveAttribute('data-running', '');
    const [a, b] = await heroPairNames(page);
    await advanceHeroPair(page);
    await expect(heading).toHaveAttribute('data-hero-pair', '2');
    expect(await heroPairNames(page)).not.toEqual([a, b]);
    expect(await boxes()).toEqual(before);
    await page.clock.runFor(320);
    expect(await boxes()).toEqual(before);
  });
}

for (const [locale, path] of [['en', '/'], ['zh-Hans', '/zh-Hans'], ['zh-Hant', '/zh-Hant'], ['de', '/de'], ['ja', '/ja']]) {
  test(`${locale} keeps the pair and marks in intact groups for every mobile pair`, async ({ page }) => {
    await seedHero(page);
    await pauseHeroClock(page);
    for (const width of [320, 340, 360, 380, 390, 400, 420, 430]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(path);
      await page.evaluate(() => document.fonts.ready);
      await expect(page.locator('.swb-board')).toHaveAttribute('data-running', '');
      const heading = page.locator('#landing-heading');
      for (let number = 1; number <= PAIRS_PER_ROUND; number++) {
        await expect(heading).toHaveAttribute('data-hero-pair', String(number));
        await expectHeadingFits(heading, `${locale} at ${width}px with pair ${number}`);
        if (number < PAIRS_PER_ROUND) await advanceHeroPair(page);
      }
    }
  });
}

for (const [theme, colors] of [
  ['light', ['rgb(24, 24, 27)', 'rgb(63, 63, 70)', 'rgb(82, 82, 91)', 'rgb(113, 113, 122)']],
  ['dark', ['rgb(250, 250, 250)', 'rgb(212, 212, 216)', 'rgb(161, 161, 170)', 'rgb(113, 113, 122)']],
] as const) {
  test(`${theme} rotates a single solid-color line every 2400 ms with a 240 ms slide and fade`, async ({ page, viewport }) => {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: 'no-preference' });
    await pauseHeroClock(page);
    await page.goto('/');
    await expect(page.locator('.swb-board')).toHaveAttribute('data-running', '');
    const slot = page.locator(lineSlot);
    const current = slot.locator('.swb-line-current');
    await page.clock.runFor(LINE_CYCLE_MS - 1);
    await expect(slot).toHaveAttribute('data-line-turn', '0');
    for (const [step, color] of colors.entries()) {
      await expect(current).toHaveCount(1);
      await expect(current).toHaveText(landingCopy.en.hero.lines[step]);
      await expect(current).toHaveCSS('color', color);
      await expect(current).toHaveCSS('background-image', 'none');
      await expect(current).toHaveCSS('font-size', viewport!.width === 390 ? '22px' : '30px');
      await expect(current).toHaveCSS('font-weight', '600');
      if (step) {
        await expect(current).toHaveCSS('animation-duration', '0.24s');
        const entry = await current.evaluate((node) => {
          const effect = node.getAnimations()[0].effect as KeyframeEffect;
          const first = effect.getKeyframes()[0];
          return { y: new DOMMatrix(String(first.transform)).m42, opacity: Number(first.opacity) };
        });
        expect(entry.y).toBe(8);
        expect(entry.opacity).toBeLessThan(1);
      }
      if (step < 3) await page.clock.runFor(step ? LINE_CYCLE_MS : 1);
    }
  });
}

test('390 reserves two lines and reduced motion holds the pair and visible line', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 1053 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await pauseHeroClock(page);
  await page.goto('/');
  await page.evaluate(() => document.fonts.ready);
  const heading = page.locator('#landing-heading');
  const slot = page.locator(lineSlot);
  const current = slot.locator('.swb-line-current');
  const lines = await slot.evaluate((element) => element.getBoundingClientRect().height /
    parseFloat(getComputedStyle(element.querySelector('.swb-line-current')!).lineHeight));
  expect(lines).toBeCloseTo(2, 1);
  await expect(heading).toHaveAccessibleName('Claude talks to ChatGPT');
  await expect(current).toHaveCSS('animation-name', 'none');
  await page.clock.fastForward(PAIR_CYCLE_MS * PAIRS_PER_ROUND);
  await expect(heading).toHaveAttribute('data-hero-pair', '1');
  await expect(current).toHaveText(landingCopy.en.hero.lines[0]);
  await expect(slot).toHaveAttribute('data-line-turn', '0');
});

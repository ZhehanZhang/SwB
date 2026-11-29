import { expect, test } from '@playwright/test';
import { localize, locales } from '../../lib/i18n';
import { landingCopy } from '../../lib/landing-copy';
import { LINE_CYCLE_MS, LINE_SLIDE_MS, PAIR_CYCLE_MS, PAIR_MARK_MS, PAIRS_PER_ROUND } from '../../lib/live';
import { advanceHeroPair, expectHeadingFits, pauseHeroClock, seedHero } from './hero-seed';

for (const locale of locales) {
  test(`${locale} has a lead-in and an accessible pair heading that fits each width`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto(localize(locale, '/'));
    await page.evaluate(() => document.fonts.ready);
    const heading = page.getByRole('heading', { level: 1 });
    const { between: [lead, between, tail], leadIn } = landingCopy[locale].hero;
    const [a, b] = await heading.locator('.swb-chip-on').allTextContents();
    await expect(heading).toHaveAccessibleName(`${lead}${a}${between}${b}${tail}`);
    await expect(page.locator('[data-hero-lead-in]')).toHaveText(leadIn);
    for (const width of [390, 900, 1024, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await expectHeadingFits(heading, `${locale} at ${width}px`);
    }
  });
}

for (const path of ['/', '/zh-Hans', '/zh-Hant']) {
  test(`${path} keeps both slots fixed while the marks cross-fade and settle in 220 ms`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await seedHero(page);
    await pauseHeroClock(page);
    await page.goto(path);
    await page.evaluate(() => document.fonts.ready);
    const heading = page.locator('#landing-heading');
    const slots = heading.locator('.swb-slot');
    const boxes = () => slots.evaluateAll((nodes) => nodes.map((slot) => slot.getBoundingClientRect().toJSON()));
    const before = await boxes();
    for (const edge of [0, 1]) {
      expect(before[edge].width).toBe(before[edge].height);
      expect(before[edge].width).toBe(page.viewportSize()!.width < 640 ? 38 : 79.90625);
    }
    await expect(page.locator('.swb-board')).toHaveAttribute('data-running', '');
    await advanceHeroPair(page);
    await expect(heading).toHaveAttribute('data-hero-pair', '2');
    const animation = await heading.evaluate((node, duration) => {
      const animations = node.getAnimations({ subtree: true });
      animations.forEach((item) => { item.pause(); item.currentTime = duration / 2; });
      const slots = [...node.querySelectorAll('.swb-slot')];
      const mid = slots.map((slot) => [...slot.children].map((chip) => {
        const { opacity, scale } = getComputedStyle(chip);
        return { opacity: Number(opacity), scale: Number(scale) };
      }));
      animations.forEach((item) => item.finish());
      return {
        count: animations.length,
        mid,
        settled: slots.map((slot) => {
          const { scale, opacity, transitionDuration } = getComputedStyle(slot.querySelector('.swb-chip-on')!);
          return { scale, opacity, transitionDuration };
        }),
      };
    }, PAIR_MARK_MS);
    expect(animation.count).toBeGreaterThanOrEqual(8);
    for (const values of animation.mid) {
      expect(values.filter(({ opacity }) => opacity > 0 && opacity < 1)).toHaveLength(2);
      expect(values.filter(({ scale }) => scale > 0.9 && scale < 1)).toHaveLength(2);
    }
    expect(animation.settled).toEqual(Array(2).fill({ scale: '1', opacity: '1', transitionDuration: '0.22s, 0.22s' }));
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
  ['light', ['rgb(24, 24, 27)', 'rgb(63, 63, 70)', 'rgb(82, 82, 91)', 'rgb(113, 113, 122)', 'rgb(161, 161, 170)']],
  ['dark', ['rgb(250, 250, 250)', 'rgb(212, 212, 216)', 'rgb(161, 161, 170)', 'rgb(113, 113, 122)', 'rgb(82, 82, 91)']],
] as const) {
  test(`${theme} rotates the four lines by one row after 2400 ms and keeps each row color`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme, reducedMotion: 'no-preference' });
    await pauseHeroClock(page);
    await page.goto('/');
    await expect(page.locator('.swb-board')).toHaveAttribute('data-running', '');
    const stack = page.locator('.swb-line-stack');
    const current = stack.locator('[data-stack-row="1"], .swb-stack-rows:not(.swb-stack-old) [data-stack-row]');
    await expect(current).toHaveCount(5);
    const before = await current.allTextContents();
    const color = () => current.evaluateAll((rows) => rows.map((row) => getComputedStyle(row).color));
    expect(await color()).toEqual(colors);
    await page.clock.runFor(LINE_CYCLE_MS - 1);
    await expect(stack).toHaveAttribute('data-line-turn', '0');
    await page.clock.runFor(1);
    await expect(stack).toHaveAttribute('data-line-turn', '1');
    expect(await current.allTextContents()).toEqual([before[0], ...before.slice(2), before[1]]);
    expect(await color()).toEqual(colors);
    await expect(stack.locator('.swb-stack-rows[data-enter]')).toHaveCSS('animation-duration', `${LINE_SLIDE_MS / 1000}s`);
    await expect(stack.locator('.swb-stack-old')).toHaveCSS('animation-duration', `${LINE_SLIDE_MS / 1000}s`);
  });
}

test('390 follows the hand-set wraps and reduced motion holds both the pair and line stack', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 1053 });
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await pauseHeroClock(page);
  await page.goto('/');
  const heading = page.locator('#landing-heading');
  const stack = page.locator('.swb-line-stack');
  const counts = await stack.locator('.swb-stack-line').evaluateAll((rows) => rows.map((row) => {
    const range = document.createRange();
    range.selectNodeContents(row);
    return [...range.getClientRects()].filter((rect) => rect.width > 1).length;
  }));
  expect(counts).toEqual([2, 1, 1, 2, 2]);
  await expect(heading).toHaveAccessibleName('Claude talks to ChatGPT');
  await expect(heading.locator('.swb-chip-on').first()).toHaveCSS('transition-duration', '0s');
  await page.clock.fastForward(PAIR_CYCLE_MS * PAIRS_PER_ROUND);
  await expect(heading).toHaveAttribute('data-hero-pair', '1');
  await expect(stack).toHaveAttribute('data-line-turn', '0');
});

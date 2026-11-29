import { expect, test } from '@playwright/test';
import { heroApps, PAIRS_PER_ROUND } from '../../lib/live';
import { advanceHeroPair, expectHeadingFits, pauseHeroClock, seedHero } from './hero-seed';

test('the language dropdown shows native names and saves the selection', async ({ page, context }) => {
  await page.setExtraHTTPHeaders({ 'Accept-Language': 'zh-TW' });
  await page.goto('/zh-Hans/docs/install?from=language#install-and-start');
  const trigger = page.locator('[data-header-item="language"]');
  await expect(trigger.locator('svg.lucide-languages')).toHaveCount(1);
  await trigger.click();
  const menu = page.getByRole('dialog');
  for (const name of ['English', '简体中文', '繁體中文', 'Español', 'Français', 'Deutsch', '한국어', '日本語']) {
    await expect(menu.getByRole('button', { name, exact: true })).toBeVisible();
  }
  await menu.getByRole('button', { name: '繁體中文', exact: true }).click();
  await expect(page).toHaveURL(/\/zh-Hant\/docs\/install\?from=language#install-and-start$/);
  await expect(page.locator('html')).toHaveAttribute('lang', 'zh-Hant');
  const cookie = (await context.cookies()).find(({ name }) => name === 'swb-locale');
  expect(cookie).toMatchObject({ value: 'zh-Hant', path: '/', sameSite: 'Lax' });
  expect(cookie!.expires - Date.now() / 1000).toBeGreaterThan(31_535_900);

  await page.waitForLoadState('load');
  await expect(async () => {
    if (!(await menu.isVisible())) await trigger.click();
    await expect(menu).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 5000 });
  await menu.getByRole('button', { name: 'English', exact: true }).click();
  await expect(page).toHaveURL(/\/docs\/install\?from=language#install-and-start$/);
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  expect((await context.cookies()).find(({ name }) => name === 'swb-locale')?.value).toBe('en');
});

test('localized shared navigation fits at 390px, 1024px and 1440px', async ({ page }) => {
  for (const path of ['/', '/zh-Hans', '/zh-Hant', '/es', '/fr', '/de', '/ko', '/ja']) {
    for (const width of [390, 1024, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(path);
      await page.evaluate(() => document.fonts.ready);
      const entries = await page.locator('#nd-nav [data-header-item]:visible').evaluateAll((links) => links.map((link) => {
        const box = link.getBoundingClientRect();
        return box.left >= 0 && box.right <= window.innerWidth && link.scrollWidth <= link.clientWidth + 1;
      }));
      expect(entries.every(Boolean), `${path} at ${width}px`).toBe(true);
      await page.locator('[data-header-item="language"]').click();
      const options = page.getByRole('dialog').getByRole('button');
      await expect(options).toHaveCount(8);
      for (const option of await options.all()) {
        expect(await option.evaluate((node) => node.scrollWidth <= node.clientWidth + 1)).toBe(true);
      }
    }
  }
});

for (const [lang, conjunction, suffix] of [
  ['zh-Hans', '与', '对话'], ['zh-Hant', '與', '對話'],
] as const) {
  test(`${lang} fits the connector and closing text through every heading pair`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await seedHero(page);
    await pauseHeroClock(page);
    for (const width of [390, 1024, 1440]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(`/${lang}`);
      await page.evaluate(() => document.fonts.ready);
      await page.addStyleTag({ content: '.swb-pair, .swb-chip { transition: none; }' });
      await expect(page.locator('.swb-board')).toHaveAttribute('data-running', '');
      const heading = page.locator('#landing-heading');
      const seen = new Set<string>();
      for (let frame = 1; frame <= PAIRS_PER_ROUND; frame++) {
        const at = `${lang} at ${width}px pair ${frame}`;
        await expect(heading).toHaveAttribute('data-hero-pair', String(frame));
        await expect(heading.locator('.swb-between-text')).toHaveText(conjunction);
        await expect(heading.locator('.swb-pair-suffix')).toHaveText(suffix);
        const [a, b] = await heading.locator('.swb-chip-on').allTextContents();
        await expect(heading).toHaveAccessibleName(`${a} ${conjunction} ${b} ${suffix}`);
        await expectHeadingFits(heading, at);
        seen.add(a).add(b);
        await advanceHeroPair(page);
      }
      expect([...seen].sort()).toEqual(heroApps.map(({ label }) => label).sort());
    }
  });
}

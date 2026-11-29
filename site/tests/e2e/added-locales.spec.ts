import { expect, test } from '@playwright/test';
import { landingCopy } from '../../lib/landing-copy';
import { heroApps, PAIRS_PER_ROUND } from '../../lib/live';
import { advanceHeroPair, expectHeadingFits, pauseHeroClock, seedHero } from './hero-seed';

const added = ['es', 'fr', 'de', 'ko', 'ja'] as const;
const names = ['English', '简体中文', '繁體中文', 'Español', 'Français', 'Deutsch', '한국어', '日本語'];
const widths = [390, 1024, 1440];

for (const [header, lang] of [['es-MX', 'es'], ['fr-CA', 'fr'], ['de-AT', 'de'], ['ko-KR', 'ko'], ['ja', 'ja'], ['ja-JP;q=0.5, ko;q=0.9', 'ko']] as const) {
  test(`Accept-Language ${header} opens /${lang}`, async ({ request }) => {
    const response = await request.get('/docs/install', { headers: { 'Accept-Language': header }, maxRedirects: 0 });
    expect(response.status()).toBe(307);
    expect(new URL(response.headers().location!, response.url()).pathname).toBe(`/${lang}/docs/install`);
  });
}

test('the language menu lists every locale by its native name', async ({ page }) => {
  await page.goto('/ja/docs');
  await page.locator('[data-header-item="language"]').click();
  const menu = page.getByRole('dialog');
  for (const name of names) await expect(menu.getByRole('button', { name, exact: true })).toBeVisible();
  await menu.getByRole('button', { name: 'Deutsch', exact: true }).click();
  await expect(page).toHaveURL(/\/de\/docs$/);
  await expect(page.locator('html')).toHaveAttribute('lang', 'de');
});

test('docs pages in added locales carry the translation note and the landing pages do not', async ({ page }) => {
  for (const lang of added) {
    await page.goto(`/${lang}`);
    await expect(page.locator('[data-translation-note]')).toHaveCount(0);
    for (const path of ['/docs', '/docs/setup/mcp-client', '/about']) {
      await page.goto(`/${lang}${path}`);
      const note = page.locator('[data-translation-note]');
      await expect(note).toHaveCount(1);
      await expect(note.locator('a[href*="CONTRIBUTING.md#proofread-translations"]')).toHaveCount(1);
      await expect(note.locator('a[href*="/issues/new"]')).toHaveCount(1);
    }
  }
  for (const path of ['/docs', '/zh-Hans/docs', '/zh-Hant/docs']) {
    await page.goto(path);
    await expect(page.locator('[data-translation-note]')).toHaveCount(0);
  }
});

test('added locales link every language alternate', async ({ page }) => {
  await page.goto('/ko/docs/install');
  const alternates = await page.locator('link[rel="alternate"][hreflang]').evaluateAll((links) => links.map((link) => link.getAttribute('hreflang')));
  expect(alternates.sort()).toEqual(['de', 'en', 'es', 'fr', 'ja', 'ko', 'x-default', 'zh-Hans', 'zh-Hant']);
});

for (const lang of added) {
  test(`${lang} header, hero, buttons and rows fit at every width`, async ({ page }) => {
    for (const width of widths) {
      await page.setViewportSize({ width, height: 900 });
      for (const path of [`/${lang}`, `/${lang}/docs/install`]) {
        await page.goto(path, { waitUntil: 'networkidle' });
        await page.evaluate(() => document.fonts.ready);
        const at = `${path} at ${width}px`;
        const clipped = await page.evaluate(() => [...document.querySelectorAll('#nd-nav [data-header-item], #nd-nav button, .swb-button, .swb-slot, [data-hero-lead-in], .swb-stack-line:not(.swb-stack-old *), main h1, main h2')]
          .filter((node) => (node as HTMLElement).offsetParent && (node.getBoundingClientRect().right > window.innerWidth + 0.5 || node.getBoundingClientRect().left < -0.5 || node.scrollWidth > node.clientWidth + 1 || (node.matches('#nd-nav button') && node.scrollHeight > node.clientHeight + 1)))
          .map((node) => node.textContent?.trim().slice(0, 40)));
        expect(clipped, at).toEqual([]);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), at).toBe(true);
        const header = await page.locator('#nd-nav').boundingBox();
        await page.goto(path.replace(`/${lang}`, '') || '/');
        await page.evaluate(() => document.fonts.ready);
        await expect(page.locator('#nd-nav')).toBeVisible();
        expect(Math.abs((await page.locator('#nd-nav').boundingBox())!.height - header!.height), `${at} header height`).toBeLessThanOrEqual(0.5);
      }
    }
  });

  test(`${lang} cycles all pairs and keeps the localized heading together`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: 'no-preference' });
    await seedHero(page);
    await pauseHeroClock(page);
    for (const width of widths) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(`/${lang}`);
      await page.evaluate(() => document.fonts.ready);
      await page.addStyleTag({ content: '.swb-chip { transition: none; }' });
      await expect(page.locator('.swb-board')).toHaveAttribute('data-running', '');
      const heading = page.locator('#landing-heading');
      const seen = new Set<string>();
      for (let frame = 1; frame <= PAIRS_PER_ROUND; frame++) {
        const at = `${lang} at ${width}px pair ${frame}`;
        await expect(heading).toHaveAttribute('data-hero-pair', String(frame));
        const [a, b] = await heading.locator('.swb-chip-on > .sr-only').allTextContents();
        const [lead, conjunction, tail] = landingCopy[lang].hero.between;
        await expect(heading).toHaveAccessibleName(`${lead}${a}${conjunction}${b}${tail}`);
        await expectHeadingFits(heading, at);
        seen.add(a).add(b);
        await advanceHeroPair(page);
      }
      expect([...seen].sort()).toEqual(heroApps.map(({ label }) => label).sort());
    }
  });
}

import { expect, test } from '@playwright/test';
import { locales, localize } from '../../lib/i18n';

const widths = [390, 1024, 1280, 1440];
const pages = [['/docs/get-started', 52], ['/docs/v1.1/get-started', 21]] as const;

for (const locale of locales) {
  test(`${locale} app tiles show every name in full`, async ({ page }) => {
    for (const width of widths) {
      await page.setViewportSize({ width, height: 900 });
      for (const [path, count] of pages) {
        await page.goto(localize(locale, path));
        await page.evaluate(() => document.fonts.ready);
        const names = page.locator('[data-app-picker-name]');
        await expect(names).toHaveCount(count);
        const clipped = await names.evaluateAll((nodes) => nodes
          .filter((node) => node.scrollWidth > node.clientWidth)
          .map((node) => node.textContent));
        expect(clipped, `${locale} ${path} at ${width}px`).toEqual([]);
      }
    }
  });
}

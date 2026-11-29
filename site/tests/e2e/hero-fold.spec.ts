import { expect, test } from '@playwright/test';
import { heroBoard } from './hero-geometry';

for (const [width, height] of [[1440, 900], [1280, 800], [1024, 768]]) {
  test(`${width}x${height} keeps the primary button above the fold`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== '1440', 'This test sets its own desktop viewports');
    await page.setViewportSize({ width, height });
    await page.goto('/');
    await expect(page.locator(heroBoard)).toHaveAttribute('data-measured', '');
    const button = page.locator('.swb-hero-controls a, .swb-hero-controls button').filter({ visible: true }).first();
    const box = (await button.boundingBox())!;
    expect(box.y + box.height).toBeLessThanOrEqual(height);
  });
}

for (const locale of ['', 'de', 'fr', 'es', 'ko', 'ja', 'zh-Hans', 'zh-Hant']) {
  test(`/${locale} hero text breaks only between words`, async ({ page }, testInfo) => {
    test.skip(testInfo.project.name !== '390', 'This test sets its own phone viewports');
    for (const width of [320, 360, 390]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto('/' + locale);
      await expect(page.locator(heroBoard)).toHaveAttribute('data-measured', '');
      const broken = await page.evaluate(() => {
        const issues: string[] = [];
        const root = document.querySelector('.swb-hero-content')!;
        for (const el of root.querySelectorAll<HTMLElement>('*')) {
          if (!el.textContent?.trim() || el.children.length) continue;
          if (getComputedStyle(el).hyphens !== 'none') issues.push('hyphens on ' + el.className);
        }
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        for (let node = walker.nextNode() as Text | null; node; node = walker.nextNode() as Text | null) {
          const text = node.data;
          let lastTop: number | null = null;
          for (let i = 0; i < text.length; i++) {
            const range = document.createRange();
            range.setStart(node, i);
            range.setEnd(node, i + 1);
            const rect = range.getClientRects()[0];
            if (!rect) continue;
            if (lastTop !== null && rect.top > lastTop + 2 && /\p{L}/u.test(text[i - 1] ?? '') && /\p{L}/u.test(text[i]) && /[A-Za-z]/.test(text[i])) issues.push('breaks inside a word: ' + text.slice(Math.max(0, i - 8), i + 8));
            lastTop = rect.top;
          }
        }
        return issues;
      });
      expect(broken, locale + ' at ' + width + 'px').toEqual([]);
    }
  });
}

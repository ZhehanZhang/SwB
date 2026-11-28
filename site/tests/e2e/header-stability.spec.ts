import { expect, test, type Page } from '@playwright/test';
import { locales, localize } from '../../lib/i18n';

const pages = ['/', '/docs/install', '/docs/get-started', '/about', '/zh-Hans', '/zh-Hans/docs/install', '/de/about'];

function headerBoxes(page: Page) {
  return page.evaluate(() => Object.fromEntries([...document.querySelectorAll<HTMLElement>('#nd-nav, #nd-nav [data-header-controls], #nd-nav [data-header-item]')]
    .filter((node) => node.getClientRects().length && !['docs', 'setup', 'about'].includes(node.dataset.headerItem ?? ''))
    .map((node) => {
      const { x, y, width, height } = node.getBoundingClientRect();
      return [node.dataset.headerItem ?? (node.id || 'controls'), [x, y, width, height].map((value) => Math.round(value * 2) / 2)];
    })));
}

for (const scheme of ['light', 'dark'] as const) {
  for (const width of [1440, 1024, 768, 390]) {
    test(`every header element keeps one box on every page at ${width}px in ${scheme} theme`, async ({ page }) => {
      await page.emulateMedia({ colorScheme: scheme });
      await page.setViewportSize({ width, height: 900 });
      let reference: Record<string, number[]> | undefined;
      for (const path of pages) {
        await page.goto(path);
        await page.evaluate(() => document.fonts.ready);
        const boxes = await headerBoxes(page);
        expect(Object.keys(boxes), `${width}px ${path}`).toContain('version');
        reference ??= boxes;
        expect(boxes, `${width}px ${path}`).toEqual(reference);
      }
      if (width < 640) return;
      await page.goto('/');
      await page.evaluate(() => document.fonts.ready);
      for (const [item, url] of [['docs', /\/docs$/], ['about', /\/about$/], ['setup', /\/docs\/setup$/]] as const) {
        await page.locator(`#nd-nav [data-header-item="${item}"]`).click();
        await expect(page).toHaveURL(url);
        await page.waitForTimeout(300);
        expect(await headerBoxes(page), `${width}px client ${item}`).toEqual(reference);
      }
      await page.locator('#nd-nav [data-header-item="brand"]').click();
      await expect(page).toHaveURL(/\/$/);
      await page.waitForTimeout(300);
      expect(await headerBoxes(page), `${width}px client home`).toEqual(reference);
    });
  }
}

test('the header causes zero layout shift on load', async ({ page }) => {
  await page.addInitScript(() => {
    (window as unknown as { swbHeaderShift: number }).swbHeaderShift = 0;
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries() as (PerformanceEntry & { value: number; sources: { node: Node | null }[] })[]) {
        if (entry.sources.some(({ node }) => node instanceof Element && node.closest('#nd-nav'))) (window as unknown as { swbHeaderShift: number }).swbHeaderShift += entry.value;
      }
    }).observe({ type: 'layout-shift', buffered: true });
  });
  for (const path of pages) {
    await page.goto(path);
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(500);
    expect(await page.evaluate(() => (window as unknown as { swbHeaderShift: number }).swbHeaderShift), path).toBe(0);
  }
});

test.describe('desktop header spacing', () => {
  test.skip(({ viewport }) => viewport?.width !== 1440, 'Desktop spacing runs in the 1440 project');
  test.use({ colorScheme: 'light', deviceScaleFactor: 2 });

  for (const width of [1440, 1024, 768]) {
    test(`spaces every right-group control evenly at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      for (const lang of locales) {
        for (const route of ['/', '/docs/install']) {
          const path = localize(lang, route);
          expect((await page.goto(path))?.ok(), path).toBe(true);
          await expect(page.locator('html')).toHaveClass(/\blight\b/);
          await page.evaluate(() => document.fonts.ready);
          const png = await page.screenshot({ clip: { x: 0, y: 0, width, height: 64 } });
          const layout = await page.locator('[data-header-controls]').evaluate(async (controls, source) => {
            const image = new Image();
            image.src = source;
            await image.decode();
            const canvas = document.createElement('canvas');
            canvas.width = image.naturalWidth;
            canvas.height = image.naturalHeight;
            const context = canvas.getContext('2d')!;
            context.drawImage(image, 0, 0);
            const { data } = context.getImageData(0, 0, canvas.width, canvas.height);
            const scale = window.devicePixelRatio;
            const items = [...controls.querySelectorAll(':scope > [data-header-item]')].filter((item) => item.getClientRects().length);
            const boxes = items.map((item) => (item.querySelector('button') ?? item).getBoundingClientRect());
            const glyphs = items.map((item) => {
              const name = item.getAttribute('data-header-item');
              const bounds = [item.querySelector('svg')!.getBoundingClientRect()];
              const text = name === 'version' ? item.querySelector('span > span') : item.querySelector('kbd:last-child');
              if (text) {
                const range = document.createRange();
                range.selectNodeContents(text);
                bounds.push(range.getBoundingClientRect());
              }
              let left = Infinity;
              let right = -Infinity;
              for (const box of bounds) {
                for (let y = Math.floor(box.top * scale); y < Math.ceil(box.bottom * scale); y++) {
                  for (let x = Math.floor(box.left * scale); x < Math.ceil(box.right * scale); x++) {
                    const i = (y * canvas.width + x) * 4;
                    if (Math.max(data[i], data[i + 1], data[i + 2]) > 180) continue;
                    left = Math.min(left, x / scale);
                    right = Math.max(right, (x + 1) / scale);
                  }
                }
              }
              return { left, right };
            });
            return {
              items: items.map((item) => item.getAttribute('data-header-item')),
              gaps: boxes.slice(1).map(({ left }, index) => left - boxes[index].right),
              glyphGaps: glyphs.slice(1).map(({ left }, index) => left - glyphs[index].right),
            };
          }, 'data:image/png;base64,' + png.toString('base64'));

          const { items, gaps, glyphGaps } = layout;
          expect(items, path).toEqual([width >= 1024 ? 'search' : 'search-icon', 'version', 'address', 'language', 'github']);
          expect(Math.min(...gaps), `${path} box gaps ${gaps}`).toBeGreaterThanOrEqual(0);
          expect(Math.max(...gaps) - Math.min(...gaps), `${path} box gaps ${gaps}`).toBeLessThanOrEqual(0.5);
          expect(Math.min(...glyphGaps), `${path} glyph gaps ${glyphGaps}`).toBeGreaterThan(0);
          expect(Math.max(...glyphGaps) - Math.min(...glyphGaps), `${path} glyph gaps ${glyphGaps}`).toBeLessThanOrEqual(2);
        }
      }
    });
  }
});

import { expect, test, type Locator } from '@playwright/test';
import { localize, locales, type Locale } from '../../lib/i18n';

test.use({ reducedMotion: 'reduce' });

async function expectGuideInHeader(header: Locator) {
  const guide = header.locator('[data-block-guides] a:visible').first();
  await expect(guide).toBeVisible();
  const result = await header.evaluate((element) => {
    function baseline(text: Element) {
      const mark = document.createElement('span');
      mark.style.cssText = 'display:inline-block;width:0;height:0;vertical-align:baseline';
      text.appendChild(mark);
      const y = mark.getBoundingClientRect().top;
      mark.remove();
      return y;
    }
    const title = element.querySelector(':scope > :is(h2,h3)')!;
    const label = [...element.querySelectorAll('[data-block-guides] a > span')]
      .find((node) => node.getBoundingClientRect().height)!;
    return {
      delta: Math.abs(baseline(title) - baseline(label)),
      gap: getComputedStyle(element).columnGap,
      right: element.getBoundingClientRect().right - label.getBoundingClientRect().right,
    };
  });
  expect(result.delta).toBeLessThanOrEqual(1);
  expect(result.right).toBeLessThanOrEqual(1);
  expect(result.gap).toBe('12px');
}

async function expectActionRow(row: Locator) {
  const geometry = await row.evaluate((element) => {
    const [first, second] = element.querySelectorAll(':scope > :is(button,a)');
    const a = first.getBoundingClientRect();
    const b = second.getBoundingClientRect();
    return { gap: getComputedStyle(element).gap, actualGap: b.left - a.right, delta: Math.abs(b.top - a.top) };
  });
  expect(geometry.gap).toBe('12px');
  expect(Math.abs(geometry.actualGap - 12)).toBeLessThanOrEqual(1);
  expect(geometry.delta).toBeLessThanOrEqual(1);
}

test('landing deploy guides align with their block titles', async ({ page }) => {
  await page.goto('/');
  const deploy = page.locator('section[aria-labelledby="landing-deploy"]');
  const headers = deploy.locator('[data-block-header]').filter({ has: page.locator('a') });
  await expect(headers).toHaveCount(2);
  for (const header of await headers.all()) await expectGuideInHeader(header);
  await expect(deploy.getByRole('link', { name: 'Compose' })).toHaveAttribute('href', '/docs/deploy#docker-compose');
  await expect(deploy.locator('[data-deploy-tunnel] [data-provider-arrow]')).toBeVisible();
});

test('landing guide rows use the localized Deploy and Companion links', async ({ page }) => {
  const labels = [
    ['en', 'Deploy guide', 'Companion'], ['zh-Hans', '部署指南', 'Companion'], ['zh-Hant', '部署指南', 'Companion'],
    ['es', 'Guía de despliegue', 'Companion'], ['fr', 'Guide de déploiement', 'Compagnon'], ['de', 'Anleitung zur Bereitstellung', 'Companion'],
    ['ko', '배포 가이드', '컴패니언'], ['ja', 'デプロイガイド', 'コンパニオン'],
  ] as const satisfies ReadonlyArray<readonly [Locale, string, string]>;
  for (const [locale, deploy, companion] of labels) {
    await page.goto(localize(locale, '/'));
    const row = page.locator('#landing-deploy + [data-deploy-grid] [data-deploy-secondary]');
    await expect(row.getByRole('link', { name: deploy, exact: true })).toHaveAttribute('href', localize(locale, '/docs/deploy'));
    await expect(row.getByRole('link', { name: companion, exact: true })).toHaveAttribute('href', localize(locale, '/docs/companion'));
  }
});

test('landing shows uvx and pipx together with every deploy column the same height', async ({ page }) => {
  const widths = page.viewportSize()!.width < 900 ? [390] : [1440, 1024];
  for (const width of widths) for (const locale of locales) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto(localize(locale, '/'));
    await page.evaluate(() => document.fonts.ready);
    const grid = page.locator('[data-deploy-grid]');
    await expect(grid.locator('summary, details, [role="tab"]')).toHaveCount(0);
    const local = grid.locator('[data-deploy-option]').first();
    const list = local.locator('[data-deploy-primary] > [data-deploy-list]');
    await expect(list.locator('code')).toHaveText(['uvx swb.one up', 'pipx install swb.one && swb up']);
    await expect(list.getByRole('button', { name: /./ })).toHaveCount(2);
    await expect(local.locator('[data-deploy-secondary] > a')).toHaveCount(1);
    if (width < 900) continue;
    const layout = await grid.evaluate((node) => ({
      options: [...node.querySelectorAll('[data-deploy-option]')].map((option) => option.getBoundingClientRect().height),
      primary: [...node.querySelectorAll('[data-deploy-primary] > *')].map((option) => { const { top, bottom } = option.getBoundingClientRect(); return `${top} ${bottom}`; }),
      secondary: [...node.querySelectorAll('[data-deploy-secondary] > *')].map((option) => { const { top, bottom } = option.getBoundingClientRect(); return `${top} ${bottom}`; }),
    }));
    expect(new Set(layout.options).size, `${locale} at ${width}px`).toBe(1);
    expect(new Set(layout.primary).size, `${locale} at ${width}px`).toBe(1);
    expect(new Set(layout.secondary).size, `${locale} at ${width}px`).toBe(1);
  }
});

test('landing commands use matching copy controls and copy the exact text', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto('/');
  const grid = page.locator('[data-deploy-grid]');
  const commands = grid.locator('[data-deploy-command]');
  await expect(grid.getByRole('button', { name: 'Copy', exact: true })).toHaveCount(3);
  for (const command of await commands.all()) {
    const copy = command.getByRole('button', { name: 'Copy', exact: true });
    const measure = () => command.evaluate((node) => {
      const pre = node.querySelector('pre');
      const { top, bottom, right } = (pre ?? node).getBoundingClientRect();
      const button = node.querySelector('button')!.getBoundingClientRect();
      return {
        grouped: !pre,
        top: button.top - top,
        centerDelta: Math.abs(top + bottom - button.top - button.bottom) / 2,
        right: right - button.right, width: button.width, height: button.height,
      };
    });
    const position = await measure();
    expect(position).toMatchObject({ width: 24, height: 24, right: position.grouped ? 12 : 4 });
    if (position.grouped) expect(position.centerDelta).toBeLessThanOrEqual(1);
    else expect(position.top).toBe(4);
    await copy.click();
    await expect(command.getByRole('status')).toHaveText('Copied');
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(await command.locator('code').textContent());
    expect(await measure()).toEqual(position);
  }
});

test('Get started uses one width and aligned actions for every run location', async ({ page }) => {
  await page.goto('/docs/get-started');
  const run = page.getByRole('region', { name: 'Where SwB runs' });
  const field = run.getByRole('textbox', { name: 'Your SwB address' });
  const switcher = run.getByRole('group', { name: 'Where SwB runs' });
  for (const [kind, label, guide] of [
    ['local', 'On your computer', 'Install guide'],
    ['server', 'On your server', 'Deploy guide'],
    ['cloud', 'In the cloud', 'Deploy guide'],
  ]) {
    await switcher.getByRole('button', { name: label }).click();
    const panel = run.locator(`[data-start-run="${kind}"]`);
    await expect(panel).toBeVisible();
    await expect(run.getByRole('link', { name: guide, exact: true })).toBeVisible();
    await expectGuideInHeader(run.locator('[data-block-header]'));
    const content = kind === 'cloud' ? panel.locator('[data-deploy-providers]') : panel.locator('[data-command-actions]').first().locator('..');
    const [tabBox, fieldBox, contentBox] = await Promise.all([switcher, field, content].map((locator) => locator.boundingBox()));
    for (const box of [fieldBox!, contentBox!]) {
      expect(Math.abs(tabBox!.x - box.x)).toBeLessThanOrEqual(1);
      expect(Math.abs(tabBox!.width - box.width)).toBeLessThanOrEqual(1);
    }
    if (kind !== 'cloud') await expectActionRow(panel.locator('[data-command-actions]').first());
  }
});

test('provider tiles share one design and visible deploy affordances on landing and docs', async ({ page }) => {
  let chrome: unknown;
  for (const [path, selector] of [['/', 'section[aria-labelledby="landing-deploy"]'], ['/docs/get-started?run=cloud', '[data-start-run="cloud"]'], ['/docs/deploy', '.swb-mdx']]) {
    await page.goto(path);
    const grid = page.locator(selector).locator('[data-deploy-providers]');
    const tiles = grid.getByRole('link');
    await expect(tiles).toHaveCount(3);
    if (path === '/') {
      await expect(grid).toHaveCSS('border-radius', '6px');
      await expect(grid).toHaveCSS('border-width', '1px');
      await expect(tiles.first()).toHaveCSS('border-bottom-width', '1px');
      await expect(tiles.last()).toHaveCSS('border-width', '0px');
    } else {
      await expect(grid).toHaveCSS('gap', '12px');
    }
    const layout = await grid.evaluate((node) => {
      const boxes = [...node.querySelectorAll('a')].map((item) => item.getBoundingClientRect());
      return { columns: boxes.filter(({ top }) => Math.abs(top - boxes[0].top) < 1).length, widthDelta: Math.max(...boxes.map(({ width }) => width)) - Math.min(...boxes.map(({ width }) => width)) };
    });
    expect(layout.columns).toBe(1);
    expect(layout.widthDelta).toBeLessThanOrEqual(1);
    const tile = tiles.first();
    await expect(tile.locator('image:visible')).toBeVisible();
    await expect(tile.locator('[data-provider-arrow]')).toBeVisible();
    const style = await tile.evaluate((item) => {
      const css = getComputedStyle(item);
      const icon = getComputedStyle(item.querySelector('svg')!);
      return {
        paddingInline: [css.paddingInlineStart, css.paddingInlineEnd],
        font: css.fontSize, line: css.lineHeight, icon: icon.width,
      };
    });
    chrome ??= style;
    expect(style).toEqual(chrome);
    const initial = await tile.evaluate((item) => getComputedStyle(item).backgroundColor);
    await tile.hover();
    await expect(tile).not.toHaveCSS('background-color', initial);
    await page.keyboard.press('Tab');
    await tile.focus();
    await expect(tile).toHaveCSS('outline-style', 'solid');
  }
});

test('prompt toolbar keeps Copy and Open buttons on the same action baseline', async ({ page }) => {
  await page.goto('/docs/setup/claude');
  const toolbar = page.locator('.swb-prompt [data-prompt-actions]').first();
  await expectActionRow(toolbar);
});

test('docs one-click tiles keep each plan label on one line in every locale', async ({ page }) => {
  for (const locale of ['en', 'zh-Hans', 'zh-Hant', 'es', 'fr', 'de', 'ko', 'ja'] as const) {
    for (const width of [1440, 1024, 768, 390]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(localize(locale, '/docs/deploy'));
      await page.evaluate(() => document.fonts.ready);
      const tiles = await page.locator('.swb-mdx [data-deploy-providers] a').evaluateAll((links) => links.map((link) => {
        const box = link.getBoundingClientRect();
        const icon = link.querySelector('svg')!.getBoundingClientRect();
        const name = link.querySelector('[data-provider-text] strong')!;
        const plan = link.querySelector('[data-provider-plan]')!;
        const container = link.parentElement!.getBoundingClientRect();
        return {
          height: box.height,
          lines: plan.getClientRects().length,
          planHeight: plan.getBoundingClientRect().height,
          baseline: getComputedStyle(name.parentElement!).alignItems,
          iconOffset: Math.abs(icon.top + icon.height / 2 - (box.top + box.height / 2)),
          inside: box.right <= container.right + 1 && link.scrollWidth <= link.clientWidth + 1,
          detail: [box.right, container.right, link.scrollWidth, link.clientWidth],
        };
      }));
      const where = `${locale} at ${width}px`;
      expect(tiles.length, where).toBeGreaterThan(0);
      expect(new Set(tiles.map(({ height }) => height)).size, where).toBe(1);
      for (const tile of tiles) {
        expect(tile.lines, where).toBe(1);
        expect(tile.planHeight, where).toBe(16);
        expect(tile.baseline, where).toBe('baseline');
        expect(tile.iconOffset, where).toBeLessThanOrEqual(1);
        expect(tile.inside, `${where} ${tile.detail}`).toBe(true);
      }
    }
  }
});

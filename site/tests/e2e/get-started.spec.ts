import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { observeLayoutShifts, readLayoutShifts } from './layout-shifts';

const start = '/docs/get-started';
const deploy = '/docs/deploy';
const renderBlueprint = 'https://render.com/deploy?repo=https://github.com/ZhehanZhang/SwB/tree/release/1.0';
const railwayTemplate = 'https://railway.com/deploy/swb';
const fallbackAgents = [
  'Claude Project', 'Claude', 'ChatGPT', 'ChatGPT dots', 'Muse', 'Grok', 'Grok Bot', 'Capy Captain',
  'Claude Code', 'Codex', 'Gemini CLI', 'Slack', 'Discord', 'Telegram', 'WeChat ClawBot', 'GitHub', 'Webhooks',
];

const setup = (page: Page) => page.locator('[data-get-started]');
const tile = (page: Page, name: string) => setup(page).getByRole('button', { name, exact: true });
const agent = (page: Page, name: string) => setup(page).getByRole('region', { name, exact: true });
const sourcePrompt = (name: string) => readFileSync(resolve(__dirname, `../../../docs/prompts/${name}.md`), 'utf8');
const connectPrompt = (section: ReturnType<typeof agent>) => section.locator('[data-connect-prompt]');
const wakePrompt = (section: ReturnType<typeof agent>) => section.locator('[data-wake-prompt]');
const expectedWake = 'You are <agent>.\nYour SwB project is <project>.\nOn every wake, call swb_guide and follow its guidance.';

test('preselects the URL order and scrolls to the first agent', async ({ page }) => {
  await page.goto(`${start}?agents=codex,claude&run=server`);
  await expect(tile(page, 'Codex')).toHaveAttribute('aria-pressed', 'true');
  await expect(tile(page, 'Claude')).toHaveAttribute('aria-pressed', 'true');
  await expect(tile(page, 'On your server')).toHaveAttribute('aria-pressed', 'true');
  await expect(setup(page).getByRole('heading', { level: 3 })).toHaveText(['Codex', 'Claude']);
  await expect(agent(page, 'Codex')).toBeInViewport({ ratio: 0.5 });
  await expect.poll(() => agent(page, 'Codex').evaluate((node) => node.getBoundingClientRect().top)).toBeLessThan(150);
});

test('toggles agent sections in selection order and keeps the controls in place', async ({ page }) => {
  await page.goto(start);
  const heading = setup(page).getByRole('heading', { name: 'Pick your agents' });
  const sections = setup(page).getByRole('heading', { level: 3 });
  await expect(sections).toHaveCount(0);
  const top = await heading.evaluate((node) => node.getBoundingClientRect().top + scrollY);

  await tile(page, 'Codex').click();
  await tile(page, 'Claude').click();
  await expect(sections).toHaveText(['Codex', 'Claude']);
  await expect(page).toHaveURL(/agents=codex,claude&run=local$/);
  await tile(page, 'Codex').click();
  await expect(tile(page, 'Codex')).toHaveAttribute('aria-pressed', 'false');
  await expect(sections).toHaveText(['Claude']);
  await tile(page, 'Codex').click();
  await expect(sections).toHaveText(['Claude', 'Codex']);
  expect(await heading.evaluate((node) => node.getBoundingClientRect().top + scrollY)).toBe(top);
});

test('switches run locations and copies the release install commands', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(start);
  const run = (kind: string) => setup(page).locator(`[data-start-run="${kind}"]`);
  const read = () => page.evaluate(() => navigator.clipboard.readText());
  await expect(tile(page, 'On your computer')).toHaveAttribute('aria-pressed', 'true');
  await expect(run('local').getByText('uvx swb.one up', { exact: true })).toBeVisible();
  await run('local').getByRole('button', { name: 'Copy command', exact: true }).click();
  expect(await read()).toBe('uvx swb.one up');
  await run('local').getByText('Use pipx', { exact: true }).click();
  await run('local').getByRole('button', { name: 'Copy command', exact: true }).last().click();
  expect(await read()).toBe('pipx install swb.one\nswb up');

  await tile(page, 'On your server').click();
  await expect(run('local')).toBeHidden();
  await expect(run('server').getByRole('link', { name: 'Reach it from anywhere' }))
    .toHaveAttribute('href', `${deploy}#cloudflare-tunnel`);
  await expect(run('server').locator('image[href="/marks/cloudflare-on-light.svg"]')).toBeVisible();
  await run('server').getByRole('button', { name: 'Copy command', exact: true }).click();
  const deploySource = readFileSync(resolve(__dirname, '../../../docs/en/deploy.mdx'), 'utf8');
  const compose = deploySource.match(/^#{2,3} .*\[#docker-compose\]\n[^#]*?```bash\n([\s\S]*?)\n```/m)?.[1];
  expect(compose).toBeDefined();
  expect(await read()).toBe(compose);
  await expect(page).toHaveURL(/run=server$/);

  await tile(page, 'In the cloud').click();
  await expect(run('server')).toBeHidden();
  await expect(run('cloud').getByRole('link', { name: 'Fly.io Free with a card' }))
    .toHaveAttribute('href', `${deploy}#fly`);
  await expect(run('cloud').getByRole('link', { name: 'Render From $7.25 per month' })).toHaveAttribute('href', renderBlueprint);
  await expect(run('cloud').getByRole('link', { name: 'Railway Hobby from $5 per month' })).toHaveAttribute('href', railwayTemplate);
  await expect(setup(page).getByRole('link', { name: 'Deploy guide', exact: true })).toHaveAttribute('href', deploy);
  for (const provider of ['fly', 'render', 'railway']) {
    await expect(run('cloud').locator(`image[href="/marks/${provider}-on-light.svg"]`)).toBeVisible();
  }
  await expect(page).toHaveURL(/run=cloud$/);
});

test('browser Back leaves the flow and Forward restores the replaced URL', async ({ page }) => {
  await page.goto('/docs');
  await page.locator('a.swb-button-primary[href="/docs/get-started"]').click();
  await expect(page).toHaveURL(`/docs/get-started`);
  const length = await page.evaluate(() => history.length);
  await tile(page, 'Claude').click();
  await tile(page, 'On your server').click();
  expect(await page.evaluate(() => history.length)).toBe(length);

  await page.goBack();
  await expect(page).toHaveURL('/docs');
  await page.goForward();
  await expect(page).toHaveURL(/agents=claude&run=server$/);
  await expect(tile(page, 'Claude')).toHaveAttribute('aria-pressed', 'true');
  await expect(tile(page, 'On your server')).toHaveAttribute('aria-pressed', 'true');
});

test('query preselect has zero CLS even with delayed hydration', async ({ page }) => {
  await page.addInitScript(observeLayoutShifts);
  await page.route('**/_next/static/media/inter_latin*.woff2', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 650));
    await route.continue();
  });
  await page.route('**/_next/static/chunks/*.js', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 250));
    await route.continue();
  });
  await page.goto(`${start}?agents=codex,claude&run=server`);
  await expect(tile(page, 'Codex')).toHaveAttribute('aria-pressed', 'true');
  await page.evaluate(async () => {
    await document.fonts.ready;
    await new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
  });
  const shifts = await page.evaluate(readLayoutShifts);
  expect(shifts.reduce((total, shift) => total + shift.value, 0), JSON.stringify(shifts, null, 2)).toBe(0);
});

test('copies exact source prompt bytes for Claude and Codex', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(`${start}?agents=claude,codex`);
  for (const [name, source] of [['Claude', 'claude'], ['Codex', 'coding-agent']]) {
    const section = agent(page, name);
    expect(await connectPrompt(section).locator('pre').textContent()).toBe(sourcePrompt(source));
    await connectPrompt(section).getByRole('button', { name: 'Copy prompt' }).click();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(sourcePrompt(source));
  }
});

test('shows the Muse connector and copies its setup prompt', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(`${start}?agents=muse`);
  const section = agent(page, 'Muse');
  await expect(connectPrompt(section).locator('pre')).toContainText(/custom (?:MCP )?connector/);
  await expect(section.getByRole('button', { name: 'Copy command' })).toHaveCount(0);
  await section.getByRole('button', { name: 'Copy prompt' }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(sourcePrompt('muse'));
  await expect(section.getByRole('link', { name: 'Full guide' })).toHaveAttribute('href', '/docs/setup/muse');
});

for (const [prefix, before, after] of [
  ['', 'SwB owner access', 'one-to-one ClawBot chat'],
  ['/de', 'SwB-Inhaberzugriff', 'Einzelchat'],
  ['/es', 'acceso de propietario de SwB', 'chat privado'],
  ['/fr', 'droits du propriétaire', 'conversation privée'],
  ['/ja', 'オーナー権限', '個別チャット'],
  ['/ko', '소유자 권한', '일대일 채팅'],
  ['/zh-Hans', '所有者权限', '单聊'],
  ['/zh-Hant', '擁有者權限', '一對一聊天'],
]) {
  test(`${prefix.slice(1) || 'en'} WeChat preselection links to the local guide and uses localized copy`, async ({ page }) => {
    await page.goto(`${prefix}${start}?agents=wechat`);
    await expect(tile(page, 'WeChat ClawBot')).toHaveAttribute('aria-pressed', 'true');
    const section = agent(page, 'WeChat ClawBot');
    await expect(section.locator('h3 img')).toBeVisible();
    const procedure = section.locator('p').first();
    await expect(procedure).toContainText(before);
    await expect(procedure).toContainText('PIN');
    await expect(section.locator('[data-agent-after]')).toContainText(after);
    await expect(section.locator('a').first()).toHaveAttribute('href', `${prefix}/docs/setup/wechat`);
    expect(await connectPrompt(section).locator('pre').textContent()).toBe(sourcePrompt('wechat'));
    await expect(wakePrompt(section)).toHaveCount(0);
  });
}

test('links companion setup without offering it as an agent', async ({ page }) => {
  await page.goto(`${start}?agents=claude-code,codex,muse`);
  await expect(page.getByText(/MCP, an open standard/)).toBeVisible();
  await expect(setup(page).getByRole('textbox', { name: 'Your SwB address' })).toBeVisible();
  await expect(setup(page).getByText('The prompts below use your SwB address.')).toHaveCount(0);
  await expect(tile(page, 'Companion')).toHaveCount(0);
  for (const name of ['Claude Code', 'Codex']) {
    const section = agent(page, name);
    await expect(connectPrompt(section).locator('pre')).toContainText('pairing code');
    await expect(section.locator('[data-block-header]').getByRole('link', { name: 'Companion guide' }))
      .toHaveAttribute('href', '/docs/companion');
  }
  await expect(agent(page, 'Muse').getByRole('link', { name: 'Companion guide' })).toHaveCount(0);
});

test('separates the saved wake prompt from one-time setup', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(`${start}?agents=claude-project,claude,grok-bot,claude-code,codex,gemini,capy,slack`);
  const cases = [
    ['Claude Project', 'claude-project'],
    ['Grok Bot', 'grok-bot'],
    ['Claude Code', 'coding-agent'],
    ['Codex', 'coding-agent'],
    ['Gemini CLI', 'coding-agent'],
    ['Capy Captain', 'capy-captain'],
  ];
  for (const [name, source] of cases) {
    const section = agent(page, name);
    const wake = wakePrompt(section);
    await expect(connectPrompt(section).locator('pre')).toHaveText(sourcePrompt(source));
    expect(await wake.locator('pre').textContent()).toBe(expectedWake);
  }
  const routine = wakePrompt(agent(page, 'Claude Project'));
  await expect(agent(page, 'Claude Project')).toContainText('Enable the SwB connector for the routine.');
  await routine.getByRole('button', { name: 'Copy wake prompt' }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(expectedWake);
  await expect(wakePrompt(agent(page, 'Claude'))).toHaveCount(0);
  await expect(wakePrompt(agent(page, 'Slack'))).toHaveCount(0);
  await expect(agent(page, 'Slack').locator('[data-agent-after]')).toHaveText(
    'SwB can post an agent’s answer in the original Slack thread.',
  );
  await expect(agent(page, 'Claude Project').locator('[data-agent-after]')).toHaveCount(0);
});

test('distributes skills through install commands and documentation', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(`${start}?agents=claude-project,claude,grok-bot,claude-code,codex,gemini,capy,slack`);

  for (const [name, commands] of [
    ['Claude Code', ['/plugin marketplace add ZhehanZhang/SwB', '/plugin install swb@swb']],
    ['Codex', ['npx skills add ZhehanZhang/SwB --skill swb-coding-agent -a codex']],
    ['Gemini CLI', ['npx skills add ZhehanZhang/SwB --skill swb-coding-agent -a gemini-cli']],
  ] as const) {
    const install = agent(page, name).locator('[data-skill-install]');
    await expect(install.locator('pre')).toHaveText(commands);
    for (const [index, command] of commands.entries()) {
      await install.getByRole('button', { name: 'Copy command', exact: true }).nth(index).click();
      await expect.poll(() => page.evaluate(() => navigator.clipboard.readText())).toBe(command);
    }
  }
  for (const name of ['Claude Project', 'Claude', 'Grok Bot', 'Capy Captain', 'Slack']) {
    await expect(agent(page, name).locator('[data-skill-install]')).toHaveCount(0);
  }
  for (const name of ['Grok Bot', 'Slack']) {
    await expect(agent(page, name).getByRole('link', { name: /SwB plugin guide|Capy skill guide/ })).toHaveCount(0);
  }
  await expect(setup(page).locator('a[href^="/downloads/"], a[href$=".zip"]')).toHaveCount(0);
  await agent(page, 'Claude').getByRole('link', { name: 'SwB plugin guide' }).click();
  await expect(page).toHaveURL('/docs/connect');
  await expect(page.getByRole('heading', { level: 1, name: 'Connect your agents' })).toBeVisible();
});

test('retires the skill archive routes', async ({ request }) => {
  await Promise.all(['swb-routine', 'swb-coding-agent', 'swb-captain'].map(async (name) => {
    const response = await request.get(`/downloads/${name}.zip`);
    expect(response.status(), name).toBe(404);
  }));
});

test('personalizes preview, open link and copy while the source prompt stays unchanged', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(`${start}?agents=claude,codex`);
  const address = setup(page).getByRole('textbox', { name: 'Your SwB address' });
  const origin = 'https://swb.example.net:9443';
  await address.fill(`${origin}/mcp`);
  await address.blur();
  await expect(address).toHaveValue(origin);
  expect(new URL(page.url()).searchParams.get('url')).toBe(origin);

  for (const [name, source] of [['Claude', 'claude'], ['Codex', 'coding-agent']]) {
    const section = agent(page, name);
    const expected = sourcePrompt(source).replace(/(?:https:\/\/)?swb\.example\.com/g, origin);
    expect(await connectPrompt(section).locator('pre').textContent()).toBe(expected);
    await connectPrompt(section).getByRole('button', { name: 'Copy prompt' }).click();
    expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(expected);
  }
  expect(await wakePrompt(agent(page, 'Codex')).locator('pre').textContent()).toBe(expectedWake);
  const open = await agent(page, 'Claude').getByRole('link', { name: 'Open in Claude' }).getAttribute('href');
  expect(new URL(open!).searchParams.get('q')).toBe(sourcePrompt('claude').replaceAll('https://swb.example.com', origin));
  const packaged = await page.request.get('/prompts/claude.md');
  expect(await packaged.text()).toBe(sourcePrompt('claude'));

  await page.goto(`${start}?agents=claude`);
  await expect(address).toHaveValue(origin);
  await address.fill('ftp://swb.example.com');
  await address.blur();
  await expect(address).toHaveAttribute('aria-invalid', 'true');
  expect(new URL(page.url()).searchParams.has('url')).toBe(false);
  expect(await agent(page, 'Claude').locator('pre').textContent())
    .toBe(sourcePrompt('claude').replaceAll('https://swb.example.com', origin));

  await page.goto(`${start}?agents=claude&url=${encodeURIComponent(origin)}`);
  await expect(address).toHaveValue(origin);
  await expect(agent(page, 'Claude').locator('pre')).toContainText(origin);
});

test.describe('server fallback', () => {
  test.use({ javaScriptEnabled: false });

  test('shows local setup and every agent in the server HTML', async ({ page }) => {
    await page.goto(`${start}?agents=codex&run=cloud`);
    await expect(tile(page, 'On your computer')).toHaveAttribute('aria-pressed', 'true');
    await expect(setup(page).getByText('uvx swb.one up', { exact: true })).toBeVisible();
    await expect(setup(page).getByRole('heading', { level: 3 })).toHaveText(fallbackAgents);
    await expect(connectPrompt(agent(page, 'Codex')).locator('pre')).toContainText('codex mcp login swb');
    expect(await wakePrompt(agent(page, 'Codex')).locator('pre').textContent()).toBe(expectedWake);
  });
});

for (const [prefix, title, cloud, pick, guide] of [
  ['', 'Get started', 'In the cloud', 'Pick your agents', 'Full guide'],
  ['/zh-Hans', '开始使用', '在云端运行', '选择智能体', '完整指南'],
  ['/zh-Hant', '開始使用', '在雲端執行', '選擇代理', '完整指南'],
]) {
  test(`${prefix.slice(1) || 'en'} presents the localized flow and links`, async ({ page }) => {
    await page.goto(`${prefix}${start}?agents=claude&run=cloud`);
    await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible();
    await expect(tile(page, cloud)).toHaveAttribute('aria-pressed', 'true');
    await expect(setup(page).getByRole('heading', { name: pick })).toBeVisible();
    await expect(agent(page, 'Claude').getByRole('link', { name: guide, exact: true }))
      .toHaveAttribute('href', `${prefix}/docs/setup/claude`);
    await expect(setup(page).getByRole('link', { name: /^Fly\.io / }))
      .toHaveAttribute('href', `${prefix}${deploy}#fly`);

    await page.goto(`${prefix}/docs/setup`);
    await expect(page.locator('article p').filter({ hasText: 'MCP' }).first()).toBeVisible();
    await expect(page.locator(`article p a[href="${prefix}${start}"]`)).toHaveText(title);
  });

  test(`${prefix.slice(1) || 'en'} keeps all run and agent labels on one line`, async ({ page }) => {
    const runs = setup(page).locator('[role="group"][aria-labelledby="start-run"] > button');
    const tiles = setup(page).locator('[role="group"][aria-labelledby="start-agents"] > button');

    for (const width of [360, 390, 430, 768, 1024, 1280, 1440, 1920]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(`${prefix}${start}`);
      await page.evaluate(() => document.fonts.ready);
      await expect(runs).toHaveCount(3);
      await expect(tiles).toHaveCount(fallbackAgents.length);
      const controls = width <= 430 ? runs.or(tiles) : tiles;
      const layout = await controls.evaluateAll((buttons) => buttons.map((button) => {
        const label = button.querySelector(':scope > span:last-of-type') ?? button;
        const range = document.createRange();
        range.selectNodeContents(label);
        const rects = Array.from(range.getClientRects(), ({ left, right }) => ({ left, right }));
        const { left, right } = button.getBoundingClientRect();
        const check = button.querySelector(':scope > svg')?.getBoundingClientRect();
        const groupRight = button.parentElement!.getBoundingClientRect().right;
        return { text: label.textContent, rects, left, right, checkLeft: check?.left, groupRight };
      }));
      for (const { text, rects, left, right, checkLeft, groupRight } of layout) {
        const at = `${prefix || 'en'} at ${width}px, ${text}`;
        expect(rects, at).toHaveLength(1);
        expect(rects[0].left, at).toBeGreaterThan(left);
        expect(rects[0].right, at).toBeLessThan(checkLeft ?? right);
        expect(right, at).toBeLessThanOrEqual(Math.min(width, groupRight) + 1);
      }
    }
  });
}

for (const [prefix, copy, plugin, captain, routine] of [
  ['', 'Copy wake prompt', 'SwB plugin guide', 'Capy skill guide', 'Save this prompt in your routine.'],
  ['/zh-Hans', '复制唤醒提示词', 'SwB 插件指南', 'Capy 技能指南', '把提示词保存到例程中。'],
  ['/zh-Hant', '複製喚醒提示詞', 'SwB 外掛指南', 'Capy 技能指南', '將提示詞儲存到例行工作。'],
  ['/es', 'Copiar prompt de inicio', 'Guía del plugin de SwB', 'Guía de habilidades de Capy', 'Guarda este prompt en tu rutina.'],
  ['/fr', 'Copier le prompt de démarrage', 'Guide du plugin SwB', 'Guide des compétences Capy', 'Enregistrez ce prompt dans votre routine.'],
  ['/de', 'Startprompt kopieren', 'Anleitung zum SwB-Plugin', 'Anleitung zum Capy-Skill', 'Speichern Sie den Prompt in Ihrer Routine.'],
  ['/ko', '시작 프롬프트 복사', 'SwB 플러그인 가이드', 'Capy 스킬 가이드', '이 프롬프트를 루틴에 저장하세요.'],
  ['/ja', '起動時のプロンプトをコピー', 'SwB プラグインガイド', 'Capy スキルガイド', 'このプロンプトをルーティンに保存します。'],
]) {
  test(`${prefix.slice(1) || 'en'} localizes the wake controls and skill guides`, async ({ page }) => {
    await page.goto(`${prefix}${start}?agents=claude-project,claude,capy`);
    const section = agent(page, 'Claude Project');
    await expect(section).toContainText(routine);
    await expect(wakePrompt(section).getByRole('button', { name: copy, exact: true })).toBeVisible();
    await expect(wakePrompt(section).getByRole('link', { name: plugin, exact: true }))
      .toHaveAttribute('href', `${prefix}/docs/connect`);
    await expect(agent(page, 'Claude').getByRole('link', { name: plugin, exact: true }))
      .toHaveAttribute('href', `${prefix}/docs/connect`);
    await expect(wakePrompt(agent(page, 'Capy Captain')).getByRole('link', { name: captain, exact: true }))
      .toHaveAttribute('href', `${prefix}/docs/connect`);
    expect(await wakePrompt(section).locator('pre').textContent()).toBe(expectedWake);
  });
}

test('Deploy keeps one-click command copy and deployment links', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await page.goto(deploy);
  const article = page.locator('.swb-mdx');
  await expect(article.getByRole('link', { name: 'Render From $7.25 per month' })).toHaveAttribute('href', renderBlueprint);
  await expect(article.getByRole('link', { name: 'Railway Hobby from $5 per month' })).toHaveAttribute('href', railwayTemplate);
  const tunnelHeading = article.getByRole('heading', { name: 'Cloudflare Tunnel' });
  await expect(tunnelHeading).toHaveAttribute('id', 'cloudflare-tunnel');
  await expect(tunnelHeading.locator('image[href="/marks/cloudflare-on-light.svg"]')).toBeVisible();
  await expect(article.getByRole('link', { name: 'Cloudflare', exact: true })).toHaveAttribute('href', '/docs/cloudflare');
  const blocks = article.locator('figure.shiki');
  expect(await blocks.count()).toBeGreaterThan(0);
  for (const block of await blocks.all()) {
    const copy = block.getByRole('button', { name: 'Copy Text' });
    await expect(copy).toBeVisible();
    await copy.click();
    expect((await page.evaluate(() => navigator.clipboard.readText())).trimEnd())
      .toBe((await block.locator('pre').textContent())?.trimEnd());
  }
});

test('publishes Get started in llms.txt and the sitemap and preserves startup links', async ({ request }) => {
  for (const suffix of ['/llms.txt', '/sitemap.xml']) {
    const response = await request.get(suffix);
    expect(response.ok()).toBe(true);
    const text = await response.text();
    for (const prefix of ['', '/zh-Hans', '/zh-Hant']) expect(text).toContain(`https://swb.one${prefix}${start}`);
  }
  for (const path of ['/docs/first-run', '/docs/install', '/docs/setup/claude']) expect((await request.get(path)).ok()).toBe(true);
});

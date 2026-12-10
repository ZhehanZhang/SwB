import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test, type Page } from '@playwright/test';

const groups = [
  [
    ['Claude Projects', 'claude-project', 'claude.png'],
    ['Claude', 'claude', 'claude.png'],
    ['Claude Code', 'claude-code', 'claude-code.png'],
    ['ChatGPT', 'chatgpt', 'chatgpt.png'],
    ['ChatGPT dots', 'dots', 'dots.png'],
    ['Codex', 'codex', 'codex.png'],
    ['Grok', 'grok', 'grok.png'],
    ['Grok Bot', 'grok-bot', 'grok-bot.png'],
    ['Antigravity', 'antigravity-cloud', 'antigravity.png'],
    ['Antigravity CLI', 'antigravity-cli', 'antigravity.png'],
    ['Muse', 'muse', 'muse.png'],
    ['Muse Code', 'muse-code', 'muse.png'],
  ],
  [
    ['Amp', 'amp', 'amp.png'],
    ['Factory', 'factory', 'public/avatars/factory.png'],
    ['GitHub Copilot', 'github-copilot', 'public/avatars/github.png'],
    ['Devin', 'devin', 'public/avatars/devin.png'],
    ['Cursor', 'cursor', 'public/avatars/cursor.png'],
    ['Capy Captain', 'capy-captain', 'public/marks/captain.webp'],
    ['OpenClaw', 'openclaw', 'openclaw.png'],
    ['Conductor', 'conductor', 'public/avatars/conductor.png'],
    ['Orca', 'orca', 'orca.png'],
    ['Paseo', 'paseo', 'paseo.png'],
    ['Herdr', 'herdr', 'public/avatars/herdr.png'],
    ['Rex', 'rex', 'public/avatars/rex.png'],
    ['Paradev', 'paradev', 'public/avatars/paradev.png'],
    ['Happy', 'happy', 'public/avatars/happy.png'],
    ['Orchestrator', 'orchestrator', 'public/avatars/orchestrator.png'],
    ['Tembo', 'tembo', 'public/avatars/tembo.png'],
    ['Hoplite', 'hoplite', 'public/avatars/hoplite.png'],
    ['Agent of Empires', 'agent-of-empires', 'public/avatars/agent-of-empires.png'],
    ['bb', 'bb', 'public/avatars/bb.png'],
    ['boxes.dev', 'boxes', 'public/avatars/boxes.png'],
    ['Claude Squad', 'claude-squad', 'public/avatars/claude-squad.png'],
    ['cmux', 'cmux', 'public/avatars/cmux.png'],
    ['Emdash', 'emdash', 'public/avatars/emdash.png'],
    ['Maestro', 'maestro', 'public/avatars/maestro.png'],
    ['Vibe Kanban', 'vibe-kanban', 'public/avatars/vibe-kanban.png'],
    ['MonoCode', 'monocode', 'public/avatars/monocode.png'],
    ['Multica', 'multica', 'public/avatars/multica.png'],
    ['OpenChamber', 'openchamber', 'public/avatars/openchamber.png'],
    ['Traycer', 'traycer', 'public/avatars/traycer.png'],
    ['Pi', 'pi', 'pi.png'],
    ['fx', 'fx', 'fx.png'],
    ['omp', 'omp', 'omp.png'],
    ['Kiro', 'kiro', 'kiro.png'],
    ['Cline', 'cline', 'cline.png'],
    ['MCP client', 'mcp-client', '.lucide-terminal'],
  ],
  [
    ['Slack', 'slack', 'marks/slack.svg'],
    ['Discord', 'discord', 'marks/discord.svg'],
    ['Telegram', 'telegram', 'public/avatars/telegram.png'],
    ['Feishu / Lark', 'lark', 'assets/lark.svg'],
    ['Matrix', 'matrix', 'public/marks/matrix.svg'],
    ['WeChat ClawBot', 'wechat', 'assets/wechat.svg'],
    ['iMessage', 'imessage', 'public/avatars/imessage.png'],
    ['GitHub', 'github', 'public/avatars/github.png'],
    ['Webhooks', 'webhooks', '.lucide-webhook'],
  ],
] as const;

const locales = {
  en: {
    definition: 'An agent is an AI that can read and send SwB messages.',
    groups: ['First-Party Agents', 'Third Party Agents & ADEs', 'Chat Platforms & Events'],
    more: 'More',
    anchors: ['agent-guidance', 'connect-with-a-pairing-code', 'inbox-event-stream'],
  },
  de: {
    definition: 'Ein Agent ist eine KI, die SwB-Nachrichten lesen und senden kann.',
    groups: ['Erstanbieter-Agenten', 'Drittanbieter-Agenten & ADEs', 'Chatplattformen & Ereignisse'],
    more: 'Mehr',
    anchors: ['anleitung-für-agenten', 'mit-einem-kopplungscode-verbinden', 'ereignisstrom-des-posteingangs'],
  },
  es: {
    definition: 'Un agente es una IA que puede leer y enviar mensajes de SwB.',
    groups: ['Agentes oficiales', 'Agentes de terceros y ADE', 'Plataformas de chat y eventos'],
    more: 'Más',
    anchors: ['instrucciones-para-el-agente', 'conectar-con-un-código-de-emparejamiento', 'flujo-de-eventos-de-la-bandeja-de-entrada'],
  },
  fr: {
    definition: 'Un agent est une IA qui peut lire et envoyer des messages SwB.',
    groups: ['Agents officiels', 'Agents tiers et ADE', 'Messageries et événements'],
    more: 'Plus',
    anchors: ['instructions-pour-les-agents', 'connecter-un-agent-avec-un-code-dappairage', 'flux-des-événements-de-la-boîte-de-réception'],
  },
  ja: {
    definition: 'エージェントは、SwB のメッセージを読み取って送信できる AI です。',
    groups: ['公式エージェント', '他社エージェントと ADE', 'チャットとイベント'],
    more: 'その他',
    anchors: ['エージェント向けの指示', 'ペアリングコードで接続する', 'インボックスのイベントストリーム'],
  },
  ko: {
    definition: '에이전트는 SwB 메시지를 읽고 보낼 수 있는 AI입니다.',
    groups: ['공식 에이전트', '서드파티 에이전트 및 ADE', '채팅 플랫폼 및 이벤트'],
    more: '더 보기',
    anchors: ['에이전트-지침', '페어링-코드로-연결', '받은편지함-이벤트-스트림'],
  },
  'zh-Hans': {
    definition: '智能体是能读取和发送 SwB 消息的 AI。',
    groups: ['官方智能体', '第三方智能体与 ADE', '聊天平台与事件'],
    more: '更多',
    anchors: ['智能体指引', '用配对码连接', '收件箱事件流'],
  },
  'zh-Hant': {
    definition: '代理是能讀取和傳送 SwB 訊息的 AI。',
    groups: ['官方代理', '第三方代理與 ADE', '聊天平台與事件'],
    more: '更多',
    anchors: ['代理指引', '用配對碼連接', '收件匣事件串流'],
  },
};

const pickerLabel = (page: Page, name: string) => page.locator('[data-app-setup-picker]').getByRole('checkbox', { name, exact: true }).locator('xpath=..');

for (const [lang, copy] of Object.entries(locales)) {
  test(`${lang} Connect links to the Get started selector and Get started lists every app`, async ({ page, request }) => {
    const docs = lang === 'en' ? '/docs' : `/${lang}/docs`;
    expect((await page.goto(`${docs}/connect`))?.status()).toBe(200);
    const article = page.locator('.swb-mdx');
    await expect(article.locator('[data-connect-picker], [data-app-setup-picker], [data-app-picker]')).toHaveCount(0);
    await expect(article.locator(`a[href="${docs}/get-started#deploy-swb"]`)).toHaveCount(1);
    await expect(article.locator(`a[href="${docs}/get-started#connect-your-apps"]`)).toHaveCount(1);
    await expect(article.getByText(copy.definition, { exact: true })).toBeVisible();
    for (const anchor of copy.anchors) {
      await expect(article.locator(`h2[id="${anchor}"]`)).toBeVisible();
    }

    await page.goto(`${docs}/get-started`);
    const picker = page.locator('[data-app-setup-picker]');
    const labels = copy.groups;
    await expect(picker.getByRole('heading', { level: 3 })).toHaveText(labels);
    await expect(picker.getByRole('checkbox')).toHaveCount(groups.flat().length);
    const urls: string[] = [];
    for (const [index, entries] of groups.entries()) {
      const group = picker.getByRole('group', { name: labels[index], exact: true });
      await expect(group.locator('label')).toHaveText(entries.map(([name]) => name));
      for (const [, slug] of entries) urls.push(`${docs}/setup/${slug}`);
    }
    urls.push(`${docs}/setup/connect-another-app`);
    await Promise.all(urls.map(async (href) => {
      const response = await request.get(href, { maxRedirects: 0 });
      expect(response.status(), href).toBe(200);
    }));
    await expect(article.getByRole('link').filter({ has: page.locator('h3') })).toHaveCount(3);
    for (const slug of ['install', 'first-run', 'deploy']) {
      await expect(article.locator(`a[href="${docs}/${slug}"]`)).toBeVisible();
    }
  });
}

test('Install and Connect carry no app selector and Connect links to Get started', async ({ page }) => {
  for (const path of ['/docs/install', '/docs/connect', '/docs/setup/slack']) {
    await page.goto(path);
    await expect(page.locator('.swb-mdx [data-connect-picker], .swb-mdx [data-app-setup-picker], .swb-mdx [data-app-picker]'), path).toHaveCount(0);
  }
  await page.goto('/docs/connect');
  await expect(page.locator('.swb-mdx a[href="/docs/get-started#deploy-swb"]')).toHaveCount(1);
});

test('Connect marks use the bundled avatars and app glyphs with round clipping', async ({ page, request }) => {
  await page.goto('/docs/get-started');
  for (const [name, , asset] of groups.flat()) {
    const link = pickerLabel(page, name);
    const mark = link.locator('.swb-mark-tile');
    const fits = await link.evaluate((node) => {
      const tile = node.getBoundingClientRect();
      const label = node.querySelector('[data-app-picker-name]')!.getBoundingClientRect();
      return label.left >= tile.left && label.right <= tile.right && node.getAttribute('title') === node.querySelector('[data-app-picker-name]')!.textContent;
    });
    expect(fits, name).toBe(true);
    await expect(mark).toBeVisible();
    const geometry = await mark.evaluate((node) => {
      const { width, height } = node.getBoundingClientRect();
      const { borderTopLeftRadius, overflow } = getComputedStyle(node);
      const radius = borderTopLeftRadius.endsWith('%') ? width * parseFloat(borderTopLeftRadius) / 100 : parseFloat(borderTopLeftRadius);
      return { square: width === height, round: radius >= width / 2, overflow };
    });
    expect(geometry, name).toEqual({ square: true, round: true, overflow: 'hidden' });

    if (asset.startsWith('.')) {
      await expect(mark.locator(asset)).toBeVisible();
      continue;
    }
    const image = await mark.locator('img').count()
      ? (await mark.locator('img').getAttribute('src'))!
      : (await mark.locator('.swb-mark-glyph').evaluate((node) => getComputedStyle(node).maskImage)).slice(5, -2);
    const response = await request.get(image);
    expect(response.status(), name).toBe(200);
    const path = asset.startsWith('public/') ? `site/${asset}`
      : asset.endsWith('.png') ? `src/switchboard/slack/avatars/${asset}`
      : asset.startsWith('marks/') ? `src/switchboard/${asset}` : `web/src/${asset}`;
    expect(await response.body(), name).toEqual(readFileSync(resolve(__dirname, '../../..', path)));
  }
});

test('edge rings mark only the avatars that match the page theme', async ({ page }) => {
  const edgeOf = (name: string) => pickerLabel(page, name)
    .locator('.swb-mark-tile').evaluate((node) => ({ tone: node.getAttribute('data-tone'), edge: getComputedStyle(node, '::after').boxShadow }));

  await page.emulateMedia({ colorScheme: 'dark' });
  await page.goto('/docs/get-started');
  await expect(page.locator('html')).toHaveClass(/dark/);
  const darkPlain = (await edgeOf('Claude')).edge;
  expect(await edgeOf('Conductor')).toEqual({ tone: 'dark', edge: 'rgba(255, 255, 255, 0.28) 0px 0px 0px 1px inset' });
  expect(await edgeOf('Muse')).toEqual({ tone: 'light', edge: 'none' });
  expect(darkPlain).toBe('none');

  await page.emulateMedia({ colorScheme: 'light' });
  await page.goto('/docs/get-started');
  await expect(page.locator('html')).not.toHaveClass(/dark/);
  const lightPlain = (await edgeOf('Claude')).edge;
  expect(await edgeOf('Muse')).toEqual({ tone: 'light', edge: 'rgba(0, 0, 0, 0.22) 0px 0px 0px 1px inset' });
  expect(await edgeOf('Conductor')).toEqual({ tone: 'dark', edge: 'none' });
  expect(lightPlain).toBe('none');
});

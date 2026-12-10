import { appFacts } from './app-facts';
import type { Locale } from './locales';

type Entry = readonly [name: string, slug: string, mark: string, prompt: string];

export const appGroups = {
  firstParty: [
    ['Claude Projects', 'claude-project', 'claude', 'claude-project'],
    ['Claude', 'claude', 'claude', 'claude'],
    ['Claude Code', 'claude-code', 'claude-code', 'claude-code'],
    ['ChatGPT', 'chatgpt', 'chatgpt', 'chatgpt'],
    ['ChatGPT dots', 'dots', 'dots', 'dots'],
    ['Codex', 'codex', 'codex', 'codex'],
    ['Grok', 'grok', 'grok', 'grok'],
    ['Grok Bot', 'grok-bot', 'grok-bot', 'grok-bot'],
    ['Antigravity', 'antigravity-cloud', 'antigravity', 'antigravity-cloud'],
    ['Antigravity CLI', 'antigravity-cli', 'antigravity', 'antigravity-cli'],
    ['Muse', 'muse', 'muse', 'muse'],
    ['Muse Code', 'muse-code', 'muse', 'muse-code'],
  ],
  thirdParty: [
    ['Amp', 'amp', 'amp', 'amp'],
    ['Factory', 'factory', 'factory', 'factory'],
    ['GitHub Copilot', 'github-copilot', 'github', 'github-copilot'],
    ['Devin', 'devin', 'devin', 'devin'],
    ['Cursor', 'cursor', 'cursor', 'cursor'],
    ['Capy Captain', 'capy-captain', 'capy', 'capy-captain'],
    ['OpenClaw', 'openclaw', 'openclaw', 'openclaw'],
    ['Conductor', 'conductor', 'conductor', 'conductor'],
    ['Orca', 'orca', 'orca', 'orca'],
    ['Paseo', 'paseo', 'paseo', 'paseo'],
    ['Herdr', 'herdr', 'herdr', 'herdr'],
    ['Rex', 'rex', 'rex', 'rex'],
    ['Paradev', 'paradev', 'paradev', 'paradev'],
    ['Happy', 'happy', 'happy', 'happy'],
    ['Orchestrator', 'orchestrator', 'orchestrator', 'orchestrator'],
    ['Tembo', 'tembo', 'tembo', 'tembo'],
    ['Hoplite', 'hoplite', 'hoplite', 'hoplite'],
    ['Agent of Empires', 'agent-of-empires', 'agent-of-empires', 'agent-of-empires'],
    ['bb', 'bb', 'bb', 'bb'],
    ['boxes.dev', 'boxes', 'boxes', 'boxes'],
    ['Claude Squad', 'claude-squad', 'claude-squad', 'claude-squad'],
    ['cmux', 'cmux', 'cmux', 'cmux'],
    ['Emdash', 'emdash', 'emdash', 'emdash'],
    ['Maestro', 'maestro', 'maestro', 'maestro'],
    ['Vibe Kanban', 'vibe-kanban', 'vibe-kanban', 'vibe-kanban'],
    ['MonoCode', 'monocode', 'monocode', 'monocode'],
    ['Multica', 'multica', 'multica', 'multica'],
    ['OpenChamber', 'openchamber', 'openchamber', 'openchamber'],
    ['Traycer', 'traycer', 'traycer', 'traycer'],
    ['Pi', 'pi', 'pi', 'pi'],
    ['fx', 'fx', 'fx', 'fx'],
    ['omp', 'omp', 'omp', 'omp'],
    ['Kiro', 'kiro', 'kiro', 'kiro'],
    ['Cline', 'cline', 'cline', 'cline'],
    ['MCP client', 'mcp-client', 'mcp', 'mcp-client'],
  ],
  chatEvents: [
    ['Slack', 'slack', 'slack', 'slack'],
    ['Discord', 'discord', 'discord', 'discord'],
    ['Telegram', 'telegram', 'telegram', 'telegram'],
    ['Feishu / Lark', 'lark', 'lark', 'lark'],
    ['Matrix', 'matrix', 'matrix', 'matrix'],
    ['WeChat ClawBot', 'wechat', 'wechat', 'wechat'],
    ['iMessage', 'imessage', 'imessage', 'imessage'],
    ['GitHub', 'github', 'github', 'github'],
    ['Webhooks', 'webhooks', 'webhook', 'webhook'],
  ],
} as const satisfies Record<string, readonly Entry[]>;

type GroupLabels = readonly [string, string, string];

export const groupLabels = {
  en: ['First-Party Agents', 'Third Party Agents & ADEs', 'Chat Platforms & Events'],
  de: ['Erstanbieter-Agenten', 'Drittanbieter-Agenten & ADEs', 'Chatplattformen & Ereignisse'],
  es: ['Agentes oficiales', 'Agentes de terceros y ADE', 'Plataformas de chat y eventos'],
  fr: ['Agents officiels', 'Agents tiers et ADE', 'Messageries et événements'],
  ja: ['公式エージェント', '他社エージェントと ADE', 'チャットとイベント'],
  ko: ['공식 에이전트', '서드파티 에이전트 및 ADE', '채팅 플랫폼 및 이벤트'],
  'zh-Hans': ['官方智能体', '第三方智能体与 ADE', '聊天平台与事件'],
  'zh-Hant': ['官方代理', '第三方代理與 ADE', '聊天平台與事件'],
} satisfies Record<Locale, GroupLabels>;

export const appChoices = Object.values(appGroups).flatMap((entries) =>
  entries.map(([name, id, mark, prompt]) => ({ id, name, mark, prompt, facts: appFacts[id] })));

export const names = {
  'claude-project': 'Claude Projects', 'gemini-cli': 'Gemini CLI', amp: 'Amp', orca: 'Orca', paseo: 'Paseo',
  claude: 'Claude', chatgpt: 'ChatGPT', dots: 'ChatGPT dots', grok: 'Grok', muse: 'Muse', gemini: 'Gemini',
  capy: 'Capy Captain', 'claude-routine': 'Claude routines', 'grok-bot': 'Grok Bot', conductor: 'Conductor',
  'claude-code': 'Claude Code', codex: 'Codex', goose: 'Goose', opencode: 'OpenCode', dsh: 'DeepSeek Harness',
  local: 'Local sessions', slack: 'Slack', discord: 'Discord', telegram: 'Telegram', wechat: 'WeChat ClawBot',
  github: 'GitHub', webhook: 'Webhooks', swb: 'SwB',
};

export const heroLines = {
  en: [['Patch', { mark: 'slack' }], ['into', { mark: 'claude' }]],
  de: [['Verbinde', { mark: 'slack' }], ['mit', { mark: 'claude' }]],
  es: [['Conecta', { mark: 'slack' }], ['con', { mark: 'claude' }]],
  fr: [['Branchez', { mark: 'slack' }], ['sur', { mark: 'claude' }]],
  ja: [[{ mark: 'slack' }, 'を'], [{ mark: 'claude' }, 'につなぐ']],
  ko: [[{ mark: 'slack' }, '을'], [{ mark: 'claude' }, '에 연결']],
  'zh-Hans': [['把', { mark: 'slack' }], ['接入', { mark: 'claude' }]],
  'zh-Hant': [['把', { mark: 'slack' }], ['接上', { mark: 'claude' }]],
};

export const heroAlt = {
  en: 'Slack and Claude patch into SwB',
  de: 'Slack und Claude verbinden sich mit SwB',
  es: 'Slack y Claude se conectan a SwB',
  fr: 'Slack et Claude se branchent sur SwB',
  ja: 'Slack と Claude が SwB につながる',
  ko: 'Slack과 Claude가 SwB에 연결됩니다',
  'zh-Hans': 'Slack 和 Claude 接入 SwB',
  'zh-Hant': 'Slack 和 Claude 接上 SwB',
};

export const groups = {
  en: { agents: 'Agents', coding: 'Coding agents and agent tools', channels: 'Channels' },
  de: { agents: 'Agenten', coding: 'Coding-Agenten und Agent-Tools', channels: 'Kanäle' },
  es: { agents: 'Agentes', coding: 'Agentes de código y herramientas', channels: 'Canales' },
  fr: { agents: 'Agents', coding: 'Agents de code et outils', channels: 'Canaux' },
  ja: { agents: 'エージェント', coding: 'コーディングエージェントとツール', channels: 'チャネル' },
  ko: { agents: '에이전트', coding: '코딩 에이전트와 도구', channels: '채널' },
  'zh-Hans': { agents: '智能体', coding: '编程智能体与工具', channels: '渠道' },
  'zh-Hant': { agents: '代理', coding: '程式開發代理與工具', channels: '頻道' },
};

export const hosting = {
  en: { free: 'Free', computer: 'Your computer', server: 'Your server', guide: 'Deploy guide', fly: 'Free with a card', render: 'From $7.25 per month', railway: 'Hobby from $5 per month' },
  de: { free: 'Kostenlos', computer: 'Ihr Computer', server: 'Ihr Server', guide: 'Anleitung zur Bereitstellung', fly: 'Kostenlos mit Karte', render: 'Ab 7,25 USD im Monat', railway: 'Hobby ab 5 USD im Monat' },
  es: { free: 'Gratis', computer: 'Tu equipo', server: 'Tu servidor', guide: 'Guía de despliegue', fly: 'Gratis con tarjeta', render: 'Desde 7,25 USD al mes', railway: 'Hobby desde 5 USD al mes' },
  fr: { free: 'Gratuit', computer: 'Votre ordinateur', server: 'Votre serveur', guide: 'Guide de déploiement', fly: 'Gratuit avec une carte', render: 'Dès 7,25 $ US par mois', railway: 'Hobby dès 5 $ US par mois' },
  ja: { free: '無料', computer: '自分のパソコン', server: '自分のサーバー', guide: 'デプロイガイド', fly: 'カード登録で無料', render: '月額 7.25 米ドルから', railway: 'Hobby 月額 5 米ドルから' },
  ko: { free: '무료', computer: '내 컴퓨터', server: '내 서버', guide: '배포 가이드', fly: '결제 카드 등록 시 무료', render: '월 7.25달러부터', railway: 'Hobby 월 5달러부터' },
  'zh-Hans': { free: '免费', computer: '自己的电脑', server: '自己的服务器', guide: '部署指南', fly: '添加付款卡即可免费', render: '每月 7.25 美元起', railway: 'Hobby 每月 5 美元起' },
  'zh-Hant': { free: '免費', computer: '自己的電腦', server: '自己的伺服器', guide: '部署指南', fly: '新增付款卡即可免費', render: '每月 7.25 美元起', railway: 'Hobby 每月 5 美元起' },
};

export const alts = {
  apps: { en: 'Apps that connect to SwB', de: 'Apps für SwB', es: 'Apps que se conectan a SwB', fr: 'Apps reliées à SwB', ja: 'SwB につながるアプリ', ko: 'SwB에 연결되는 앱', 'zh-Hans': '可接入 SwB 的应用', 'zh-Hant': '可接上 SwB 的應用' },
  lanes: { en: 'Messages flow from apps through SwB to agents', de: 'Nachrichten laufen von Apps über SwB zu Agenten', es: 'Los mensajes pasan de las apps a los agentes por SwB', fr: 'Les messages passent des apps aux agents par SwB', ja: 'メッセージはアプリから SwB を通ってエージェントに届く', ko: '메시지가 앱에서 SwB를 거쳐 에이전트로 갑니다', 'zh-Hans': '消息从应用经过 SwB 送到智能体', 'zh-Hant': '訊息從應用經過 SwB 送到代理' },
};

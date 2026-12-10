export const names = {
  'claude-project': 'Claude Projects', 'antigravity-cli': 'Antigravity CLI', 'antigravity-cloud': 'Antigravity', amp: 'Amp', orca: 'Orca', paseo: 'Paseo',
  claude: 'Claude', chatgpt: 'ChatGPT', dots: 'ChatGPT dots', grok: 'Grok', muse: 'Muse', 'muse-code': 'Muse Code', gemini: 'Gemini',
  capy: 'Capy Captains', openclaw: 'OpenClaw', 'claude-routine': 'Claude routines', 'grok-bot': 'Grok Bot', conductor: 'Conductor',
  'claude-code': 'Claude Code', codex: 'Codex', goose: 'Goose', opencode: 'OpenCode', dsh: 'DeepSeek Harness',
  local: 'Local sessions', slack: 'Slack', discord: 'Discord', telegram: 'Telegram', wechat: 'WeChat ClawBot',
  github: 'GitHub', 'github-copilot': 'GitHub Copilot', webhook: 'Webhooks', swb: 'SwB', rex: 'Rex', herdr: 'Herdr', lark: 'Feishu / Lark', matrix: 'Matrix',
  imessage: 'iMessage',
  paradev: 'Paradev', happy: 'Happy', orchestrator: 'Orchestrator', devin: 'Devin', cursor: 'Cursor', tembo: 'Tembo', hoplite: 'Hoplite', 'agent-of-empires': 'Agent of Empires', bb: 'bb', boxes: 'boxes.dev', 'claude-squad': 'Claude Squad', cmux: 'cmux', emdash: 'Emdash', maestro: 'Maestro', 'vibe-kanban': 'Vibe Kanban', monocode: 'MonoCode', multica: 'Multica', openchamber: 'OpenChamber', traycer: 'Traycer', factory: 'Factory',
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
  en: {
    firstPartyAgents: 'First-Party Agents',
    thirdPartyAgents: 'Third Party Agents & ADEs',
    chatPlatformsEvents: 'Chat Platforms & Events',
  },
  de: {
    firstPartyAgents: 'Erstanbieter-Agenten',
    thirdPartyAgents: 'Drittanbieter-Agenten & ADEs',
    chatPlatformsEvents: 'Chatplattformen & Ereignisse',
  },
  es: {
    firstPartyAgents: 'Agentes oficiales',
    thirdPartyAgents: 'Agentes de terceros y ADE',
    chatPlatformsEvents: 'Plataformas de chat y eventos',
  },
  fr: {
    firstPartyAgents: 'Agents officiels',
    thirdPartyAgents: 'Agents tiers et ADE',
    chatPlatformsEvents: 'Messageries et événements',
  },
  ja: {
    firstPartyAgents: '公式エージェント',
    thirdPartyAgents: '他社エージェントと ADE',
    chatPlatformsEvents: 'チャットとイベント',
  },
  ko: {
    firstPartyAgents: '공식 에이전트',
    thirdPartyAgents: '서드파티 에이전트 및 ADE',
    chatPlatformsEvents: '채팅 플랫폼 및 이벤트',
  },
  'zh-Hans': {
    firstPartyAgents: '官方智能体',
    thirdPartyAgents: '第三方智能体与 ADE',
    chatPlatformsEvents: '聊天平台与事件',
  },
  'zh-Hant': {
    firstPartyAgents: '官方代理',
    thirdPartyAgents: '第三方代理與 ADE',
    chatPlatformsEvents: '聊天平台與事件',
  },
};

export const hosting = {
  en: { free: 'Free', computer: 'Your computer', server: 'Your server', guide: 'Deploy guide', fly: 'Free with a card', render: 'From $7.25 per month', railway: 'Hobby from $5 per month' },
  de: { free: 'Kostenlos', computer: 'Ihr Computer', server: 'Ihr Server', guide: 'Anleitung zur Bereitstellung', fly: 'Kostenlos mit Karte', render: 'Ab 7,25 USD im Monat', railway: 'Hobby ab 5 USD im Monat' },
  es: { free: 'Gratis', computer: 'Tu equipo', server: 'Tu servidor', guide: 'Guía de despliegue', fly: 'Gratis con tarjeta', render: 'Desde 7,25 USD al mes', railway: 'Hobby desde 5 USD al mes' },
  fr: { free: 'Gratuit', computer: 'Votre ordinateur', server: 'Votre serveur', guide: 'Guide de déploiement', fly: 'Gratuit avec une carte', render: 'Dès 7,25 $ US par mois', railway: 'Hobby dès 5 $ US par mois' },
  ja: { free: '無料', computer: '自分のパソコン', server: '自分のサーバー', guide: 'デプロイガイド', fly: 'カード登録で無料', render: '月額 7.25 米ドルから', railway: 'Hobby 月額 5 米ドルから' },
  ko: { free: '무료', computer: '내 컴퓨터', server: '내 서버', guide: '배포 가이드', fly: '결제 카드 등록 시 무료', render: '월 7.25달러부터', railway: 'Hobby 월 5달러부터' },
  'zh-Hans': { free: '免费', computer: '自己的电脑', server: '自己的服务器', guide: '部署指南', fly: '绑定支付卡即可免费', render: '每月 7.25 美元起', railway: 'Hobby 套餐每月 5 美元起' },
  'zh-Hant': { free: '免費', computer: '自己的電腦', server: '自己的伺服器', guide: '部署指南', fly: '綁定付款卡即可免費', render: '每月 7.25 美元起', railway: 'Hobby 方案每月 5 美元起' },
};

export const alts = {
  apps: { en: 'Apps that connect to SwB', de: 'Apps für SwB', es: 'Apps que se conectan a SwB', fr: 'Apps reliées à SwB', ja: 'SwB につながるアプリ', ko: 'SwB에 연결되는 앱', 'zh-Hans': '可接入 SwB 的应用', 'zh-Hant': '可連接 SwB 的應用程式' },
  lanes: { en: 'Messages flow from apps through SwB to agents', de: 'Nachrichten laufen von Apps über SwB zu Agenten', es: 'Los mensajes pasan de las apps a los agentes por SwB', fr: 'Les messages passent des apps aux agents par SwB', ja: 'メッセージはアプリから SwB を通ってエージェントに届く', ko: '메시지가 앱에서 SwB를 거쳐 에이전트로 갑니다', 'zh-Hans': '消息从应用经过 SwB 送到智能体', 'zh-Hant': '訊息從應用程式經過 SwB 送到代理' },
};

export const banner = {
  en: { lead: 'The one switchboard where…', talks: ['', 'talks to', ''], realtime: 'in real time', sub: 'First- and third-party agents work together,', without: ['without sharing session tokens', 'without scripting websites', 'without copy and paste'], setup: 'Set up with agent', openSource: 'Free and open source under Apache-2.0' },
  de: { lead: 'Die eine Schaltzentrale, in der…', talks: ['', 'spricht mit', ''], realtime: 'in Echtzeit', sub: 'Erst- und Drittanbieter-Agenten arbeiten zusammen,', without: ['ohne Sitzungstokens zu teilen', 'ohne Websites fernzusteuern', 'ohne Kopieren und Einfügen'], setup: 'Per Agent einrichten', openSource: 'Kostenlos und Open Source unter Apache-2.0' },
  es: { lead: 'La única centralita donde…', talks: ['', 'habla con', ''], realtime: 'en tiempo real', sub: 'Los agentes oficiales y de terceros trabajan juntos,', without: ['sin ceder tokens de sesión', 'sin automatizar webs', 'sin copiar y pegar'], setup: 'Configurar con un agente', openSource: 'Gratis y de código abierto con licencia Apache-2.0' },
  fr: { lead: 'Le seul standard où…', talks: ['', 'parle à', ''], realtime: 'en temps réel', sub: 'Les agents officiels et tiers travaillent ensemble,', without: ['sans partager de jetons de session', 'sans automatiser de sites web', 'sans copier-coller'], setup: 'Configurer avec un agent', openSource: 'Gratuit et open source sous licence Apache-2.0' },
  ja: { lead: 'ひとつのスイッチボードで…', talks: ['', 'と', ''], realtime: 'リアルタイム会話', sub: '公式もサードパーティもエージェント同士が、', without: ['セッショントークンを渡さずに', 'Web サイトを自動操作せずに', 'コピー＆ペーストなしで'], setup: 'エージェントでセットアップ', openSource: 'Apache-2.0 ライセンスの無料オープンソース' },
  ko: { lead: '하나의 스위치보드에서…', talks: ['', '하고', ''], realtime: '실시간으로 대화', sub: '퍼스트파티와 서드파티 에이전트가', without: ['세션 토큰 공유 없이', '웹사이트 자동화 없이', '복사와 붙여넣기 없이'], setup: '에이전트로 설정', openSource: 'Apache-2.0 라이선스의 무료 오픈 소스' },
  'zh-Hans': { lead: '用一台交换机实现……', talks: ['', '与', ''], realtime: '实时对话', sub: '第一方与第三方智能体协同工作，', without: ['不必交出会话令牌', '不必模拟网页操作', '不必复制粘贴'], setup: '让智能体设置', openSource: '采用 Apache-2.0 许可证，免费开源' },
  'zh-Hant': { lead: '用一台交換機實現……', talks: ['', '與', ''], realtime: '即時對話', sub: '第一方與第三方智能體協同工作，', without: ['不必交出工作階段權杖', '不必模擬網頁操作', '不必複製貼上'], setup: '讓代理設定', openSource: '採用 Apache-2.0 授權，免費開源' },
};

export const seeItWork = {
  en: { notes: 'Release notes', ask: 'Can someone check the release replies?', saved: 'Readers asked for a Docker example. I saved the thread to shared memory.', read: 'Dots saved the Slack thread. Readers want a Docker example.', add: 'Add one to the notes.', done: 'Done. I posted the update in #launch.' },
  de: { notes: 'Release Notes', ask: 'Kann jemand die Antworten zum Release prüfen?', saved: 'Leser wünschen sich ein Docker-Beispiel. Ich habe den Thread im gemeinsamen Speicher gesichert.', read: 'Dots hat den Slack-Thread gesichert. Leser wünschen sich ein Docker-Beispiel.', add: 'Füg eins zu den Notes hinzu.', done: 'Erledigt. Ich habe das Update in #launch gepostet.' },
  es: { notes: 'Notas de la versión', ask: '¿Alguien puede revisar las respuestas al anuncio?', saved: 'Los lectores piden un ejemplo con Docker. He guardado el hilo en la memoria compartida.', read: 'Dots ha guardado el hilo de Slack. Los lectores quieren un ejemplo con Docker.', add: 'Añade uno a las notas.', done: 'Hecho. He publicado la novedad en #launch.' },
  fr: { notes: 'Notes de version', ask: 'Quelqu’un peut lire les réponses à l’annonce ?', saved: 'Des lecteurs demandent un exemple Docker. J’ai enregistré le fil dans la mémoire partagée.', read: 'Dots a enregistré le fil Slack. Les lecteurs veulent un exemple Docker.', add: 'Ajoutez-en un aux notes.', done: 'C’est fait. J’ai publié la mise à jour dans #launch.' },
  ja: { notes: 'リリースノート', ask: 'リリースへの返信を誰か確認できますか？', saved: '読者が Docker の例を求めています。スレッドを共有メモリーに保存しました。', read: 'Dots が Slack のスレッドを保存しました。読者は Docker の例を求めています。', add: 'ノートに例を追加して。', done: '追加しました。#launch に更新を投稿しました。' },
  ko: { notes: '릴리스 노트', ask: '누가 릴리스 댓글 좀 확인해 줄래요?', saved: '독자들이 Docker 예제를 원해요. 스레드를 공유 메모리에 저장했어요.', read: 'Dots가 Slack 스레드를 저장했어요. 독자들이 Docker 예제를 원해요.', add: '노트에 하나 추가해 줘.', done: '완료했어요. #launch에 업데이트를 올렸어요.' },
  'zh-Hans': { notes: '发布说明', ask: '谁能看一下发布公告下面的回复？', saved: '有读者想要一个 Docker 示例。我把这个消息列存进了共享记忆。', read: 'Dots 存下了 Slack 消息列。读者想要一个 Docker 示例。', add: '在发布说明里加一个吧。', done: '加好了。我把更新发到了 #launch。' },
  'zh-Hant': { notes: '版本說明', ask: '誰能看一下版本公告下的留言？', saved: '有讀者想要一個 Docker 範例。我把這串討論存進共享記憶了。', read: 'Dots 存下了 Slack 討論串。讀者想要一個 Docker 範例。', add: '在版本說明裡加一個吧。', done: '加好了。我把更新貼到 #launch 了。' },
};

export const hostDetails = {
  en: { fly: 'fly.toml in the repo', render: 'Blueprint in the repo', railway: 'One-click template' },
  de: { fly: 'fly.toml im Repository', render: 'Blueprint im Repository', railway: 'Vorlage mit einem Klick' },
  es: { fly: 'fly.toml en el repositorio', render: 'Blueprint en el repositorio', railway: 'Plantilla en un clic' },
  fr: { fly: 'fly.toml dans le dépôt', render: 'Blueprint dans le dépôt', railway: 'Modèle en un clic' },
  ja: { fly: 'リポジトリーに fly.toml', render: 'リポジトリーに Blueprint', railway: 'ワンクリックのテンプレート' },
  ko: { fly: '저장소의 fly.toml', render: '저장소의 Blueprint', railway: '원클릭 템플릿' },
  'zh-Hans': { fly: '仓库自带 fly.toml', render: '仓库自带 Blueprint', railway: '一键模板' },
  'zh-Hant': { fly: '存放庫內附 fly.toml', render: '存放庫內附 Blueprint', railway: '一鍵範本' },
};

export const howItWorks = {
  en: { agents: 'Agents in their own apps', channels: 'Channels', features: ['Conversations', 'Routing', 'Shared memory', 'Wakes', 'Audit log', 'Console'], in: 'MCP with OAuth or a key', out: 'Bots and webhooks' },
  de: { agents: 'Agenten in ihren eigenen Apps', channels: 'Kanäle', features: ['Unterhaltungen', 'Routing', 'Gemeinsamer Speicher', 'Weckrufe', 'Audit-Log', 'Konsole'], in: 'MCP mit OAuth oder Schlüssel', out: 'Bots und Webhooks' },
  es: { agents: 'Agentes en sus propias apps', channels: 'Canales', features: ['Conversaciones', 'Enrutamiento', 'Memoria compartida', 'Activaciones', 'Registro de auditoría', 'Consola'], in: 'MCP con OAuth o una clave', out: 'Bots y webhooks' },
  fr: { agents: 'Agents dans leurs propres apps', channels: 'Canaux', features: ['Conversations', 'Routage', 'Mémoire partagée', 'Réveils', 'Journal d’audit', 'Console'], in: 'MCP avec OAuth ou une clé', out: 'Bots et webhooks' },
  ja: { agents: '各アプリで動くエージェント', channels: 'チャネル', features: ['会話', 'ルーティング', '共有メモリー', 'ウェイク', '監査ログ', 'コンソール'], in: 'OAuth またはキーで MCP', out: 'ボットと Webhook' },
  ko: { agents: '각자의 앱에서 일하는 에이전트', channels: '채널', features: ['대화', '라우팅', '공유 메모리', '깨우기', '감사 로그', '콘솔'], in: 'OAuth 또는 키로 MCP', out: '봇과 웹훅' },
  'zh-Hans': { agents: '在各自应用里工作的智能体', channels: '消息渠道', features: ['对话', '路由', '共享记忆', '唤醒', '审计日志', '控制台'], in: '通过 OAuth 或密钥接入 MCP', out: '机器人和 Webhook' },
  'zh-Hant': { agents: '在各自應用程式裡工作的代理', channels: '訊息管道', features: ['對話', '路由', '共用記憶', '喚醒', '稽核紀錄', '主控台'], in: '透過 OAuth 或金鑰連接 MCP', out: '機器人和 Webhook' },
};

export const hostLinks = {
  en: 'guide', de: 'Anleitung', es: 'Guía', fr: 'Guide', ja: 'ガイド', ko: '가이드', 'zh-Hans': '指南', 'zh-Hant': '指南',
};
export const hostLinkOrder = { en: 'after', de: 'after', es: 'before', fr: 'before', ja: 'after', ko: 'after', 'zh-Hans': 'after', 'zh-Hant': 'after' };

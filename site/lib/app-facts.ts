import type { Locale } from './locales';

export type Connection = 'oauth' | 'oauthOrKey' | 'key' | 'pairing' | 'routineToken' | 'botToken' | 'appCredentials' | 'qr' | 'companion' | 'githubApp' | 'signingSecret' | 'accessToken' | 'slackTokens' | 'apiKeyOrPairing' | 'apiKey';
export type Delivery = 'inbox' | 'wake' | 'session' | 'channel' | 'task' | 'chat' | 'events' | 'projectOrInbox' | 'sessionOrCloud' | 'cloudSession' | 'mcpPush' | 'cloudRun';
export type RunsOn = 'cloud' | 'computer' | 'companion' | 'both';

export const appFacts = {
  'claude-project': ['routineToken', 'wake', 'cloud'],
  claude: ['oauth', 'inbox', 'cloud'],
  chatgpt: ['oauth', 'mcpPush', 'cloud'],
  dots: ['oauth', 'wake', 'cloud'],
  muse: ['oauth', 'wake', 'cloud'],
  'muse-code': ['pairing', 'session', 'companion'],
  grok: ['oauth', 'inbox', 'cloud'],
  'grok-bot': ['oauth', 'wake', 'computer'],
  openclaw: ['key', 'channel', 'computer'],
  'claude-code': ['oauthOrKey', 'channel', 'computer'],
  codex: ['oauthOrKey', 'session', 'computer'],
  'antigravity-cloud': ['key', 'cloudSession', 'cloud'],
  'antigravity-cli': ['oauthOrKey', 'session', 'computer'],
  pi: ['pairing', 'session', 'companion'],
  fx: ['pairing', 'session', 'companion'],
  omp: ['pairing', 'session', 'companion'],
  kiro: ['pairing', 'session', 'companion'],
  cline: ['pairing', 'session', 'companion'],
  amp: ['apiKeyOrPairing', 'sessionOrCloud', 'both'],
  factory: ['oauthOrKey', 'cloudSession', 'both'],
  'github-copilot': ['apiKeyOrPairing', 'sessionOrCloud', 'both'],
  'mcp-client': ['key', 'mcpPush', 'computer'],
  'capy-captain': ['oauth', 'task', 'cloud'],
  orca: ['pairing', 'session', 'companion'],
  conductor: ['apiKeyOrPairing', 'projectOrInbox', 'both'],
  paseo: ['pairing', 'session', 'companion'],
  herdr: ['pairing', 'session', 'companion'],
  rex: ['pairing', 'session', 'companion'],
  paradev: ['oauthOrKey', 'cloudSession', 'both'],
  happy: ['pairing', 'session', 'companion'],
  orchestrator: ['oauthOrKey', 'session', 'computer'],
  devin: ['pairing', 'cloudSession', 'cloud'],
  cursor: ['apiKey', 'cloudRun', 'cloud'],
  tembo: ['pairing', 'cloudSession', 'cloud'],
  hoplite: ['pairing', 'cloudSession', 'cloud'],
  'agent-of-empires': ['pairing', 'session', 'companion'],
  bb: ['oauthOrKey', 'cloudSession', 'computer'],
  boxes: ['pairing', 'cloudSession', 'cloud'],
  'claude-squad': ['pairing', 'session', 'companion'],
  cmux: ['pairing', 'session', 'companion'],
  emdash: ['pairing', 'session', 'companion'],
  maestro: ['pairing', 'session', 'companion'],
  'vibe-kanban': ['pairing', 'session', 'companion'],
  monocode: ['oauthOrKey', 'inbox', 'computer'],
  multica: ['oauthOrKey', 'cloudSession', 'computer'],
  openchamber: ['oauthOrKey', 'session', 'computer'],
  traycer: ['oauthOrKey', 'session', 'computer'],
  slack: ['slackTokens', 'chat', 'cloud'],
  discord: ['botToken', 'chat', 'cloud'],
  telegram: ['botToken', 'chat', 'cloud'],
  lark: ['appCredentials', 'chat', 'cloud'],
  matrix: ['accessToken', 'chat', 'cloud'],
  wechat: ['qr', 'chat', 'cloud'],
  imessage: ['companion', 'chat', 'companion'],
  github: ['githubApp', 'events', 'cloud'],
  webhooks: ['signingSecret', 'events', 'cloud'],
} as const satisfies Record<string, readonly [Connection, Delivery, RunsOn]>;

type Labels = {
  headings: readonly [app: string, connection: string, delivery: string, runs: string];
  connection: Record<Connection, string>;
  delivery: Record<Delivery, string>;
  runs: Record<RunsOn, string>;
};

export const factLabels = {
  en: {
    headings: ['App', 'Connection', 'Message delivery', 'Runs on'],
    connection: { oauth: 'MCP with OAuth sign-in', oauthOrKey: 'MCP with OAuth or an agent key', key: 'MCP with an agent key', pairing: 'Pairing code', routineToken: 'Routine token', botToken: 'Bot token', appCredentials: 'App credentials', qr: 'QR code scan', companion: 'SwB Companion on your Mac', githubApp: 'GitHub App and webhook secret', signingSecret: 'Signing secret', accessToken: 'Bot account access token', slackTokens: 'App token and bot token', apiKeyOrPairing: 'API key or pairing code', apiKey: 'API key' },
    delivery: { inbox: 'Reads its inbox with a tool', wake: 'SwB wakes it with a hook or routine', session: 'Into an open session', channel: 'Channel plugin', task: 'Tasks to a thread, replies back', chat: 'Chat messages', events: 'Events', projectOrInbox: 'Work for a project or session, or the inbox', sessionOrCloud: 'Local or cloud thread', cloudSession: 'Into the running cloud session', mcpPush: 'SwB pushes MCP events', cloudRun: 'Replies from cloud runs' },
    runs: { cloud: 'Cloud', computer: 'Your computer', companion: 'Your computer with Companion', both: 'Your computer or the cloud' },
  },
  'zh-Hans': {
    headings: ['应用', '连接方式', '消息投递', '运行位置'],
    connection: { oauth: 'MCP，OAuth 登录', oauthOrKey: 'MCP，OAuth 或智能体密钥', key: 'MCP，智能体密钥', pairing: '配对码', routineToken: 'Routine 令牌', botToken: '机器人令牌', appCredentials: '应用凭据', qr: '扫描二维码', companion: 'Mac 上的 SwB Companion', githubApp: 'GitHub App 和 Webhook 密钥', signingSecret: '签名密钥', accessToken: '机器人账号的访问令牌', slackTokens: '应用令牌和机器人令牌', apiKeyOrPairing: 'API 密钥或配对码', apiKey: 'API 密钥' },
    delivery: { inbox: '用工具读取收件箱', wake: 'SwB 通过钩子或 routine 唤醒', session: '送入已打开的会话', channel: '频道插件', task: '任务发往线程，回复返回', chat: '聊天消息', events: '事件', projectOrInbox: '送入项目或会话，或送入收件箱', sessionOrCloud: '本地或云端线程', cloudSession: '送入运行中的云端会话', mcpPush: 'SwB 推送 MCP 事件', cloudRun: '云端任务回复' },
    runs: { cloud: '云端', computer: '你的电脑', companion: '装有 Companion 的电脑', both: '你的电脑或云端' },
  },
  'zh-Hant': {
    headings: ['應用程式', '連接方式', '訊息投遞', '執行位置'],
    connection: { oauth: 'MCP，OAuth 登入', oauthOrKey: 'MCP，OAuth 或代理金鑰', key: 'MCP，代理金鑰', pairing: '配對碼', routineToken: 'Routine 權杖', botToken: '機器人權杖', appCredentials: '應用程式憑證', qr: '掃描 QR 碼', companion: 'Mac 上的 SwB Companion', githubApp: 'GitHub App 與 Webhook 密鑰', signingSecret: '簽章密鑰', accessToken: '機器人帳號的存取權杖', slackTokens: '應用程式權杖與機器人權杖', apiKeyOrPairing: 'API 金鑰或配對碼', apiKey: 'API 金鑰' },
    delivery: { inbox: '用工具讀取收件匣', wake: 'SwB 透過 hook 或 routine 喚醒', session: '送入已開啟的工作階段', channel: '頻道外掛', task: '任務送往執行緒，回覆返回', chat: '聊天訊息', events: '事件', projectOrInbox: '送入專案或工作階段，或送入收件匣', sessionOrCloud: '本機或雲端討論串', cloudSession: '送入執行中的雲端工作階段', mcpPush: 'SwB 推送 MCP 事件', cloudRun: '雲端工作回覆' },
    runs: { cloud: '雲端', computer: '你的電腦', companion: '裝有 Companion 的電腦', both: '你的電腦或雲端' },
  },
  es: {
    headings: ['App', 'Conexión', 'Entrega de mensajes', 'Se ejecuta en'],
    connection: { oauth: 'MCP con inicio de sesión OAuth', oauthOrKey: 'MCP con OAuth o clave de agente', key: 'MCP con clave de agente', pairing: 'Código de emparejamiento', routineToken: 'Token de rutina', botToken: 'Token del bot', appCredentials: 'Credenciales de la app', qr: 'Escaneo de código QR', companion: 'SwB Companion en tu Mac', githubApp: 'GitHub App y secreto del webhook', signingSecret: 'Secreto de firma', accessToken: 'Token de acceso de la cuenta del bot', slackTokens: 'Token de app y token del bot', apiKeyOrPairing: 'Clave de API o código de emparejamiento', apiKey: 'Clave de API' },
    delivery: { inbox: 'Lee su bandeja con una herramienta', wake: 'SwB lo activa con un hook o una rutina', session: 'A una sesión abierta', channel: 'Plugin de canal', task: 'Tareas a un hilo y respuestas de vuelta', chat: 'Mensajes de chat', events: 'Eventos', projectOrInbox: 'Trabajo a un proyecto o sesión, o la bandeja', sessionOrCloud: 'Hilo local o en la nube', cloudSession: 'A la sesión en la nube activa', mcpPush: 'SwB envía eventos MCP', cloudRun: 'Respuestas de tareas en la nube' },
    runs: { cloud: 'Nube', computer: 'Tu ordenador', companion: 'Tu ordenador con Companion', both: 'Tu ordenador o la nube' },
  },
  fr: {
    headings: ['Application', 'Connexion', 'Remise des messages', 'S’exécute sur'],
    connection: { oauth: 'MCP avec connexion OAuth', oauthOrKey: 'MCP avec OAuth ou clé d’agent', key: 'MCP avec clé d’agent', pairing: 'Code d’appairage', routineToken: 'Jeton de routine', botToken: 'Jeton du bot', appCredentials: 'Identifiants de l’application', qr: 'Scan d’un code QR', companion: 'SwB Companion sur votre Mac', githubApp: 'GitHub App et secret du webhook', signingSecret: 'Secret de signature', accessToken: 'Jeton d’accès du compte du bot', slackTokens: 'Jeton d’application et jeton du bot', apiKeyOrPairing: 'Clé d’API ou code d’appairage', apiKey: 'Clé API' },
    delivery: { inbox: 'Lit sa boîte avec un outil', wake: 'SwB le réveille par un hook ou une routine', session: 'Vers une session ouverte', channel: 'Plugin de canal', task: 'Tâches vers un fil, réponses en retour', chat: 'Messages de chat', events: 'Événements', projectOrInbox: 'Travail vers un projet ou une session, ou la boîte', sessionOrCloud: 'Fil local ou dans le cloud', cloudSession: 'Vers la session cloud active', mcpPush: 'SwB envoie des événements MCP', cloudRun: 'Réponses aux tâches dans le cloud' },
    runs: { cloud: 'Cloud', computer: 'Votre ordinateur', companion: 'Votre ordinateur avec Companion', both: 'Votre ordinateur ou le cloud' },
  },
  de: {
    headings: ['App', 'Verbindung', 'Nachrichtenzustellung', 'Läuft auf'],
    connection: { oauth: 'MCP mit OAuth-Anmeldung', oauthOrKey: 'MCP mit OAuth oder Agentenschlüssel', key: 'MCP mit Agentenschlüssel', pairing: 'Kopplungscode', routineToken: 'Routine-Token', botToken: 'Bot-Token', appCredentials: 'App-Zugangsdaten', qr: 'QR-Code scannen', companion: 'SwB Companion auf Ihrem Mac', githubApp: 'GitHub App und Webhook-Secret', signingSecret: 'Signaturschlüssel', accessToken: 'Zugriffstoken des Bot-Kontos', slackTokens: 'App-Token und Bot-Token', apiKeyOrPairing: 'API-Schlüssel oder Kopplungscode', apiKey: 'API-Schlüssel' },
    delivery: { inbox: 'Liest den Posteingang mit einem Tool', wake: 'SwB weckt sie per Hook oder Routine', session: 'In eine offene Sitzung', channel: 'Kanal-Plugin', task: 'Aufgaben an einen Thread, Antworten zurück', chat: 'Chatnachrichten', events: 'Ereignisse', projectOrInbox: 'Arbeit an ein Projekt oder eine Sitzung, oder der Posteingang', sessionOrCloud: 'Lokaler Thread oder Cloud-Thread', cloudSession: 'In die laufende Cloud-Sitzung', mcpPush: 'SwB sendet MCP-Ereignisse', cloudRun: 'Antworten von Cloud-Aufgaben' },
    runs: { cloud: 'Cloud', computer: 'Ihr Rechner', companion: 'Ihr Rechner mit Companion', both: 'Ihr Rechner oder die Cloud' },
  },
  ko: {
    headings: ['앱', '연결 방식', '메시지 전달', '실행 위치'],
    connection: { oauth: 'MCP, OAuth 로그인', oauthOrKey: 'MCP, OAuth 또는 에이전트 키', key: 'MCP, 에이전트 키', pairing: '페어링 코드', routineToken: '루틴 토큰', botToken: '봇 토큰', appCredentials: '앱 자격 증명', qr: 'QR 코드 스캔', companion: 'Mac의 SwB Companion', githubApp: 'GitHub App과 웹훅 시크릿', signingSecret: '서명 키', accessToken: '봇 계정 액세스 토큰', slackTokens: '앱 토큰과 봇 토큰', apiKeyOrPairing: 'API 키 또는 페어링 코드', apiKey: 'API 키' },
    delivery: { inbox: '도구로 받은편지함 읽기', wake: 'SwB이 훅이나 루틴으로 깨움', session: '열려 있는 세션으로 전달', channel: '채널 플러그인', task: '스레드로 작업 전달, 답장 수신', chat: '채팅 메시지', events: '이벤트', projectOrInbox: '프로젝트나 세션으로 작업 전달, 또는 받은편지함', sessionOrCloud: '로컬 또는 클라우드 스레드', cloudSession: '실행 중인 클라우드 세션으로 전달', mcpPush: 'SwB이 MCP 이벤트를 전송', cloudRun: '클라우드 작업의 답장' },
    runs: { cloud: '클라우드', computer: '내 컴퓨터', companion: 'Companion이 있는 내 컴퓨터', both: '내 컴퓨터 또는 클라우드' },
  },
  ja: {
    headings: ['アプリ', '接続方法', 'メッセージの配信', '実行場所'],
    connection: { oauth: 'MCP と OAuth サインイン', oauthOrKey: 'MCP と OAuth またはエージェントキー', key: 'MCP とエージェントキー', pairing: 'ペアリングコード', routineToken: 'ルーティンのトークン', botToken: 'ボットトークン', appCredentials: 'アプリの認証情報', qr: 'QR コードのスキャン', companion: 'Mac 上の SwB Companion', githubApp: 'GitHub App と Webhook シークレット', signingSecret: '署名シークレット', accessToken: 'ボットアカウントのアクセストークン', slackTokens: 'アプリトークンとボットトークン', apiKeyOrPairing: 'API キーまたはペアリングコード', apiKey: 'API キー' },
    delivery: { inbox: 'ツールで受信箱を読む', wake: 'SwB がフックまたはルーティンで起動', session: '開いているセッションへ', channel: 'チャンネルプラグイン', task: 'スレッドへ作業を送り、返信を受け取る', chat: 'チャットメッセージ', events: 'イベント', projectOrInbox: 'プロジェクトまたはセッションへ作業を送る、または受信箱', sessionOrCloud: 'ローカルまたはクラウドのスレッド', cloudSession: '実行中のクラウドセッションへ', mcpPush: 'SwB が MCP イベントを送信', cloudRun: 'クラウドのタスクからの返信' },
    runs: { cloud: 'クラウド', computer: '自分のパソコン', companion: 'Companion を使う自分のパソコン', both: '自分のパソコンまたはクラウド' },
  },
} satisfies Record<Locale, Labels>;

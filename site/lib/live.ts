export const heroApps = [
  { kind: 'slack', label: 'Slack' },
  { kind: 'claude', label: 'Claude' },
  { kind: 'capy', label: 'Capy Captains' },
  { kind: 'dots', label: 'ChatGPT dots' },
  { kind: 'discord', label: 'Discord' },
  { kind: 'chatgpt', label: 'ChatGPT' },
  { kind: 'codex', label: 'Codex' },
  { kind: 'github', label: 'GitHub' },
  { kind: 'gemini', label: 'Gemini CLI' },
  { kind: 'claude-code', label: 'Claude Code' },
  { kind: 'grok', label: 'Grok' },
  { kind: 'telegram', label: 'Telegram' },
  { kind: 'grok-bot', label: 'Grok Bot' },
  { kind: 'muse', label: 'Muse' },
  { kind: 'claude-project', label: 'Claude Projects' },
  { kind: 'amp', label: 'Amp' },
  { kind: 'orca', label: 'Orca' },
  { kind: 'paseo', label: 'Paseo' },
  { kind: 'conductor', label: 'Conductor' },
  { kind: 'openclaw', label: 'OpenClaw' },
  { kind: 'wechat', label: 'WeChat ClawBot' },
  { kind: 'webhook', label: 'Webhooks' },
] as const;

export type HeroApp = typeof heroApps[number]['kind'];
export type HeroPair = { a: HeroApp; b: HeroApp; n: number };
type Pair = [number, number];

export const HERO_INITIAL: HeroPair = { a: 'claude', b: 'chatgpt', n: 1 };
export const PAIR_CYCLE_MS = 3200;
export const PAIR_RELEASE_MS = 280;
export const PAIR_ACTIVE_MS = PAIR_CYCLE_MS - PAIR_RELEASE_MS;
export const PAIR_MARK_MS = 220;
export const PAIR_DRAW_MS = 420;
export const PAIR_LEG_MS = 600;
export const PAIR_PULSE_MS = 120;
export const PAIR_IDLE_MS = 8000;
export const LINE_CYCLE_MS = 2400;
export const LINE_SLIDE_MS = 240;
export const PAIRS_PER_ROUND = heroApps.length / 2;
export const heroNames = Object.fromEntries(heroApps.map(({ kind, label }) => [kind, label])) as Record<HeroApp, string>;

function arrange(pool: number[], recent: Pair[]): Pair[] | undefined {
  if (!pool.length) return [];
  const avoid = recent.flat();
  const i = pool.findIndex((app) => !avoid.includes(app));
  if (i < 0) return;
  const a = pool[i];
  for (let j = 0; j < pool.length; j++) {
    const b = pool[j];
    const distance = Math.abs(a - b);
    if (distance <= 1 || distance === heroApps.length - 1 || avoid.includes(b)) continue;
    const next = arrange(pool.filter((_, k) => k !== i && k !== j), [...recent.slice(-2), [a, b]]);
    if (next) return [[a, b], ...next];
  }
}

export function createHeroSequence(random = Math.random, initial?: HeroPair) {
  let round: Pair[] = [];
  const recent: Pair[] = [];
  let n = 0;
  return (): HeroPair => {
    if (!round.length) {
      const pool = heroApps.map((_, i) => i);
      for (let i = pool.length - 1; i > 0; i--) {
        const j = Math.floor(random() * (i + 1));
        [pool[i], pool[j]] = [pool[j], pool[i]];
      }
      const first: Pair | undefined = initial && n === 0
        ? [heroApps.findIndex(({ kind }) => kind === initial.a), heroApps.findIndex(({ kind }) => kind === initial.b)]
        : undefined;
      const pairs = first ? arrange(pool.filter((app) => !first.includes(app)), [first]) : arrange(pool, recent);
      if (!pairs) throw new Error('Could not arrange the hero apps');
      round = first ? [first, ...pairs] : pairs;
    }
    const [a, b] = round.shift()!;
    recent.push([a, b]);
    if (recent.length > 3) recent.shift();
    return { a: heroApps[a].kind, b: heroApps[b].kind, n: ++n };
  };
}

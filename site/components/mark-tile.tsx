import type { CSSProperties } from 'react';
import { Webhook } from 'lucide-react';
import wechat from '../../web/src/assets/wechat.svg';
import lark from '../../web/src/assets/lark.svg';
import tones from '@/lib/mark-tones.json';
import margins from '@/lib/mark-margins.json';

export type AppMark =
  | 'herdr' | 'rex' | 'conductor' | 'orca' | 'paseo' | 'amp' | 'factory' | 'paradev' | 'happy' | 'orchestrator' | 'devin'
  | 'tembo' | 'hoplite' | 'agent-of-empires' | 'bb' | 'boxes' | 'claude-squad' | 'cmux' | 'emdash' | 'maestro' | 'monocode'
  | 'multica' | 'openchamber' | 'traycer' | 'vibe-kanban' | 'cursor';

export type MarkKind =
  | 'claude' | 'claude-code' | 'chatgpt' | 'dots' | 'codex' | 'antigravity' | 'grok' | 'grok-bot' | 'muse' | 'swb' | 'capy'
  | 'openclaw' | 'slack' | 'discord' | 'telegram' | 'lark' | 'matrix' | 'wechat' | 'imessage' | 'github' | 'webhook'
  | AppMark;

const avatar: Partial<Record<MarkKind, string>> = {
  claude: '/avatars/claude.png',
  'claude-code': '/avatars/claude-code.png',
  chatgpt: '/avatars/chatgpt.png',
  dots: '/avatars/dots.png',
  codex: '/avatars/codex.png',
  antigravity: '/avatars/antigravity.png',
  grok: '/avatars/grok.png',
  'grok-bot': '/avatars/grok-bot.png',
  muse: '/avatars/muse.png',
  openclaw: '/avatars/openclaw.png',
  swb: '/avatars/swb.png',
  capy: '/marks/captain.webp',
  herdr: '/avatars/herdr.png',
  rex: '/avatars/rex.png',
  conductor: '/avatars/conductor.png',
  orca: '/avatars/orca.png',
  paseo: '/avatars/paseo.png',
  amp: '/avatars/amp.png',
  telegram: '/avatars/telegram.png',
  imessage: '/avatars/imessage.png',
  github: '/avatars/github.png',
  factory: '/avatars/factory.png',
  paradev: '/avatars/paradev.png',
  happy: '/avatars/happy.png',
  orchestrator: '/avatars/orchestrator.png',
  devin: '/avatars/devin.png',
  cursor: '/avatars/cursor.png',
  tembo: '/avatars/tembo.png',
  hoplite: '/avatars/hoplite.png',
  'agent-of-empires': '/avatars/agent-of-empires.png',
  bb: '/avatars/bb.png',
  boxes: '/avatars/boxes.png',
  'claude-squad': '/avatars/claude-squad.png',
  cmux: '/avatars/cmux.png',
  emdash: '/avatars/emdash.png',
  maestro: '/avatars/maestro.png',
  'vibe-kanban': '/avatars/vibe-kanban.png',
  monocode: '/avatars/monocode.png',
  multica: '/avatars/multica.png',
  openchamber: '/avatars/openchamber.png',
  traycer: '/avatars/traycer.png',
};
const platform: Partial<Record<MarkKind, [string, string]>> = {
  slack: ['/marks/slack.svg', 'var(--logo-slack)'],
  matrix: ['/marks/matrix.svg', 'var(--foreground)'],
};
const platformColor: Partial<Record<MarkKind, string>> = {
  discord: '/marks/discord.svg',
  wechat: wechat.src,
  lark: lark.src,
};

export function glyphSize(kind: string): CSSProperties {
  const scale = (margins.platform.scale as Record<string, number>)[kind] ?? margins.platform.default;
  return { width: `${scale * 100}%`, height: `${scale * 100}%` };
}

export function markTone(key: string) {
  const { tone } = (tones as Record<string, { tone: string }>)[key] ?? {};
  return tone === 'dark' || tone === 'light' ? tone : undefined;
}

export function MarkTile({ kind, className = '', style }: { kind: MarkKind; className?: string; style?: CSSProperties }) {
  const face = avatar[kind];
  if (face) {
    return (
      <span className={`swb-mark-tile swb-mark-avatar mark-halo ${className}`} data-tone={markTone(face.slice(1))} style={style} aria-hidden="true">
        <img src={face} alt="" />
      </span>
    );
  }
  const masked = platform[kind];
  return (
    <span className={`swb-mark-tile ${className}`} style={style} aria-hidden="true">
      {masked
        ? <span className="swb-mark-glyph" style={{ ...glyphSize(kind), backgroundColor: masked[1], maskImage: `url("${masked[0]}")`, WebkitMaskImage: `url("${masked[0]}")` }} />
        : kind === 'webhook' ? <Webhook className="swb-mark-glyph" style={glyphSize(kind)} /> : <img className="swb-mark-glyph" style={glyphSize(kind)} src={platformColor[kind]} alt="" />}
    </span>
  );
}

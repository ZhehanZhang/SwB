import type { CSSProperties } from 'react';
import { Webhook } from 'lucide-react';
import wechat from '../../web/src/assets/wechat.svg';

export type MarkKind =
  | 'claude' | 'claude-code' | 'chatgpt' | 'dots' | 'codex' | 'gemini' | 'grok' | 'grok-bot' | 'muse' | 'swb' | 'capy'
  | 'openclaw' | 'slack' | 'discord' | 'telegram' | 'wechat' | 'github' | 'webhook';

type TileKind = MarkKind | 'claude-project' | 'amp' | 'orca' | 'paseo' | 'conductor' | 'herdr' | 'rex';

const avatar: Partial<Record<TileKind, string>> = {
  claude: '/avatars/claude.png',
  'claude-project': '/avatars/claude.png',
  'claude-code': '/avatars/claude-code.png',
  chatgpt: '/avatars/chatgpt.png',
  dots: '/avatars/dots.png',
  codex: '/avatars/codex.png',
  gemini: '/avatars/gemini.png',
  grok: '/avatars/grok.png',
  'grok-bot': '/avatars/grok-bot.png',
  muse: '/avatars/muse.png',
  openclaw: '/avatars/openclaw.png',
  swb: '/avatars/swb.png',
  capy: '/marks/captain.webp',
  amp: '/avatars/amp.png',
  orca: '/avatars/orca.png',
  paseo: '/avatars/paseo.png',
  conductor: '/avatars/conductor.png',
  herdr: '/avatars/herdr.png',
  rex: '/avatars/rex.png',
};
const platform: Partial<Record<TileKind, [string, string]>> = {
  slack: ['/marks/slack.svg', 'var(--logo-slack)'],
  github: ['/marks/github.svg', 'var(--foreground)'],
};
const platformColor: Partial<Record<TileKind, string>> = {
  discord: '/marks/discord.svg',
  telegram: '/marks/telegram.svg',
  wechat: wechat.src,
};

export function MarkTile({ kind, className = '', style }: { kind: TileKind; className?: string; style?: CSSProperties }) {
  const face = avatar[kind];
  if (face) {
    return <span className={`swb-mark-tile swb-mark-avatar ${className}`} style={style} aria-hidden="true"><img src={face} alt="" /></span>;
  }
  const masked = platform[kind];
  return (
    <span className={`swb-mark-tile ${className}`} style={style} aria-hidden="true">
      {masked
        ? <span className="swb-mark-glyph" style={{ backgroundColor: masked[1], maskImage: `url("${masked[0]}")`, WebkitMaskImage: `url("${masked[0]}")` }} />
        : kind === 'webhook' ? <Webhook className="swb-mark-glyph" /> : <img className="swb-mark-glyph" src={platformColor[kind]} alt="" />}
    </span>
  );
}

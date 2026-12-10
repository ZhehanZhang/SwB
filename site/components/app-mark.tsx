import { Terminal } from 'lucide-react';
import { MarkTile, glyphSize, markTone, type MarkKind } from './mark-tile';
import styles from './app-picker.module.css';

const avatars = {
  amp: '/avatars/amp.png',
  pi: '/avatars/pi.png',
  fx: '/avatars/fx.png',
  omp: '/avatars/omp.png',
  kiro: '/avatars/kiro.png',
  cline: '/avatars/cline.png',
  orca: '/avatars/orca.png',
  paseo: '/avatars/paseo.png',
  rex: '/avatars/rex.png',
  conductor: '/avatars/conductor.png',
  herdr: '/avatars/herdr.png',
  paradev: '/avatars/paradev.png',
  happy: '/avatars/happy.png',
  orchestrator: '/avatars/orchestrator.png',
  devin: '/avatars/devin.png',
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
  factory: '/avatars/factory.png',
};
const glyphs = { mcp: Terminal };


export type Mark = MarkKind | keyof typeof avatars | keyof typeof glyphs;

const isAvatar = (mark: Mark): mark is keyof typeof avatars => mark in avatars;

export function ConnectMark({ mark, size }: { mark: Mark; size?: string }) {
  const className = `${styles.mark} rounded-full! ${size ?? ''}`;
  if (isAvatar(mark)) {
    return (
      <span className={`swb-mark-tile swb-mark-avatar mark-halo ${className}`} data-tone={markTone(avatars[mark].slice(1))} aria-hidden="true">
        <img src={avatars[mark]} alt="" />
      </span>
    );
  }
  if (mark === 'mcp') {
    const Glyph = glyphs[mark];
    return (
      <span className={`swb-mark-tile ${className}`} aria-hidden="true">
        <Glyph className="swb-mark-glyph [stroke-width:2.5]" style={glyphSize(mark)} />
      </span>
    );
  }
  return <MarkTile kind={mark} className={className} />;
}

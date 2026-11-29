'use client';

import Link from 'next/link';
import { Terminal } from 'lucide-react';
import capy from '../../src/switchboard/slack/avatars/capy.png';
import type { Locale } from '@/lib/i18n';
import { along, boards, seats, type Layout } from '@/lib/hero-layout';
import { heroApps, type HeroApp } from '@/lib/live';
import { getStartedHref, setup, type SetupMark } from '@/lib/setup';
import { useHeroMotion } from './hero-motion';
import { MarkTile } from './mark-tile';

const front = ['claude', 'chatgpt'] as const satisfies readonly [HeroApp, HeroApp];
const layers: HeroApp[][] = [
  ['slack', 'capy', 'gemini', 'github', 'codex', 'claude-code'],
  ['discord', 'dots', 'openclaw', 'telegram', 'grok', 'muse', 'grok-bot'],
  ['herdr', 'amp', 'conductor', 'orca', 'wechat', 'mcp', 'paseo', 'webhook'],
];
const artifacts = [['discord', .56, 'message'], ['telegram', .6, 'message'], ['grok', .62, 'doc'], ['openclaw', .6, 'check']] as const;
const pct = (value: number, total: number) => `${(value / total) * 100}%`;

export function HeroMark({ kind, className = '' }: { kind: HeroApp; className?: string }) {
  if (kind === 'capy') {
    return <span className={`swb-mark-tile swb-mark-avatar ${className}`} aria-hidden="true"><img src={capy.src} alt="" /></span>;
  }
  if (kind === 'mcp') {
    return <span className={`swb-mark-tile ${className}`} aria-hidden="true"><Terminal className="swb-mark-glyph [stroke-width:2.5]" /></span>;
  }
  return <MarkTile kind={kind} className={className} />;
}

function Board({ layout, className, lang }: { layout: Layout; className: string; lang: Locale }) {
  const { W, H } = boards[layout];
  const { initial } = useHeroMotion();
  const list = seats(layout, front, layers);
  const tone = (kind: HeroApp) => kind === initial.a ? 'a' : kind === initial.b ? 'b' : undefined;
  const label = (kind: HeroApp) => heroApps.find((app) => app.kind === kind)!.label;
  const seat = (kind: HeroApp) => list.find((item) => item.kind === kind)!;
  const pulse = along(layout, seat(initial.a), .5);
  return (
    <div className={`swb-board swb-board-${layout} ${className}`} style={{ aspectRatio: `${W} / ${H}` }}>
      <svg viewBox={`0 0 ${W} ${H}`} className="pointer-events-none absolute inset-0 size-full" aria-hidden="true">
        {[...list].sort((p, q) => Number(!!tone(p.kind)) - Number(!!tone(q.kind))).map(({ kind, x, y, c }) => (
          <path key={kind} className="swb-spoke" data-app={kind} data-tone={tone(kind)}
            d={`M ${W / 2} ${H / 2} C ${c[0]} ${c[1]} ${c[2]} ${c[3]} ${x} ${y}`} vectorEffect="non-scaling-stroke" />
        ))}
      </svg>
      {artifacts.map(([kind, t, look]) => {
        const { x, y } = along(layout, seat(kind), t);
        return <span key={kind} className={`swb-artifact swb-artifact-${look}`} style={{ left: pct(x, W), top: pct(y, H) }} aria-hidden="true" />;
      })}
      <span className="swb-pulse" data-tone="a" style={{ left: pct(pulse.x, W), top: pct(pulse.y, H) }} aria-hidden="true" />
      <img className="swb-hub" src="/avatars/swb.png" alt="" />
      {list.map(({ kind, layer, side, x, y }) => (
        <Link key={kind} href={getStartedHref(lang, kind in setup ? [kind as SetupMark] : [])} prefetch={false}
          className="swb-node" data-layer={layer} data-side={side} data-tone={tone(kind)}
          style={{ left: pct(x, W), top: pct(y, H) }} aria-label={label(kind)}>
          <HeroMark kind={kind} />
          {tone(kind) && <span className="swb-node-name">{label(kind)}</span>}
        </Link>
      ))}
    </div>
  );
}

export function SwitchboardHero({ label, lang }: { label: string; lang: Locale }) {
  return (
    <figure className="swb-hero" aria-label={label}>
      <Board layout="wide" className="hidden sm:block" lang={lang} />
      <Board layout="tall" className="sm:hidden" lang={lang} />
    </figure>
  );
}

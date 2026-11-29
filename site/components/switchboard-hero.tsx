'use client';

import Link from 'next/link';
import type { CSSProperties } from 'react';
import type { Locale } from '@/lib/i18n';
import { heroApps, type HeroApp } from '@/lib/live';
import { getStartedHref, setup, type SetupMark } from '@/lib/setup';
import { useHeroMotion } from './hero-motion';
import { MarkTile } from './mark-tile';

const BEND = .12;
const layouts = {
  wide: { W: 1000, H: 860, r: 360, near: .7 },
  tall: { W: 1000, H: 1000, r: 400, near: .52 },
};
type Layout = keyof typeof layouts;
const artifacts = [[1, 'message'], [4, 'doc'], [8, 'check'], [12, 'message'], [15, 'doc']] as const;
const pct = (value: number, total: number) => `${(value / total) * 100}%`;

function seats(layout: Layout, a: HeroApp, b: HeroApp) {
  const { W, H, r, near } = layouts[layout];
  const at = (degrees: number, reach: number, kind: HeroApp, live: boolean) => {
    const angle = degrees * Math.PI / 180, x = W / 2 + reach * Math.cos(angle), y = H / 2 + reach * Math.sin(angle);
    const dx = x - W / 2, dy = y - H / 2;
    return { kind, live, x, y, qx: W / 2 + dx / 2 - dy * BEND, qy: H / 2 + dy / 2 + dx * BEND };
  };
  const others = heroApps.filter(({ kind }) => kind !== a && kind !== b);
  const step = (504 - 218) / (others.length - 1);
  return [at(200, r * near, a, true), at(160, r * near, b, true), ...others.map(({ kind }, i) => at(218 + step * i, r, kind, false))];
}

function Board({ layout, className, lang }: { layout: Layout; className: string; lang: Locale }) {
  const { W, H } = layouts[layout];
  const { initial } = useHeroMotion();
  const list = seats(layout, initial.a, initial.b);
  const label = (kind: HeroApp) => heroApps.find((app) => app.kind === kind)!.label;
  return (
    <div className={`swb-board swb-board-${layout} ${className}`} style={{ aspectRatio: `${W} / ${H}` }}>
      <svg viewBox={`0 0 ${W} ${H}`} className="pointer-events-none absolute inset-0 size-full" aria-hidden="true">
        {list.map(({ kind, x, y, qx, qy }) => (
          <path key={kind} className="swb-spoke" data-app={kind} d={`M ${W / 2} ${H / 2} Q ${qx} ${qy} ${x} ${y}`} vectorEffect="non-scaling-stroke" />
        ))}
      </svg>
      {artifacts.map(([index, kind]) => {
        const { x, y, qx, qy } = list[index + 2], t = .58, u = 1 - t;
        return <span key={index} className={`swb-artifact swb-artifact-${kind}`} aria-hidden="true"
          style={{ left: pct(u * u * W / 2 + 2 * u * t * qx + t * t * x, W), top: pct(u * u * H / 2 + 2 * u * t * qy + t * t * y, H) }} />;
      })}
      <img className="swb-hub" src="/avatars/swb.png" alt="" />
      {list.map(({ kind, live, x, y }) => (
        <Link key={kind} href={getStartedHref(lang, kind in setup ? [kind as SetupMark] : [])} prefetch={false}
          className={`swb-node${live ? ' swb-node-live' : ''}`} style={{ left: pct(x, W), top: pct(y, H) } as CSSProperties}
          aria-label={label(kind)}>
          <MarkTile kind={kind} />
          {live && <span className="swb-node-name">{label(kind)}</span>}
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

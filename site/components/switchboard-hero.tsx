'use client';

import Link from 'next/link';
import { useEffect, useState, type CSSProperties } from 'react';
import { Terminal } from 'lucide-react';
import capy from '../../src/switchboard/slack/avatars/capy.png';
import type { Locale } from '@/lib/i18n';
import { heroApps, type HeroApp } from '@/lib/live';
import { getStartedHref, setup, type SetupMark } from '@/lib/setup';
import { useHeroMotion } from './hero-motion';
import { MarkTile } from './mark-tile';

type Concept = 'A' | 'B' | 'C';
const order: HeroApp[] = [
  'slack', 'amp', 'codex', 'discord', 'herdr', 'antigravity', 'orca', 'telegram', 'dots', 'github', 'rex', 'grok',
  'paseo', 'claude-code', 'wechat', 'muse', 'conductor', 'capy', 'webhook', 'grok-bot', 'mcp', 'openclaw', 'claude', 'chatgpt',
];

export function HeroMark({ kind, className = '' }: { kind: HeroApp; className?: string }) {
  if (kind === 'capy') {
    return <span className={`swb-mark-tile swb-mark-avatar ${className}`} aria-hidden="true"><img src={capy.src} alt="" /></span>;
  }
  if (kind === 'mcp') {
    return <span className={`swb-mark-tile ${className}`} aria-hidden="true"><Terminal className="swb-mark-glyph [stroke-width:2.5]" /></span>;
  }
  return <MarkTile kind={kind} className={className} />;
}

function Node({ kind, lang, style, className = '' }: { kind: HeroApp; lang: Locale; style?: CSSProperties; className?: string }) {
  return (
    <Link href={getStartedHref(lang, kind in setup ? [kind as SetupMark] : [])} prefetch={false} className={`swb-cell ${className}`} style={style}
      aria-label={heroApps.find((app) => app.kind === kind)!.label}>
      <HeroMark kind={kind} />
    </Link>
  );
}

function Hub({ style }: { style?: CSSProperties }) {
  return <img className="swb-cell-hub" src="/avatars/swb.png" alt="" style={style} />;
}

function rosette(mark: number, gap: number, open: number[]) {
  const pitch = mark + gap, step = Math.PI / 6;
  const inner = pitch / (2 * Math.sin(step / 2)), hub = 2 * (inner - mark / 2 - gap);
  const c = Math.cos(step / 2), outer = inner * c + Math.sqrt(inner * inner * c * c - inner * inner + pitch * pitch);
  const at = (radius: number, angle: number) => ({ x: radius * Math.cos(angle), y: radius * Math.sin(angle) });
  const cells = [
    ...Array.from({ length: 12 }, (_, k) => at(inner, step / 2 + k * step)),
    ...Array.from({ length: 12 }, (_, k) => k).filter((k) => !open.includes(k * 30)).map((k) => at(outer, k * step)),
  ];
  const w = Math.max(...cells.map(({ x }) => Math.abs(x))) + mark / 2, h = Math.max(...cells.map(({ y }) => Math.abs(y))) + mark / 2;
  return { cells, hub, w, h };
}

function HexBoard({ marks, lang, layout }: { marks: HeroApp[]; lang: Locale; layout: 'wide' | 'tall' }) {
  const [mark, gap] = layout === 'wide' ? [76, 14] : [44, 12];
  const { cells, hub, w, h } = rosette(mark, gap, layout === 'wide' ? [90, 270] : [0, 180]);
  return (
    <div className="swb-hex" style={{ width: 2 * w, height: 2 * h, '--cell-mark': `${mark}px`, '--cell-hub': `${hub}px` } as CSSProperties}>
      <Hub />
      {marks.map((kind, i) => <Node key={kind} kind={kind} lang={lang} style={{ left: `calc(50% + ${cells[i].x.toFixed(2)}px)`, top: `calc(50% + ${cells[i].y.toFixed(2)}px)` }} />)}
    </div>
  );
}

function RowsBoard({ marks, lang }: { marks: HeroApp[]; lang: Locale }) {
  const rows = [marks.slice(0, 8), marks.slice(8, 14), marks.slice(14)];
  const fill = (list: HeroApp[], times: number) => Array.from({ length: times }, () => list).flat();
  return (
    <div className="swb-rows">
      <div className="swb-row" data-drift="left">{fill(rows[0], 3).map((kind, i) => <Node key={i} kind={kind} lang={lang} />)}</div>
      <div className="swb-row swb-row-hub" data-drift="right">
        {fill([...rows[1].slice(3)].reverse().concat([...rows[1].slice(0, 3)].reverse()), 2).map((kind, i) => <Node key={`l${i}`} kind={kind} lang={lang} />)}
        <Hub />
        {fill(rows[1], 2).map((kind, i) => <Node key={`r${i}`} kind={kind} lang={lang} />)}
      </div>
      <div className="swb-row" data-drift="left">{fill(rows[2], 3).map((kind, i) => <Node key={i} kind={kind} lang={lang} />)}</div>
    </div>
  );
}

function DeckBoard({ marks, lang }: { marks: HeroApp[]; lang: Locale }) {
  return (
    <div className="swb-deck">
      {marks.map((kind, i) => {
        const layer = i < 7 ? 0 : i < 15 ? 1 : 2;
        const t = (i * 137.508 + 200) * Math.PI / 180, rho = 118 + 21 * Math.sqrt(i);
        const style = { '--x': (rho * Math.cos(t)).toFixed(1), '--y': (rho * Math.sin(t)).toFixed(1), '--turn': `${((i * 47) % 21) - 10}deg` } as CSSProperties;
        return <Node key={kind} kind={kind} lang={lang} className="swb-deck-card" style={style} />;
      }).map((node, i) => <div key={i} className="contents" data-layer={i < 7 ? 0 : i < 15 ? 1 : 2}>{node}</div>)}
      <Hub />
    </div>
  );
}

export function SwitchboardHero({ label, lang }: { label: string; lang: Locale }) {
  const { initial } = useHeroMotion();
  const [concept, setConcept] = useState<Concept>('A');
  useEffect(() => {
    const value = new URLSearchParams(window.location.search).get('concept');
    if (value === 'A' || value === 'B' || value === 'C') setConcept(value);
  }, []);
  useEffect(() => {
    document.querySelector<HTMLElement>('.swb-hero-grid')?.setAttribute('data-concept', concept);
  }, [concept]);
  const marks = order.filter((kind) => kind !== initial.a && kind !== initial.b);
  return (
    <figure className="swb-hero" aria-label={label} data-concept={concept}>
      {concept === 'A' && <><div className="hidden sm:contents"><HexBoard marks={marks} lang={lang} layout="wide" /></div><div className="contents sm:hidden"><HexBoard marks={marks} lang={lang} layout="tall" /></div></>}
      {concept === 'B' && <RowsBoard marks={marks} lang={lang} />}
      {concept === 'C' && <DeckBoard marks={marks} lang={lang} />}
    </figure>
  );
}

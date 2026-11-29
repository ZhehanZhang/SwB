'use client';

import { useEffect, useState } from 'react';
import type { Locale } from '@/lib/i18n';
import { heroApps, heroNames, LINE_CYCLE_MS, type HeroApp } from '@/lib/live';
import { useHeroMotion } from './hero-motion';
import { MarkTile } from './mark-tile';

type Props = {
  lang: Locale;
  leadIn: string;
  between: [string, string, string];
  lines: [string, string, string, string, string];
};

function Slot({ current, endpoint }: { current: HeroApp; endpoint: 'a' | 'b' }) {
  return (
    <span className="swb-slot" data-hero-slot={endpoint} aria-hidden="true">
      {heroApps.map(({ kind, label }) => (
        <span key={kind} className={`swb-chip${kind === current ? ' swb-chip-on' : ''}`} data-hero-app={kind}>
          <MarkTile kind={kind} className="swb-chip-mark" />
          <span className="sr-only">{label}</span>
        </span>
      ))}
    </span>
  );
}

export function HeroTitle({ lang, leadIn, between, lines: [fixed, ...rotating] }: Props) {
  const { pair, phase, manual, reduced, running } = useHeroMotion();
  const [turn, setTurn] = useState(0);
  const shown = reduced ? 0 : turn;
  const name = `${between[0]}${heroNames[pair.a]}${between[1]}${heroNames[pair.b]}${between[2]}`;

  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setTurn((value) => value + 1), LINE_CYCLE_MS);
    return () => window.clearInterval(timer);
  }, [running]);

  const rows = (step: number) => rotating.map((_, row) => (
    <span key={row} className="swb-stack-line" data-stack-row={row + 2}>{rotating[(row + step) % rotating.length]}</span>
  ));

  return (
    <div className="swb-hero-heading" lang={lang}>
      <p className="swb-hero-lead-in" data-hero-lead-in>{leadIn}</p>
      <h1 id="landing-heading" className="swb-between" data-hero-pair={pair.n} aria-label={name}>
        {between[0] && <span className="swb-between-text">{between[0]}</span>}
        <span className="swb-pair">
          <span className="swb-pair-row">
            <Slot current={pair.a} endpoint="a" />
            <span className="swb-between-text">{between[1]}</span>
            <Slot current={pair.b} endpoint="b" />
          </span>
          {between[2] && <span className="swb-pair-suffix">{between[2]}</span>}
        </span>
      </h1>
      <div className="swb-line-stack" data-line-turn={shown}>
        <span className="swb-stack-line" data-stack-row="1">{fixed}</span>
        <div className="swb-stack-rotator">
          <div key={shown} className="swb-stack-rows" data-enter={shown ? '' : undefined}>{rows(shown)}</div>
          {shown > 0 && <div key={`old-${shown}`} className="swb-stack-rows swb-stack-old" aria-hidden="true">{rows(shown - 1)}</div>}
        </div>
      </div>
      <span className="sr-only" role="status" aria-live="polite" aria-atomic="true">{manual && phase !== 'retract' ? name : ''}</span>
    </div>
  );
}

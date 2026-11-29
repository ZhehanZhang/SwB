'use client';

import { useEffect, useState } from 'react';
import type { Locale } from '@/lib/i18n';
import { heroNames, LINE_CYCLE_MS } from '@/lib/live';
import type { HeroCopy } from '@/lib/landing-copy';
import { useHeroMotion } from './hero-motion';

export function HeroTitle({ lang, leadIn, between: [prefix, between, suffix] }: Pick<HeroCopy, 'leadIn' | 'between'> & { lang: Locale }) {
  const { pair, manual } = useHeroMotion();
  const name = `${prefix}${heroNames[pair.a]}${between}${heroNames[pair.b]}${suffix}`;

  return (
    <div className="swb-hero-heading" lang={lang}>
      <p className="swb-hero-lead-in" data-hero-lead-in>{leadIn}</p>
      <h1 id="landing-heading" className="swb-between" data-hero-pair={pair.n} aria-label={name}>
        {prefix && <span className="swb-between-text" aria-hidden="true">{prefix.trim()}</span>}
        <span className="swb-pair" aria-hidden="true">
          <span className="swb-pair-row">
            <span className="swb-slot" data-hero-slot="a" />
            <span className="swb-between-text">{between.trim()}<span data-headline-baseline /></span>
            <span className="swb-slot" data-hero-slot="b" />
          </span>
          {suffix && <span className="swb-pair-suffix">{suffix.trim()}</span>}
        </span>
      </h1>
      <span className="sr-only" role="status" aria-live="polite" aria-atomic="true">{manual ? name : ''}</span>
    </div>
  );
}

export function HeroLineSlot({ lines, sentence }: Pick<HeroCopy, 'lines' | 'sentence'>) {
  const { reduced, running } = useHeroMotion();
  const [turn, setTurn] = useState(0);
  const shown = reduced ? 0 : turn;
  const step = shown % lines.length;

  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setTurn((value) => value + 1), LINE_CYCLE_MS);
    return () => window.clearInterval(timer);
  }, [running]);

  return (
    <>
      <p className="sr-only">{sentence}</p>
      <div className="swb-line-slot" data-hero-line-slot data-line-turn={step} aria-hidden="true">
        <span key={shown} className="swb-line-current" data-line-step={step + 1} data-enter={shown > 0 ? '' : undefined}>{lines[step]}</span>
      </div>
    </>
  );
}

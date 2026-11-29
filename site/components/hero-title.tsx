'use client';

import { useLayoutEffect, useRef } from 'react';
import { heroApps, type HeroApp } from '@/lib/live';
import { useHeroMotion } from './hero-motion';
import { MarkTile } from './mark-tile';

type Props = {
  between: [string, string, string];
};

const names = Object.fromEntries(heroApps.map(({ kind, label }) => [kind, label]));
const kinds = heroApps.map(({ kind }) => kind);

function Slot({ first, current }: { first: HeroApp; current: HeroApp }) {
  return (
    <span className="swb-slot">
      {[first, ...kinds.filter((kind) => kind !== first)].map((kind) => (
        <span key={kind} className={`swb-chip ${kind === current ? 'swb-chip-on' : ''}`} data-hero-app={kind} aria-hidden={kind !== current}>
          <MarkTile kind={kind} className="swb-chip-mark" />
          {names[kind]}
        </span>
      ))}
    </span>
  );
}

export function HeroTitle({ between }: Props) {
  const line = useRef<HTMLSpanElement>(null);
  const { pair, initial } = useHeroMotion();

  useLayoutEffect(() => {
    const row = line.current!;
    const slots = row.querySelectorAll<HTMLElement>('.swb-slot');
    const chips = [...slots].map((slot) => slot.querySelector('.swb-chip-on')!);
    const resize = () => {
      slots.forEach((slot, index) => {
        const style = getComputedStyle(slot);
        const border = parseFloat(style.borderInlineStartWidth) + parseFloat(style.borderInlineEndWidth);
        const base = parseFloat(style.width) + border;
        const active = parseFloat(getComputedStyle(chips[index]).width) + border;
        const part = index === 0 ? 'lead' : 'tail';
        row.style.setProperty(`--swb-${part}-width`, `${base}px`);
        row.style.setProperty(`--swb-${part}-scale`, String(base ? active / base : 1));
      });
    };
    resize();
    const observer = new ResizeObserver(resize);
    [row, ...slots, ...chips].forEach((node) => observer.observe(node));
    return () => observer.disconnect();
  }, [pair.n]);

  return (
    <h1 id="landing-heading" className="swb-between" data-hero-pair={pair.n}
      aria-label={`${between[0]}${names[pair.a]}${between[1]}${names[pair.b]}${between[2]}`}>
      {between[0] && <span className="swb-between-text">{between[0]}</span>}
      <span ref={line} className="swb-pair">
        <span className="swb-pair-row">
          <span className="swb-pair-lead">
            <Slot first={initial.a} current={pair.a} />
            <span className="swb-between-text">{between[1]}</span>
          </span>
          <span className="swb-pair-tail"><Slot first={initial.b} current={pair.b} /></span>
        </span>
        {between[2] && <span className="swb-pair-suffix">{between[2]}</span>}
      </span>
    </h1>
  );
}

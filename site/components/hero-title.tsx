'use client';

import { heroApps } from '@/lib/live';
import { useHeroMotion } from './hero-motion';
import { HeroMark } from './switchboard-hero';

type Props = { lead: string; talks: string; realtime: string; sub: string; without: string[] };

export function HeroTitle({ lead, talks, realtime, sub, without }: Props) {
  const { initial } = useHeroMotion();
  const name = (kind: string) => heroApps.find((app) => app.kind === kind)!.label;
  return (
    <>
      <p className="swb-hero-lead">{lead}</p>
      <h1 id="landing-heading" className="swb-hero-headline" aria-label={`${name(initial.a)} ${talks} ${name(initial.b)} ${realtime}`}>
        <span className="swb-headline-line">
          <HeroMark kind={initial.a} className="swb-headline-mark" />
          <span>{talks}</span>
          <HeroMark kind={initial.b} className="swb-headline-mark" />
        </span>
        <span className="swb-headline-line">{realtime}</span>
      </h1>
      <p className="swb-hero-sub">
        <span>{sub.split(', ').flatMap((part, i, parts) => [i ? ' ' : '', <span key={part} className="whitespace-nowrap">{part}{i < parts.length - 1 ? ',' : ''}</span>])}</span>
        {without.map((line) => <span key={line}>{line}</span>)}
      </p>
    </>
  );
}

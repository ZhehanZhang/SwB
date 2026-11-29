import { Bot } from 'lucide-react';
import Link from 'next/link';
import type { Locale } from '@/lib/i18n';
import { getStartedHref } from '@/lib/setup';
import { repository } from '@/lib/urls';
import { GitHubMark } from './github-mark';

export function HeroActions({ lang, setup }: { lang: Locale; setup: string }) {
  return (
    <div className="flex items-stretch gap-2" data-hero-actions>
      <Link className="swb-button swb-button-primary" href={getStartedHref(lang)} prefetch={false}>
        <Bot strokeWidth={2} aria-hidden="true" />{setup}
      </Link>
      <a className="swb-button swb-button-outline" href={repository}>
        <GitHubMark />GitHub
      </a>
    </div>
  );
}

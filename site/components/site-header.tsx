'use client';

import { usePathname } from 'fumadocs-core/framework';
import { Popover, PopoverClose, PopoverContent } from 'fumadocs-ui/components/ui/popover';
import { LanguageSelect, LanguageSelectText } from 'fumadocs-ui/layouts/shared/slots/language-select';
import { FullSearchTrigger, SearchTrigger } from 'fumadocs-ui/layouts/shared/slots/search-trigger';
import { Languages, Menu } from 'lucide-react';
import Link from 'next/link';
import { useEffect, useState, type ReactNode } from 'react';
import { latestDocsVersion } from '@/lib/docs-version';
import { localize, type Locale } from '@/lib/i18n';
import { headerLinks, navLabels } from '@/lib/layout.shared';
import { Brand } from './brand';
import { GitHubMark } from './github-mark';
import { HeaderControl, HeaderVersionLabel, headerDesktopControlPadding, headerIconButton, headerVersionButton } from './header-controls';
import { SiteContainer } from './site-container';
import { SwbAddressControl } from './swb-address-control';

const tab = 'rounded-md px-2.5 py-2 text-sm font-medium whitespace-nowrap text-fd-muted-foreground hover:bg-fd-muted hover:text-fd-foreground aria-[current]:text-fd-foreground';

export function SiteHeader({ lang, repository, version = latestDocsVersion, versionControl, links = headerLinks(lang) }: {
  lang: Locale;
  repository: string;
  version?: string;
  versionControl: ReactNode;
  links?: ReadonlyArray<ReturnType<typeof headerLinks>[number]>;
}) {
  const path = usePathname();
  const [top, setTop] = useState(true);
  useEffect(() => {
    const sync = () => setTop(scrollY < 4);
    sync();
    addEventListener('scroll', sync, { passive: true });
    return () => removeEventListener('scroll', sync);
  }, []);
  const active = links.findLast(({ href }) => path === href || path.startsWith(`${href}/`));
  return (
    <header id="nd-nav" data-top={top ? "" : undefined} className="sticky top-0 z-30 h-(--swb-header-height) bg-fd-background/95 backdrop-blur-sm transition-colors data-[top]:bg-transparent data-[top]:backdrop-blur-none">
      <SiteContainer as="nav" className="flex h-full items-center gap-0.5 max-sm:px-[clamp(0.375rem,50%_-_10.875rem,1.25rem)] sm:gap-4">
        <Link data-header-item="brand" className="inline-flex shrink-0" href={localize(lang, '/')}><Brand name="SwB" /></Link>
        <div className="hidden items-center gap-0.5 sm:flex">
          {links.map(({ id, text, href }) => (
            <Link key={id} data-header-item={id} href={href} className={tab} aria-current={href === active?.href ? 'location' : undefined}>{text}</Link>
          ))}
        </div>
        <div data-header-controls className="ml-auto flex items-center sm:grid sm:grid-cols-[2.25rem_max-content_repeat(3,2.25rem)] sm:gap-2 lg:grid-cols-[12rem_max-content_repeat(3,2.25rem)]">
          <span aria-hidden="true" className={`${headerIconButton} ${headerVersionButton} invisible max-sm:hidden`}><HeaderVersionLabel version={version} /></span>
          <div data-header-item="search-icon" className="col-start-1 row-start-1 hidden sm:flex lg:hidden"><SearchTrigger className={`${headerIconButton} sm:[&>svg]:size-4`} /></div>
          <FullSearchTrigger data-header-item="search" className="col-start-1 row-start-1 hidden h-9 w-48 pe-1 lg:inline-flex [&_kbd]:text-center" />
          <div className="hidden sm:contents">{versionControl}<SwbAddressControl lang={lang} /></div>
          <LanguageSelect data-header-item="language" className={`${headerIconButton} ${headerDesktopControlPadding} max-sm:hidden`}><Languages aria-hidden="true" className="size-4.5" /></LanguageSelect>
          <a data-header-item="github" className={`swb-button swb-button-icon ${headerIconButton} max-sm:hidden`} aria-label="GitHub" href={repository} target="_blank" rel="noreferrer">
            <GitHubMark />
          </a>
          <Popover>
            <HeaderControl data-header-item="menu" className="sm:hidden" aria-label={navLabels[lang].menu}>
              <Menu aria-hidden="true" className="size-5" />
            </HeaderControl>
            <PopoverContent align="end" className="grid min-w-48 gap-1 p-1">
              <FullSearchTrigger className="h-9 w-full border-0 bg-transparent px-2.5 font-medium [&_kbd]:hidden" />
              {links.map(({ id, text, href }) => (
                <PopoverClose key={id} asChild>
                  <Link href={href} className={tab} aria-current={href === active?.href ? 'location' : undefined}>{text}</Link>
                </PopoverClose>
              ))}
              <PopoverClose asChild>
                <a href={repository} className={tab} target="_blank" rel="noreferrer">GitHub</a>
              </PopoverClose>
              <div className="flex items-center justify-between gap-2">
                <LanguageSelect className={`${tab} gap-2 p-2.5`}><Languages aria-hidden="true" className="size-4" /><LanguageSelectText /></LanguageSelect>
                {versionControl}
              </div>
            </PopoverContent>
          </Popover>
        </div>
      </SiteContainer>
    </header>
  );
}

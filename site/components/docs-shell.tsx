'use client';

import { usePathname } from 'fumadocs-core/framework';
import type { Separator } from 'fumadocs-core/page-tree';
import { TreeContextProvider, useTreeContext } from 'fumadocs-ui/contexts/tree';
import { DocsLayout, type DocsLayoutProps } from 'fumadocs-ui/layouts/notebook';
import {
  Sidebar, SidebarCollapseTrigger, SidebarProvider, SidebarTrigger, useSidebar, type SidebarProps,
} from 'fumadocs-ui/layouts/notebook/slots/sidebar';
import { useMemo } from 'react';
import { docsVersionAtPath, latestDocsVersion } from '@/lib/docs-version';
import { isLocale, localize, type Locale } from '@/lib/i18n';

const blocksOverview = {
  en: 'Overview',
  'zh-Hans': '概览',
  'zh-Hant': '總覽',
  es: 'Vista general',
  fr: 'Vue d’ensemble',
  de: 'Übersicht',
  ko: '개요',
  ja: '概要',
} satisfies Record<Locale, string>;

function DocsGroup({ item }: { item: Separator }) {
  if (!item.name) return <hr className="mx-2 my-3 border-fd-border" />;
  return <p className="mt-3 px-2 py-1 text-sm font-semibold text-fd-foreground">{item.name}</p>;
}

function DocsSidebar(props: SidebarProps) {
  const { full } = useTreeContext();
  const [, prefix] = usePathname().split('/');
  const lang = isLocale(prefix) ? prefix : 'en';
  const overview = localize(lang, '/docs/blocks');
  const tree = useMemo(() => ({
    ...full,
    children: full.children.map((item) => item.type === 'page' && item.url === overview
      ? { ...item, name: blocksOverview[lang] }
      : item),
  }), [full, lang, overview]);
  return <TreeContextProvider tree={tree}><Sidebar {...props} /></TreeContextProvider>;
}

export function DocsShell({ trees, children }: Pick<DocsLayoutProps, 'children'> &
  { trees: Record<string, DocsLayoutProps['tree']> }) {
  const version = docsVersionAtPath(usePathname());
  const layoutProps: DocsLayoutProps = {
    children,
    tree: trees[version] ?? trees[latestDocsVersion],
    nav: { enabled: false, mode: 'top' },
    sidebar: { components: { Separator: DocsGroup } },
    slots: { sidebar: {
      provider: SidebarProvider, root: DocsSidebar, trigger: SidebarTrigger, collapseTrigger: SidebarCollapseTrigger, useSidebar,
    } },
    themeSwitch: { enabled: false },
    i18n: false,
    containerProps: { className: 'swb-container swb-docs' },
  };
  return <DocsLayout key={version} {...layoutProps} />;
}

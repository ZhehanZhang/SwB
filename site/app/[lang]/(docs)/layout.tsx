import { notFound } from 'next/navigation';
import { DocsShell } from '@/components/docs-shell';
import { DocsSiteHeader } from '@/components/docs-version-control';
import { isLocale } from '@/lib/i18n';
import { docsLoaders, docsVersionPages, repository } from '@/lib/source';

export default async function Layout({ params, children }: LayoutProps<'/[lang]'>) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();

  const available = [...docsLoaders].filter(([, source]) => source.getPage([], lang));
  const trees = Object.fromEntries(available.map(([version, source]) => [version, source.getPageTree(lang)]));
  const versions = docsVersionPages(lang);
  return (
    <>
      <DocsSiteHeader lang={lang} repository={repository} versions={versions} />
      <DocsShell trees={trees}>
        {children}
      </DocsShell>
    </>
  );
}

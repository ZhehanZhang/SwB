import { HomeLayout } from 'fumadocs-ui/layouts/home';
import { ThemeSwitch } from 'fumadocs-ui/layouts/shared/slots/theme-switch';
import { Apple, BookOpen } from 'lucide-react';
import Link from 'next/link';
import { notFound } from 'next/navigation';
import type { CSSProperties, ReactNode } from 'react';
import { AgentExchange } from '@/components/agent-exchange';
import { BlockHeader, GuideLink } from '@/components/block-actions';
import { DeployGuideTile, DeployList, DeployProviders, DeployTile, groupedDeployRowClass } from '@/components/deploy-providers';
import { GitHubMark } from '@/components/github-mark';
import { HeroActions } from '@/components/hero-actions';
import { HeroMotion } from '@/components/hero-motion';
import { HeroLineSlot, HeroTitle } from '@/components/hero-title';
import { CopyInstall } from '@/components/landing-controls';
import { MarkTile } from '@/components/mark-tile';
import { CopyTextButton } from '@/components/prompt-actions';
import { SiteContainer } from '@/components/site-container';
import { SwitchboardHero } from '@/components/switchboard-hero';
import { isLocale, localize } from '@/lib/i18n';
import { phoneFanDepth } from '@/lib/hero-diagram';
import { landingCopy, usageMarks } from '@/lib/landing-copy';
import { HERO_INITIAL } from '@/lib/live';
import { pageMetadata } from '@/lib/metadata';
import { source } from '@/lib/source';
import { tagline } from '@/lib/tagline';
import { releaseBranch, repository } from '@/lib/urls';

export const dynamicParams = false;

const sectionTitle = 'font-display text-3xl font-extrabold tracking-tight sm:text-4xl';
const deployIntro = 'text-sm leading-5 text-fd-muted-foreground';
const copyButtonClass = 'swb-button swb-button-icon size-6 text-fd-muted-foreground hover:bg-fd-background hover:text-fd-foreground';
const compose = `git clone -b ${releaseBranch} \\
  ${repository}.git
cd SwB
mkdir -p data
SWB_UID="$(id -u)" docker compose up`;

export async function generateMetadata({ params }: PageProps<'/[lang]'>) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  return pageMetadata(lang, '/', 'SwB', tagline[lang]);
}

function DeployOption({ heading, intro, children, guide, secondary }: {
  heading: string; intro: string; children: ReactNode; guide?: ReactNode; secondary: ReactNode;
}) {
  return (
    <div className="grid min-w-0 gap-2 min-[900px]:row-span-4 min-[900px]:grid-rows-subgrid" data-deploy-option>
      <BlockHeader guides={guide}><h3 className="text-base font-semibold">{heading}</h3></BlockHeader>
      <p className={deployIntro}>{intro}</p>
      <div className="grid min-w-0" data-deploy-primary>{children}</div>
      <div className="grid min-w-0" data-deploy-secondary>{secondary}</div>
    </div>
  );
}

function DeployCommand({ children, labels }: {
  children: string; labels: { copy: string; copied: string };
}) {
  return (
    <div className="relative grid min-w-0" data-deploy-command>
      <pre className={`overflow-x-auto whitespace-pre rounded-lg border bg-fd-muted py-2 ps-3 pe-9 font-mono text-[13px] leading-[18px] content-center`}><code>{children}</code></pre>
      <CopyTextButton text={children} labels={labels} iconOnly
        className={`${copyButtonClass} absolute top-1 right-1`} />
    </div>
  );
}

export default async function Landing({ params }: PageProps<'/[lang]'>) {
  const { lang } = await params;
  if (!isLocale(lang)) notFound();
  const copy = landingCopy[lang];
  const deploy = copy.deployment;
  const copyLabels = { copy: copy.copy, copied: copy.copied };
  const license = `${repository}/blob/${releaseBranch}/LICENSE`;
  const deployGuide = localize(lang, '/docs/deploy');
  const companion = source.getPage(['companion'], lang)!;

  return (
    <>
      <HomeLayout nav={{ enabled: false }}>
        <HeroMotion initial={HERO_INITIAL}>
          <section className="swb-hero-grid" aria-labelledby="landing-heading">
            <div className="swb-hero-copy">
              <div className="swb-hero-content" style={{ '--compact-fan-depth': phoneFanDepth } as CSSProperties}>
                <div className="swb-line-reserve" aria-hidden="true">
                  {copy.hero.lines.map((line) => <span key={line}>{line}</span>)}
                </div>
                <p className="swb-controls-reserve" aria-hidden="true">{copy.openSource}</p>
                <SwitchboardHero label={copy.boardAlt}>
                  <HeroTitle lang={lang} leadIn={copy.hero.leadIn} between={copy.hero.between} />
                </SwitchboardHero>
                <HeroLineSlot lines={copy.hero.lines} sentence={copy.hero.sentence} />
                <div className="swb-hero-controls">
                  <HeroActions lang={lang} setup={copy.setupWithAgent} />
                  <CopyInstall lang={lang} />
                  <p className="text-fd-muted-foreground" data-hero-license>
                    <a className="hover:text-fd-foreground hover:underline hover:underline-offset-4" href={license}>{copy.openSource}</a>
                  </p>
                </div>
              </div>
            </div>
          </section>
        </HeroMotion>
        <SiteContainer>
          <section className="py-12 sm:py-16" data-landing-section aria-labelledby="landing-demos">
            <h2 id="landing-demos" className={sectionTitle}>{copy.positioning.title}</h2>
            <AgentExchange lang={lang} />
          </section>
          <section className="border-t py-12 sm:py-16" data-landing-section aria-labelledby="landing-deploy">
            <h2 id="landing-deploy" className={sectionTitle}>{deploy.title}</h2>
            <div className="mt-6 grid gap-6 min-[900px]:grid-cols-[minmax(0,1fr)_minmax(0,1.12fr)_minmax(0,1fr)] min-[900px]:gap-x-4 min-[900px]:gap-y-2 lg:gap-x-6" data-deploy-grid>
              <DeployOption heading={deploy.local} intro={deploy.localIntro}
                guide={<GuideLink href={localize(lang, '/docs/install')}>{deploy.localGuide}</GuideLink>}
                secondary={<DeployGuideTile href={companion.url} icon={<Apple aria-hidden="true" />} name={companion.data.title} />}>
                <DeployList>
                  {[copy.install, 'pipx install swb.one && swb up'].map((command) => (
                    <div key={command} className={`${groupedDeployRowClass}${command.startsWith('pipx ') ? ' min-[900px]:max-lg:px-2.5' : ''}`} data-deploy-command>
                      <code className="col-span-2 text-[clamp(11px,4.35cqw,13px)] font-normal">{command}</code>
                      <CopyTextButton text={command} labels={copyLabels} iconOnly className={copyButtonClass} />
                    </div>
                  ))}
                </DeployList>
              </DeployOption>
              <DeployOption heading={deploy.server} intro={deploy.serverIntro}
                guide={<GuideLink href={`${deployGuide}#docker-compose`}>{deploy.serverGuide}</GuideLink>}
                secondary={
                  <DeployTile href={`${deployGuide}#cloudflare-tunnel`} mark="cloudflare"
                    name="Cloudflare Tunnel" plan={deploy.freePlan} tunnel />
                }>
                <DeployCommand labels={copyLabels}>{compose}</DeployCommand>
              </DeployOption>
              <DeployOption heading={deploy.cloud} intro={deploy.cloudIntro}
                secondary={<DeployGuideTile href={deployGuide} icon={<BookOpen aria-hidden="true" />} name={deploy.cloudGuide} />}>
                <DeployProviders lang={lang} landing />
              </DeployOption>
            </div>
          </section>
          <section className="border-t py-12 sm:py-16" data-landing-section aria-labelledby="landing-usage">
            <h2 id="landing-usage" className={sectionTitle}>{copy.usage.title}</h2>
            <div className="mt-7 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {copy.usage.examples.map((text, index) => (
                <div className="grid content-start gap-3 rounded-lg border bg-fd-card p-4" key={text}>
                  <div className="flex gap-1.5">
                    {usageMarks[index].map((mark) => <MarkTile key={mark} kind={mark} className="swb-win-avatar" />)}
                  </div>
                  <p className="text-sm leading-6">{text}</p>
                </div>
              ))}
            </div>
          </section>
        </SiteContainer>
      </HomeLayout>
      <footer data-site-footer className="border-t">
        <SiteContainer className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-4 py-5">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-3 text-sm text-fd-muted-foreground">
            <Link className="swb-text-link" href={localize(lang, '/docs')}>{copy.docs}</Link>
            <a className="swb-text-link" href={repository}>GitHub</a>
            <Link className="swb-text-link" href={localize(lang, '/about')}>{copy.about}</Link>
            <a className="swb-text-link" href={license}>{copy.license}</a>
            <a className="swb-text-link" href="mailto:hello@swb.one">hello@swb.one</a>
          </div>
          <ThemeSwitch className="swb-theme-toggle" />
        </SiteContainer>
      </footer>
    </>
  );
}

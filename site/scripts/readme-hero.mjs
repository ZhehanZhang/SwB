import { spawn, spawnSync } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdir } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { parseArgs } from 'node:util';
import { fileURLToPath } from 'node:url';
import { chromium } from '@playwright/test';

const { values: args } = parseArgs({ options: {
  sha: { type: 'string' }, locales: { type: 'string' }, themes: { type: 'string' }, width: { type: 'string' },
  port: { type: 'string' }, out: { type: 'string' }, selector: { type: 'string' }, work: { type: 'string' },
} });
if (!args.sha) throw new Error('Pass --sha <commit> to build the site at that commit');

const repo = fileURLToPath(new URL('../../', import.meta.url));
const locales = (args.locales ?? 'en,de,es,fr,ja,ko,zh-Hans,zh-Hant').split(',');
const themes = (args.themes ?? 'light,dark').split(',');
const width = Number(args.width ?? 1440);
const port = Number(args.port ?? 3917);
const selector = args.selector ?? 'section.swb-hero-grid';
const out = args.out ?? join(repo, 'docs/assets/readme');
const run = (command, list, cwd) => {
  const result = spawnSync(command, list, { cwd, stdio: 'inherit' });
  if (result.status !== 0) throw new Error(command + ' ' + list.join(' ') + ' failed with ' + result.status);
};

const sha = spawnSync('git', ['rev-parse', args.sha], { cwd: repo, encoding: 'utf8' }).stdout.trim();
if (!sha) throw new Error('Unknown commit ' + args.sha);
const tree = join(args.work ?? join(homedir(), '.cache', 'swb-readme-hero'), sha);
if (!existsSync(tree)) run('git', ['worktree', 'add', '--detach', tree, sha], repo);
run('pnpm', ['install', '--frozen-lockfile'], tree);
if (!existsSync(join(tree, 'site/.next/BUILD_ID'))) run('pnpm', ['--dir', 'site', 'build'], tree);

const server = spawn('pnpm', ['--dir', 'site', 'exec', 'next', 'start', '--port', String(port)], { cwd: tree, stdio: 'inherit', detached: true });
const origin = 'http://127.0.0.1:' + port;
try {
  for (let i = 0; ; i++) {
    try { if ((await fetch(origin + '/')).ok) break; } catch {}
    if (i > 120) throw new Error('The site did not start on ' + origin);
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  const browser = await chromium.launch();
  try {
    for (const theme of themes) {
      const context = await browser.newContext({ viewport: { width, height: 1000 }, deviceScaleFactor: 2, colorScheme: theme, reducedMotion: 'reduce' });
      await context.addInitScript((value) => localStorage.setItem('theme', value), theme);
      const page = await context.newPage();
      for (const locale of locales) {
        await page.clock.install({ time: new Date('2026-01-01T00:00:00Z') });
        await page.goto(origin + (locale === 'en' ? '/' : '/' + locale), { waitUntil: 'networkidle' });
        await page.clock.pauseAt(new Date('2026-01-01T00:00:01Z'));
        await page.evaluate(async () => {
          await document.fonts.ready;
          await Promise.all([...document.images].map((image) => image.decode().catch(() => {})));
        });
        const file = join(out, locale, 'banner-' + theme + '.png');
        await mkdir(join(out, locale), { recursive: true });
        await page.locator(selector).screenshot({ path: file, animations: 'disabled' });
        console.log(file);
      }
      await context.close();
    }
  } finally {
    await browser.close();
  }
} finally {
  process.kill(-server.pid);
}

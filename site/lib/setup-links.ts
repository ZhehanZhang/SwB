import { appChoices } from './app-groups';
import { localize, type Locale } from './i18n';
import { siteUrl } from './urls';

export const setupAliases: ReadonlyMap<string, string> = new Map([
  ['chatgpt-dots', 'dots'],
  ['capy', 'capy-captain'],
  ['amp-cloud', 'amp'],
  ['antigravity', 'antigravity-cli'],
  ['gemini', 'antigravity-cli'],
  ['gemini-cli', 'antigravity-cli'],
  ['mcp', 'mcp-client'],
  ['webhook', 'webhooks'],
]);

const setupIds = new Set<string>(appChoices.map(({ id }) => id));

export function setupId(id: string) {
  const canonical = setupAliases.get(id) ?? id;
  return setupIds.has(canonical) ? canonical : undefined;
}

export function setupIdsFrom(ids: Iterable<string>) {
  return [...new Set([...ids].flatMap((id) => setupId(id) ?? []))];
}

export function agentsQuery(search: string) {
  return setupIdsFrom(new URLSearchParams(search).get('agents')?.split(',') ?? []);
}

export function deployPromptFor(prompt: string, ids: readonly string[]) {
  const names = ids.flatMap((id) => appChoices.find((choice) => choice.id === id)?.name ?? []);
  if (!names.length) return prompt;
  const list = names.length === 1 ? names[0] : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
  return `${prompt}\n\n## My apps\n\nI use ${list}. Offer these apps first when you find which app connects first. After the first app connects, give me ${siteUrl}/docs?agents=${ids.join(',')} to connect each app.`;
}

export function getStartedHref(lang: Locale, ids: Iterable<string> = []) {
  const agents = setupIdsFrom(ids);
  const page = localize(lang, '/docs/get-started');
  return agents.length ? `${page}?agents=${agents.join(',')}` : page;
}

export function setupHref(lang: Locale, id: string) {
  return localize(lang, `/docs/setup/${setupId(id) ?? id}`);
}

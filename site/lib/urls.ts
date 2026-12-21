export const siteUrl = 'https://swb.one';
export const repository = 'https://github.com/ZhehanZhang/SwB';
export const releaseTag = 'v1.1.12';
export const defaultBranch = 'main';
export const exampleSwbOrigins = ['https://swb.example.com', 'https://swb-your-team.example.net'] as const;

const exampleSwbHosts = exampleSwbOrigins.map((origin) => new URL(origin).host.replaceAll('.', '\\.')).join('|');
const exampleSwbPattern = new RegExp(`(?<![\\w./:@-])(https:\\/\\/)?(?:${exampleSwbHosts})(?![\\w@:-]|\\.[\\w-])`, 'gi');
const exampleSwbTest = new RegExp(exampleSwbPattern.source, 'i');

export function hasSwbExample(text: string) {
  return exampleSwbTest.test(text);
}

export function swbExampleParts(text: string) {
  const parts: (string | { example: string })[] = [];
  let last = 0;
  for (const match of text.matchAll(new RegExp(exampleSwbPattern.source, 'gi'))) {
    if (match.index > last) parts.push(text.slice(last, match.index));
    parts.push({ example: match[0] });
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

export function personalizeSwb(text: string, origin: string | null) {
  return origin ? text.replace(exampleSwbPattern, (_, scheme) => scheme ? origin : new URL(origin).host) : text;
}

export function promptUrl(file: string) {
  return `${siteUrl}/prompts/${encodeURIComponent(file)}`;
}

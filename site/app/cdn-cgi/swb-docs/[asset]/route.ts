import type { SearchSource } from '@/lib/docs-assets';
import { docsAssetName } from '@/lib/docs-version';
import { docsSources } from '@/lib/source';

export const dynamic = 'force-static';
export const dynamicParams = false;

const assets = new Map([...docsSources].map(([version, source]) => [docsAssetName(version, 'search'), source]));

export function generateStaticParams() {
  return [...assets.keys()].map((asset) => ({ asset }));
}

export async function GET(_: Request, { params }: RouteContext<'/cdn-cgi/swb-docs/[asset]'>) {
  const { asset } = await params;
  const source = assets.get(asset);
  if (!source) return new Response(null, { status: 404 });
  const files: SearchSource['files'] = source.files.map(({ type, path, data }) => {
    if (type === 'meta') return { type, path, data };
    const { title, description, structuredData } = data;
    return { type, path, data: { title, description, structuredData } };
  });
  return Response.json({ files });
}

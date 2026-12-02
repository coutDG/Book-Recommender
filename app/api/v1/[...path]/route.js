export const runtime = 'nodejs';
export const dynamic = 'force-dynamic';

import { cloudGet, cloudSemantic } from '../../../../lib/cloud-api';

export async function GET(request, context) {
  const { path } = await context.params;
  const pathname = `/${path.join('/')}`;
  const allowed = pathname === '/genres' || pathname === '/books/search' || pathname === '/search/semantic' ||
    /^\/books\/\d+(?:\/(?:similar|open-library))?$/.test(pathname);
  if (!allowed) return Response.json({ detail: 'Not found' }, { status: 404 });

  const url = new URL(request.url);
  if (url.search.length > 1000) return Response.json({ detail: 'Query too long' }, { status: 422 });
  if (process.env.BOOK_API_MODE === 'qdrant-cloud') return cloudGet(pathname, url.searchParams);
  const backend = process.env.INTERNAL_BACKEND_URL;
  const key = process.env.BACKEND_API_KEY;
  if (!backend || !key) return Response.json({ detail: 'Book engine not configured' }, { status: 503 });
  try {
    const response = await fetch(`${backend}/api/v1${pathname}${url.search}`, {
      headers: { 'X-API-Key': key },
      cache: 'no-store',
      signal: AbortSignal.timeout(pathname === '/search/semantic' ? 45000 : 25000)
    });
    const body = await response.text();
    return new Response(body, {
      status: response.status,
      headers: { 'Content-Type': response.headers.get('content-type') || 'application/json', 'Cache-Control': 'no-store' }
    });
  } catch {
    return Response.json({ detail: 'Book engine unavailable' }, { status: 503 });
  }
}

export async function POST(request, context) {
  const { path } = await context.params;
  if (path.join('/') !== 'search/semantic' || process.env.BOOK_API_MODE !== 'qdrant-cloud') {
    return Response.json({ detail: 'Not found' }, { status: 404 });
  }
  return cloudSemantic(request);
}

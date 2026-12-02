import searchIndex from '../app/data/search-index.json';

const collection = 'books_content_v1';
const timeout = 45000;

async function qdrant(path, body) {
  const base = process.env.QDRANT_URL?.replace(/\/$/, '');
  const key = process.env.QDRANT_API_KEY;
  if (!base || !key) throw new Error('Qdrant Cloud is not configured');
  const response = await fetch(`${base}/collections/${collection}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'api-key': key },
    body: JSON.stringify(body),
    cache: 'no-store',
    signal: AbortSignal.timeout(timeout),
  });
  if (!response.ok) throw new Error(`Qdrant request failed (${response.status})`);
  return (await response.json()).result;
}

const normalize = value => String(value || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const idNumber = value => /^\d{1,20}$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : null;

function present(point, score) {
  const p = point.payload || {};
  const isbn = p.isbn13 || p.isbn10;
  return {
    book_id: String(p.book_id || point.id), work_id: String(p.work_id || ''),
    title: p.title || '', author_names: p.author_names || '', authors: p.authors || [],
    description: p.description || '', genres: p.genres || [],
    isbn10: p.isbn10 || '', isbn13: p.isbn13 || '',
    publication_year: p.publication_year ?? null, average_rating: p.average_rating ?? null,
    ratings_count: p.ratings_count || 0, image_url: p.image_url || '',
    cover_url: isbn ? `https://covers.openlibrary.org/b/isbn/${isbn}-M.jpg?default=false` : p.image_url || '',
    ...(score === undefined ? {} : { score }),
  };
}

async function retrieve(ids, vectors = false) {
  if (!ids.length) return [];
  return qdrant('/points', { ids, with_payload: true, with_vector: vectors });
}

function denseDot(a = [], b = []) {
  let sum = 0;
  for (let i = 0; i < Math.min(a.length, b.length); i++) sum += a[i] * b[i];
  return sum;
}

function sparseDot(a, b) {
  if (!a?.indices?.length || !b?.indices?.length) return 0;
  const values = new Map(a.indices.map((index, i) => [index, a.values[i]]));
  let sum = 0;
  for (let i = 0; i < b.indices.length; i++) sum += (values.get(b.indices[i]) || 0) * b.values[i];
  return sum;
}

function json(data, status = 200) {
  return Response.json(data, { status, headers: { 'Cache-Control': 'no-store' } });
}

export async function cloudGet(pathname, params) {
  try {
    if (pathname === '/books/search') {
      const query = (params.get('q') || '').trim();
      if (query.length > 100) return json({ detail: 'Query too long' }, 422);
      const limit = Math.max(1, Math.min(50, Number(params.get('limit')) || 12));
      const offset = Math.max(0, Math.min(10000, Number(params.get('offset')) || 0));
      const q = normalize(query);
      const matches = searchIndex.filter(row => !q || normalize(row[1]).includes(q) || normalize(row[2]).includes(q));
      matches.sort((a, b) => Number(b[3]) - Number(a[3]));
      const slice = matches.slice(offset, offset + limit);
      const found = await retrieve(slice.map(row => Number(row[0])));
      const byId = new Map(found.map(point => [String(point.id), point]));
      return json({ total: matches.length, items: slice.map(row => byId.get(row[0])).filter(Boolean).map(point => present(point)) });
    }
    if (pathname === '/genres') {
      return json(['children', 'comics, graphic', 'fantasy, paranormal', 'fiction', 'history, historical fiction, biography', 'mystery, thriller, crime', 'non-fiction', 'poetry', 'romance', 'young-adult']);
    }
    const match = pathname.match(/^\/books\/(\d+)(?:\/(similar|open-library))?$/);
    if (!match) return json({ detail: 'Not found' }, 404);
    const id = idNumber(match[1]);
    if (id === null) return json({ detail: 'Invalid book ID' }, 422);
    if (match[2] === 'open-library') return json({});
    if (match[2] === 'similar') {
      const limit = Math.max(1, Math.min(30, Number(params.get('limit')) || 10));
      const [source] = await retrieve([id], true);
      if (!source) return json({ detail: 'Book not found' }, 404);
      const dense = await qdrant('/points/query', { query: id, using: 'description', limit: 200, with_payload: true, with_vector: true });
      const sparse = source.vector?.tags?.indices?.length ? await qdrant('/points/query', { query: id, using: 'tags', limit: 200, with_payload: true, with_vector: true }) : { points: [] };
      const candidates = new Map([...dense.points, ...sparse.points].filter(point => point.id !== id).map(point => [String(point.id), point]));
      const scores = [...candidates.values()].map(point => ({ point, score:
        .70 * denseDot(source.vector?.description, point.vector?.description) +
        .25 * sparseDot(source.vector?.tags, point.vector?.tags) +
        .05 * denseDot(source.vector?.genres, point.vector?.genres) }));
      scores.sort((a, b) => b.score - a.score);
      const works = new Set([source.payload?.work_id]);
      const result = [];
      for (const item of scores) {
        if (works.has(item.point.payload?.work_id)) continue;
        works.add(item.point.payload?.work_id);
        result.push(present(item.point, item.score));
        if (result.length >= limit) break;
      }
      return json(result);
    }
    const [point] = await retrieve([id]);
    return point ? json(present(point)) : json({ detail: 'Book not found' }, 404);
  } catch (error) {
    console.error('Cloud book API:', error.message);
    return json({ detail: 'Book service unavailable' }, 503);
  }
}

export async function cloudSemantic(request) {
  try {
    const body = await request.json();
    const vector = body.vector;
    if (!Array.isArray(vector) || vector.length !== 384 || vector.some(x => typeof x !== 'number' || !Number.isFinite(x))) {
      return json({ detail: 'Invalid query vector' }, 422);
    }
    const result = await qdrant('/points/query', { query: vector, using: 'description', limit: 10, with_payload: true });
    return json(result.points.map(point => present(point, point.score)));
  } catch (error) {
    console.error('Cloud semantic API:', error.message);
    return json({ detail: 'Book service unavailable' }, 503);
  }
}

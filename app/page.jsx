'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import { BorderBeam } from '../components/ui/border-beam-search';
import { CoverFlowCarousel } from '../components/ui/3-d-coverflow-carousel';

const PAGE_SIZE = 12;
let browserExtractor;

async function embedSearchText(text) {
  browserExtractor ||= import('@huggingface/transformers').then(({ pipeline }) =>
    pipeline('feature-extraction', 'Xenova/bge-small-en-v1.5', { dtype: 'q8' }));
  const extractor = await browserExtractor;
  const output = await extractor('Represent this sentence for searching relevant passages: ' + text,
    { pooling: 'mean', normalize: true });
  return Array.from(output.data);
}

async function api(path, signal) {
  const response = await fetch(path, { signal });
  const value = await response.json();
  if (!response.ok) throw new Error(value.detail || 'The book service is unavailable.');
  return value;
}

function SearchIcon() {
  return <svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><circle cx="11" cy="11" r="7.5" /><path d="m16.7 16.7 4.2 4.2" /></svg>;
}

function Cover({ book }) {
  const [failed, setFailed] = useState(false);
  const url = book?.image_url && !book.image_url.includes('nophoto') ? book.image_url : book?.cover_url;
  const missing = !url || url.includes('nophoto') || failed;
  return <div className="cover coverLarge">
    {missing ? <span aria-hidden="true">{book?.title?.slice(0, 1) || 'B'}</span> :
      <img src={url} alt={`Cover of ${book.title}`} loading="lazy" onError={() => setFailed(true)} />}
  </div>;
}

const toCarouselItem = book => ({
  bookId: book.book_id,
  tag: book.genres?.[0] || 'BOOK',
  titleLine1: book.title,
  titleLine2: book.author_names || 'Unknown author',
  desc: book.description?.slice(0, 145),
  img: book.image_url && !book.image_url.includes('nophoto') ? book.image_url : book.cover_url,
  ctaText: 'View book',
  rating: book.average_rating
});

export default function Home() {
  const [mode, setMode] = useState('catalogue');
  const [query, setQuery] = useState('');
  const [prompt, setPrompt] = useState('');
  const [search, setSearch] = useState(null);
  const [page, setPage] = useState(1);
  const [items, setItems] = useState([]);
  const [total, setTotal] = useState(0);
  const [selected, setSelected] = useState(null);
  const [similar, setSimilar] = useState([]);
  const [enrichment, setEnrichment] = useState(null);
  const [loading, setLoading] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [similarLoading, setSimilarLoading] = useState(false);
  const [error, setError] = useState('');
  const detailRequest = useRef(0);
  const carouselItems = useMemo(() => items.map(toCarouselItem), [items]);
  const similarItems = useMemo(() => similar.map(toCarouselItem), [similar]);

  useEffect(() => {
    if (!search) return;
    const controller = new AbortController();
    setLoading(true);
    setError('');
    const params = new URLSearchParams({ q: search.q, limit: String(PAGE_SIZE) });
    if (search.mode === 'catalogue') params.set('offset', String((page - 1) * PAGE_SIZE));
    const path = search.mode === 'catalogue' ? '/api/v1/books/search' : '/api/v1/search/semantic';
    (search.mode === 'semantic' && process.env.NEXT_PUBLIC_BROWSER_BGE === '1'
      ? embedSearchText(search.q).then(async vector => {
          if (controller.signal.aborted) return [];
          const response = await fetch('/api/v1/search/semantic', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ vector }), signal: controller.signal,
          });
          const result = await response.json();
          if (!response.ok) throw new Error(result.detail || 'Semantic search unavailable.');
          return result;
        })
      : api(`${path}?${params}`, controller.signal))
      .then(result => {
        if (controller.signal.aborted) return;
        setItems(search.mode === 'catalogue' ? result.items : result);
        setTotal(search.mode === 'catalogue' ? result.total : result.length);
      })
      .catch(err => { if (!controller.signal.aborted) setError(err.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [search, page]);

  function switchMode(nextMode) {
    detailRequest.current++;
    setMode(nextMode);
    setSearch(null);
    setItems([]);
    setTotal(0);
    setPage(1);
    setSelected(null);
    setSimilar([]);
    setLoading(false);
    setError('');
  }

  function submitSearch(event) {
    event.preventDefault();
    const text = (mode === 'catalogue' ? query : prompt).trim();
    if (text.length < (mode === 'catalogue' ? 1 : 3)) return;
    detailRequest.current++;
    setSelected(null);
    setSimilar([]);
    setEnrichment(null);
    setItems([]);
    setPage(1);
    setLoading(true);
    setSearch({ mode, q: text });
  }

  async function selectBook(id) {
    const current = ++detailRequest.current;
    setDetailLoading(true); setSimilarLoading(false); setError(''); setSelected(null); setSimilar([]); setEnrichment(null);
    try {
      const book = await api(`/api/v1/books/${id}`);
      if (current !== detailRequest.current) return;
      setSelected(book);
      setDetailLoading(false);
      setSimilarLoading(true);
      api(`/api/v1/books/${id}/open-library`).then(value => { if (current === detailRequest.current) setEnrichment(value); }).catch(() => {});
      const recommendations = await api(`/api/v1/books/${id}/similar?limit=10`);
      if (current === detailRequest.current) setSimilar(recommendations);
    } catch (err) { if (current === detailRequest.current) setError(err.message); }
    finally { if (current === detailRequest.current) { setDetailLoading(false); setSimilarLoading(false); } }
  }

  const value = mode === 'catalogue' ? query : prompt;
  const canSearch = value.trim().length >= (mode === 'catalogue' ? 1 : 3);

  return <main className={`minimalApp ${search ? 'hasResults' : ''}`}>
    <section className="searchPanel" aria-label="Search for books">
      <div className="modeTabs" role="tablist" aria-label="Search mode">
        <button type="button" role="tab" aria-selected={mode === 'catalogue'} className={mode === 'catalogue' ? 'active' : ''} onClick={() => switchMode('catalogue')}>Book or author</button>
        <button type="button" role="tab" aria-selected={mode === 'semantic'} className={mode === 'semantic' ? 'active' : ''} onClick={() => switchMode('semantic')}>Describe a book</button>
      </div>
      <BorderBeam size="line" colorVariant="sunset" theme="dark" duration={3.1} strength={0.65} borderRadius={18} className="searchBeam">
        <form className="minimalSearchForm" onSubmit={submitSearch}>
          <SearchIcon />
          <label className="sr-only" htmlFor="book-search">{mode === 'catalogue' ? 'Book or author' : 'Describe a book'}</label>
          <input id="book-search" value={value} onChange={event => mode === 'catalogue' ? setQuery(event.target.value) : setPrompt(event.target.value)} placeholder={mode === 'catalogue' ? 'Search books or authors' : 'Describe the book you want to read'} maxLength={mode === 'catalogue' ? 100 : 300} autoComplete="off" />
          <button type="submit" disabled={!canSearch || loading}>Search</button>
        </form>
      </BorderBeam>
    </section>

    {search && <section className="results" aria-label="Search results" aria-live="polite">
      {loading && <p className="statusText">Searching…</p>}
      {error && <p className="statusText error" role="alert">{error}</p>}
      {!loading && !error && items.length === 0 && <p className="statusText">No books found.</p>}
      {!loading && !error && <CoverFlowCarousel items={carouselItems} sectionLabel="" onCtaClick={item => selectBook(item.bookId)} />}
      {search.mode === 'catalogue' && !loading && total > PAGE_SIZE && <nav className="pagination" aria-label="Results pages"><button disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</button><span>{page} / {Math.ceil(total / PAGE_SIZE)}</span><button disabled={page >= Math.ceil(total / PAGE_SIZE)} onClick={() => setPage(page + 1)}>Next</button></nav>}
    </section>}

    {(detailLoading || selected) && <section className="detail" id="book-detail" aria-label="Selected book">
      <div className="detailInner">
        <button className="closeButton" onClick={() => { detailRequest.current++; setSelected(null); setDetailLoading(false); setSimilarLoading(false); }} aria-label="Close book details">Close</button>
        {detailLoading ? <p className="statusText">Loading book…</p> : <>
          <div className="detailBook"><Cover book={selected} /><div><h1>{selected.title}</h1><p className="detailAuthor">{selected.author_names}</p><p className="detailMeta">{[selected.publication_year, selected.average_rating > 0 ? `★ ${selected.average_rating.toFixed(2)}` : null, enrichment?.number_of_pages ? `${enrichment.number_of_pages} pages` : null].filter(Boolean).join(' · ')}</p><div className="genreList">{selected.genres?.map(value => <span key={value}>{value}</span>)}</div></div></div>
          <p className="description">{selected.description || 'Description unavailable.'}</p>
          {enrichment?.publishers?.length > 0 && <p className="sourceNote">{enrichment.publishers.join(', ')}</p>}
        </>}
      </div>
      {similarLoading && <p className="statusText">Finding similar books…</p>}
      {similarItems.length > 0 && <CoverFlowCarousel items={similarItems} sectionLabel="" onCtaClick={item => selectBook(item.bookId)} />}
    </section>}
  </main>;
}

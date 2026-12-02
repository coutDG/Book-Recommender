from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import re
import time
import unicodedata
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from functools import lru_cache

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from src.config import Settings
from src.store import connect_metadata, get_book, qdrant_client, search_books
from src.recommender import Recommender

logging.basicConfig(level=logging.INFO, format="%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("huggingface_hub").setLevel(logging.WARNING)
log = logging.getLogger("books")
settings = Settings()


class Book(BaseModel):
    book_id: str
    work_id: str
    title: str
    author_names: str = ""
    authors: list[dict] = Field(default_factory=list)
    description: str = ""
    genres: list[str] = Field(default_factory=list)
    isbn10: str = ""
    isbn13: str = ""
    publication_year: int | None = None
    average_rating: float | None = None
    ratings_count: int = 0
    image_url: str = ""
    cover_url: str = ""
    score: float | None = None


def present(book: dict) -> Book:
    isbn = book.get("isbn13") or book.get("isbn10")
    # Open Library returns a 1px placeholder for missing covers unless default=false.
    cover = f"https://covers.openlibrary.org/b/isbn/{isbn}-M.jpg?default=false" if isbn else ""
    return Book(**book, cover_url=cover or book.get("image_url") or "")


def normalize_title(value: str) -> str:
    value = unicodedata.normalize("NFKD", value).casefold()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


async def open_library_get(request: Request, url: str, params: dict | None = None):
    for attempt in range(3):
        try:
            delay = max(0, 1.1 - (time.monotonic() - request.app.state.open_library_last_call))
            if delay:
                await asyncio.sleep(delay)
            request.app.state.open_library_last_call = time.monotonic()
            response = await request.app.state.http.get(url, params=params, follow_redirects=True)
            if response.status_code == 404:
                return None
            if response.status_code in (429, 500, 502, 503, 504):
                if attempt < 2:
                    await asyncio.sleep(0.5 * (2 ** attempt))
                    continue
            response.raise_for_status()
            return response.json()
        except (httpx.HTTPError, ValueError):
            if attempt < 2:
                await asyncio.sleep(0.5 * (2 ** attempt))
    return None


def authorize(x_api_key: str | None = Header(default=None)):
    if not settings.backend_api_key or not x_api_key or not hmac.compare_digest(x_api_key, settings.backend_api_key):
        raise HTTPException(status_code=401, detail="Unauthorized")


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.db = connect_metadata(settings.runtime_dir / "books.sqlite")
    app.state.client = qdrant_client(settings)
    app.state.recommender = Recommender(settings, app.state.client, app.state.db)
    app.state.http = httpx.AsyncClient(timeout=httpx.Timeout(5.0), headers={"User-Agent": settings.open_library_user_agent})
    app.state.inference_lock = asyncio.Semaphore(1)
    app.state.open_library_cache = {}
    app.state.open_library_lock = asyncio.Lock()
    app.state.open_library_last_call = 0.0
    app.state.rate_windows = defaultdict(deque)
    # Loaded once per worker at startup; catalogue vectors are never recomputed here.
    await asyncio.to_thread(app.state.recommender.model)
    yield
    await app.state.http.aclose()
    app.state.db.close()
    app.state.client.close()


app = FastAPI(title="Book Recommender", docs_url=None, redoc_url=None, lifespan=lifespan)
origins = [x.strip() for x in settings.allowed_origins.split(",") if x.strip()]
if origins:
    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET"], allow_headers=["X-API-Key"])


@app.middleware("http")
async def protect_requests(request: Request, call_next):
    started = time.monotonic()
    if request.method != "GET":
        return JSONResponse({"detail": "Method not allowed"}, status_code=405)
    try:
        content_length = int(request.headers.get("content-length", "0") or 0)
    except ValueError:
        return JSONResponse({"detail": "Invalid content length"}, status_code=400)
    if content_length > 1024:
        return JSONResponse({"detail": "Request too large"}, status_code=413)
    peer = request.client.host if request.client else "unknown"
    now = time.monotonic()
    window = request.app.state.rate_windows[peer]
    while window and window[0] < now - 60:
        window.popleft()
    if len(window) >= 60:
        return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429, headers={"Retry-After": "60"})
    window.append(now)
    if len(request.app.state.rate_windows) > 5000:
        for key in list(request.app.state.rate_windows):
            if not request.app.state.rate_windows[key] or request.app.state.rate_windows[key][-1] < now - 60:
                del request.app.state.rate_windows[key]
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Cache-Control"] = "no-store"
    log.info(json.dumps({"event": "request", "path": request.url.path, "status": response.status_code,
                         "duration_ms": round((time.monotonic() - started) * 1000, 1)}))
    return response


@app.get("/health")
def health(request: Request):
    try:
        request.app.state.db.execute("SELECT 1").fetchone()
        request.app.state.client.get_collection(settings.collection)
    except Exception:
        raise HTTPException(status_code=503, detail="Service unavailable")
    return {"status": "ok"}


@app.get("/api/v1/books/search", dependencies=[Depends(authorize)])
def book_search(request: Request, q: str = Query(default="", max_length=100),
                genre: str | None = Query(default=None, max_length=100),
                author: str | None = Query(default=None, max_length=120),
                limit: int = Query(default=12, ge=1, le=50), offset: int = Query(default=0, ge=0, le=10000)):
    total, books = search_books(request.app.state.db, q.strip(), genre, author, limit, offset)
    return {"total": total, "items": [present(x) for x in books]}


@app.get("/api/v1/books/{book_id}", response_model=Book, dependencies=[Depends(authorize)])
def book_detail(request: Request, book_id: str):
    if not book_id.isdigit() or len(book_id) > 20:
        raise HTTPException(status_code=422, detail="Invalid book ID")
    book = get_book(request.app.state.db, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    return present(book)


@app.get("/api/v1/books/{book_id}/similar", response_model=list[Book], dependencies=[Depends(authorize)])
def similar(request: Request, book_id: str, limit: int = Query(default=10, ge=1, le=30),
            genre: str | None = Query(default=None, max_length=100),
            author: str | None = Query(default=None, max_length=120)):
    try:
        return [present(x) for x in request.app.state.recommender.similar(book_id, limit, genre, author)]
    except KeyError:
        raise HTTPException(status_code=404, detail="Book not found")


@app.get("/api/v1/search/semantic", response_model=list[Book], dependencies=[Depends(authorize)])
async def semantic(request: Request, q: str = Query(min_length=3, max_length=300),
                   limit: int = Query(default=10, ge=1, le=30),
                   genre: str | None = Query(default=None, max_length=100),
                   author: str | None = Query(default=None, max_length=120)):
    async with request.app.state.inference_lock:
        result = await asyncio.to_thread(request.app.state.recommender.semantic, q, limit, genre, author)
    return [present(x) for x in result]


@app.get("/api/v1/genres", dependencies=[Depends(authorize)])
def genres(request: Request):
    rows = request.app.state.db.execute("SELECT DISTINCT value FROM books, json_each(books.genres) ORDER BY value").fetchall()
    return [row[0] for row in rows]


@app.get("/api/v1/books/{book_id}/open-library", dependencies=[Depends(authorize)])
async def open_library(request: Request, book_id: str):
    book = get_book(request.app.state.db, book_id)
    if not book:
        raise HTTPException(status_code=404, detail="Book not found")
    isbn = book.get("isbn13") or book.get("isbn10")
    if isbn and not re.fullmatch(r"(?:[0-9]{9}[0-9X]|[0-9]{13})", isbn):
        isbn = None
    cache_key = isbn or book_id
    cached = request.app.state.open_library_cache.get(cache_key)
    if cached and cached[0] > time.monotonic():
        return cached[1]
    try:
        async with request.app.state.open_library_lock:
            cached = request.app.state.open_library_cache.get(cache_key)
            if cached and cached[0] > time.monotonic():
                return cached[1]
            payload = await open_library_get(request, f"https://openlibrary.org/isbn/{isbn}.json") if isbn else None
            if payload:
                description = payload.get("description") or ""
                if isinstance(description, dict):
                    description = description.get("value", "")
                result = {"available": True, "title": payload.get("title"), "publish_date": payload.get("publish_date"),
                          "publishers": payload.get("publishers", []), "number_of_pages": payload.get("number_of_pages"),
                          "open_library_key": payload.get("key"),
                          "description": str(description)[:5000], "subjects": payload.get("subjects", [])[:20],
                          "author_keys": [item.get("key") for item in payload.get("authors", []) if isinstance(item, dict)],
                          "cover_url": f"https://covers.openlibrary.org/b/id/{payload['covers'][0]}-M.jpg?default=false" if payload.get("covers") else None}
            else:
                # Only accept a title/author fallback when both match our local record.
                first_author = (book.get("authors") or [{}])[0].get("name", "")
                lookup = await open_library_get(request, "https://openlibrary.org/search.json",
                                                {"title": book["title"], "author": first_author, "limit": 5,
                                                 "fields": "key,title,author_name,first_publish_year,cover_i,isbn"})
                result = {"available": False}
                for candidate in (lookup or {}).get("docs", []):
                    titles_match = normalize_title(candidate.get("title", "")) == normalize_title(book["title"])
                    authors_match = first_author and any(normalize_title(name) == normalize_title(first_author)
                                                         for name in candidate.get("author_name", []))
                    if titles_match and authors_match:
                        cover_id = candidate.get("cover_i")
                        result = {"available": True, "title": candidate.get("title"),
                                  "publish_date": str(candidate.get("first_publish_year") or ""),
                                  "open_library_key": candidate.get("key"),
                                  "authors": candidate.get("author_name", [])[:10],
                                  "cover_url": f"https://covers.openlibrary.org/b/id/{cover_id}-M.jpg?default=false" if cover_id else None}
                        break
            request.app.state.open_library_cache[cache_key] = (time.monotonic() + 3600, result)
            return result
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        return {"available": False}

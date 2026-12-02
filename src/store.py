from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from qdrant_client import QdrantClient

from .config import Settings


def qdrant_client(settings: Settings) -> QdrantClient:
    if settings.qdrant_url:
        return QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key or None, timeout=20)
    settings.runtime_dir.mkdir(parents=True, exist_ok=True)
    return QdrantClient(path=str(settings.runtime_dir / "qdrant"))


def connect_metadata(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, check_same_thread=False)
    db.row_factory = sqlite3.Row
    return db


def book_from_row(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    result = dict(row)
    result["genres"] = json.loads(result["genres"])
    result["authors"] = json.loads(result["authors"])
    return result


def get_book(db: sqlite3.Connection, book_id: str) -> dict | None:
    return book_from_row(db.execute("SELECT * FROM books WHERE book_id = ?", (book_id,)).fetchone())


def search_books(db: sqlite3.Connection, query: str, genre: str | None, author: str | None,
                 limit: int, offset: int) -> tuple[int, list[dict]]:
    # Escaped LIKE avoids interpreting user text as SQL wildcards. Bound parameters prevent injection.
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    where = ["1=1"]
    args: list[object] = []
    if query:
        where.append("(title LIKE ? ESCAPE '\\' OR author_names LIKE ? ESCAPE '\\')")
        args.extend([f"%{escaped}%", f"%{escaped}%"])
    if genre:
        where.append("EXISTS (SELECT 1 FROM json_each(books.genres) WHERE value = ?)")
        args.append(genre)
    if author:
        where.append("EXISTS (SELECT 1 FROM json_each(books.authors) WHERE json_extract(value, '$.name') = ?)")
        args.append(author)
    clause = " AND ".join(where)
    total = db.execute(f"SELECT COUNT(*) FROM books WHERE {clause}", args).fetchone()[0]
    rows = db.execute(f"SELECT * FROM books WHERE {clause} ORDER BY ratings_count DESC, title LIMIT ? OFFSET ?",
                      [*args, limit, offset]).fetchall()
    return total, [book_from_row(row) for row in rows]

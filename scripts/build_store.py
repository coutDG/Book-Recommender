"""Build local SQLite metadata and ingest existing feature vectors into Qdrant.

Run after preprocessing and embedding notebooks. Never uploads data by default.
"""
from __future__ import annotations

import gzip
import ast
import argparse
import json
import sqlite3
import sys
from pathlib import Path

import numpy as np
from scipy.sparse import load_npz
from qdrant_client import QdrantClient, models

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.config import Settings
from src.store import qdrant_client


def structured(value, fallback):
    if isinstance(value, (dict, list)):
        return value
    if not value:
        return fallback
    try:
        return ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return fallback


def build_metadata(settings: Settings) -> None:
    settings.runtime_dir.mkdir(parents=True, exist_ok=True)
    path = settings.runtime_dir / "books.sqlite"
    if path.exists():
        with sqlite3.connect(path) as db:
            if db.execute("SELECT COUNT(*) FROM books").fetchone()[0] == 100_000:
                print("Metadata already complete")
                return
        raise RuntimeError("Incomplete metadata database exists; inspect before rebuilding")
    temporary = path.with_suffix(".building")
    db = sqlite3.connect(temporary)
    db.execute("CREATE TABLE books (book_id TEXT PRIMARY KEY, work_id TEXT UNIQUE NOT NULL, title TEXT NOT NULL, author_names TEXT, authors TEXT, description TEXT, genres TEXT, isbn10 TEXT, isbn13 TEXT, publication_year INTEGER, average_rating REAL, ratings_count INTEGER, image_url TEXT)")
    with gzip.open(settings.catalogue_path, "rt", encoding="utf-8") as source:
        for line in source:
            book = json.loads(line)
            db.execute("INSERT INTO books VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                str(book["book_id"]), str(book["work_id"]), book.get("title") or "",
                book.get("author_names") or "", json.dumps(structured(book.get("authors_resolved"), [])),
                book.get("description_clean") or "", json.dumps(list(structured(book.get("genres"), {}).keys())),
                book.get("isbn10_clean") or "", book.get("isbn13_clean") or "",
                book.get("publication_year_numeric"), book.get("average_rating_numeric"),
                book.get("ratings_count_numeric") or 0, book.get("image_url") or ""))
    db.execute("CREATE INDEX books_title ON books(title COLLATE NOCASE)")
    db.execute("CREATE INDEX books_author ON books(author_names COLLATE NOCASE)")
    db.commit()
    assert db.execute("SELECT COUNT(*) FROM books").fetchone()[0] == 100_000
    db.close()
    temporary.replace(path)
    print("Metadata built:", path)


def build_vectors(settings: Settings) -> None:
    info = json.loads((settings.feature_dir / "metadata.json").read_text(encoding="utf-8"))
    ids = [str(x) for x in info["book_ids"]]
    output = settings.runtime_dir / "embeddings.npy"
    if not output.exists():
        mm = np.lib.format.open_memmap(output, mode="w+", dtype=np.float32, shape=(len(ids), 384))
        for start in range(0, len(ids), 5_000):
            end = min(start + 5_000, len(ids))
            path = settings.embedding_dir / f"embeddings_{start:06d}_{end:06d}.npz"
            with np.load(path, allow_pickle=False) as chunk:
                assert np.array_equal(chunk["book_ids"], np.array(ids[start:end]))
                mm[start:end] = chunk["embeddings"]
        mm.flush()
        del mm
    matrix = np.load(output, mmap_mode="r")
    assert matrix.shape == (100_000, 384)


def ingest_qdrant(settings: Settings, limit: int = 100_000, upload_cloud: bool = False) -> None:
    if settings.qdrant_url and not upload_cloud:
        raise RuntimeError("Remote upload requires --upload-cloud")
    if upload_cloud and (not settings.qdrant_url or not settings.qdrant_api_key):
        raise RuntimeError("Set QDRANT_URL and QDRANT_API_KEY before --upload-cloud")
    info = json.loads((settings.feature_dir / "metadata.json").read_text(encoding="utf-8"))
    ids = [str(x) for x in info["book_ids"]]
    genre = load_npz(settings.feature_dir / "genres.npz").tocsr()
    tags = load_npz(settings.feature_dir / "tags_tfidf.npz").tocsr()
    vectors = np.load(settings.runtime_dir / "embeddings.npy", mmap_mode="r")
    client = qdrant_client(settings)
    if not client.collection_exists(settings.collection):
        client.create_collection(
            collection_name=settings.collection,
            vectors_config={
                "description": models.VectorParams(size=384, distance=models.Distance.COSINE, on_disk=True),
                "genres": models.VectorParams(size=genre.shape[1], distance=models.Distance.COSINE),
            },
            sparse_vectors_config={"tags": models.SparseVectorParams()},
            on_disk_payload=True,
            hnsw_config=models.HnswConfigDiff(m=16, ef_construct=100),
        )
    else:
        collection = client.get_collection(settings.collection)
        assert collection.config.params.vectors["description"].size == 384
        assert collection.config.params.vectors["genres"].size == genre.shape[1]
    with sqlite3.connect(settings.runtime_dir / "books.sqlite") as db:
        db.row_factory = sqlite3.Row
        for start in range(0, limit, 100):
            batch_ids = ids[start:min(start + 100, limit)]
            rows = db.execute(f"SELECT * FROM books WHERE book_id IN ({','.join('?' for _ in batch_ids)})", batch_ids).fetchall()
            by_id = {r["book_id"]: r for r in rows}
            points = []
            for offset, book_id in enumerate(batch_ids):
                pos = start + offset
                row = by_id[book_id]
                sparse = tags.getrow(pos)
                payload = {"book_id": book_id, "work_id": row["work_id"], "title": row["title"],
                           "author_names": row["author_names"], "genres": json.loads(row["genres"]),
                           "author_names_list": [x.get("name") for x in json.loads(row["authors"]) if x.get("name")],
                           "publication_year": row["publication_year"], "ratings_count": row["ratings_count"]}
                points.append(models.PointStruct(
                    id=int(book_id),
                    vector={"description": vectors[pos].tolist(),
                            "genres": genre.getrow(pos).toarray().ravel().tolist(),
                            "tags": models.SparseVector(indices=sparse.indices.tolist(), values=sparse.data.tolist())},
                    payload=payload))
            client.upsert(settings.collection, points=points, wait=True)
            if (start + len(batch_ids)) % 5_000 == 0:
                print("Ingested", start + len(batch_ids), flush=True)
    count = client.count(settings.collection, exact=True).count
    assert count == limit, (count, limit)
    print("Qdrant validated:", count)
    client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=100_000)
    parser.add_argument("--upload-cloud", action="store_true", help="Upload the existing index to a private Qdrant Cloud cluster")
    args = parser.parse_args()
    if not 1 <= args.limit <= 100_000:
        parser.error("limit must be between 1 and 100000")
    settings = Settings()
    build_metadata(settings)
    build_vectors(settings)
    ingest_qdrant(settings, args.limit, upload_cloud=args.upload_cloud)

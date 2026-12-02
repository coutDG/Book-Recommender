"""Prepare a compact title/author search index and enrich cloud Qdrant payloads.

Run --index locally before deploying Vercel. Run --enrich-cloud after the
100,000-point cloud upload finishes. Never prints credentials.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from qdrant_client import QdrantClient, models

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.config import Settings


def books(settings: Settings):
    path = settings.runtime_dir / "books.sqlite"
    with sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        yield from db.execute("SELECT * FROM books ORDER BY CAST(book_id AS INTEGER)")


def write_index(settings: Settings):
    output = settings.root / "app" / "data" / "search-index.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = [[row["book_id"], row["title"], row["author_names"], row["ratings_count"]] for row in books(settings)]
    assert len(rows) == 100_000
    output.write_text(json.dumps(rows, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Search index: {len(rows):,} books, {output.stat().st_size / 1024 / 1024:.1f} MiB")


def enrich_cloud(settings: Settings):
    if not settings.qdrant_url or not settings.qdrant_api_key:
        raise RuntimeError("Set QDRANT_URL and QDRANT_API_KEY first")
    client = QdrantClient(url=settings.qdrant_url, api_key=settings.qdrant_api_key, timeout=60)
    try:
        if client.count(settings.collection, exact=True).count != 100_000:
            raise RuntimeError("Cloud collection must contain 100,000 points before enrichment")
        operations = []
        count = 0
        for row in books(settings):
            payload = {
                "description": row["description"],
                "image_url": row["image_url"],
                "isbn10": row["isbn10"],
                "isbn13": row["isbn13"],
                "average_rating": row["average_rating"],
                "authors": json.loads(row["authors"]),
            }
            operations.append(models.SetPayloadOperation(set_payload=models.SetPayload(
                payload=payload, points=[int(row["book_id"])])))
            count += 1
            if len(operations) == 100:
                client.batch_update_points(settings.collection, operations, wait=True)
                operations.clear()
            if count % 5_000 == 0:
                print(f"Enriched {count:,}", flush=True)
        if operations:
            client.batch_update_points(settings.collection, operations, wait=True)
        assert count == 100_000
        sample = client.retrieve(settings.collection, ids=[int(next(books(settings))["book_id"])], with_payload=True)
        assert sample and "description" in sample[0].payload
        print("Cloud metadata enrichment verified")
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", action="store_true", help="Build the compact Vercel search index")
    parser.add_argument("--enrich-cloud", action="store_true", help="Add display metadata to the existing cloud points")
    args = parser.parse_args()
    if not args.index and not args.enrich_cloud:
        parser.error("Choose --index or --enrich-cloud")
    settings = Settings()
    if args.index:
        write_index(settings)
    if args.enrich_cloud:
        enrich_cloud(settings)

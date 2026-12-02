from __future__ import annotations

import json
from functools import lru_cache

import numpy as np
from scipy.sparse import load_npz
from qdrant_client import models

from .config import Settings
from .store import get_book


class Recommender:
    def __init__(self, settings: Settings, client, db):
        self.settings, self.client, self.db = settings, client, db
        info = json.loads((settings.feature_dir / "metadata.json").read_text(encoding="utf-8"))
        self.ids = [str(x) for x in info["book_ids"]]
        self.row_by_id = {x: i for i, x in enumerate(self.ids)}
        self.genres = load_npz(settings.feature_dir / "genres.npz").tocsr()
        self.tags = load_npz(settings.feature_dir / "tags_tfidf.npz").tocsr()
        self.embeddings = np.load(settings.runtime_dir / "embeddings.npy", mmap_mode="r")
        assert self.embeddings.shape == (len(self.ids), 384)
        assert self.genres.shape[0] == self.tags.shape[0] == len(self.ids)
        self._model = None

    def model(self):
        if self._model is None:
            from sentence_transformers import SentenceTransformer
            self._model = SentenceTransformer("BAAI/bge-small-en-v1.5", device="cpu")
        return self._model

    def _filter(self, genre: str | None, author: str | None, exclude: str | None = None):
        must = []
        if genre:
            must.append(models.FieldCondition(key="genres", match=models.MatchValue(value=genre)))
        if author:
            must.append(models.FieldCondition(key="author_names_list", match=models.MatchValue(value=author)))
        must_not = [models.FieldCondition(key="book_id", match=models.MatchValue(value=exclude))] if exclude else []
        return models.Filter(must=must, must_not=must_not) if must or must_not else None

    def similar(self, book_id: str, limit: int = 10, genre: str | None = None,
                author: str | None = None) -> list[dict]:
        row = self.row_by_id.get(book_id)
        if row is None:
            raise KeyError(book_id)
        filt = self._filter(genre, author, book_id)
        candidates = set()
        dense = self.client.query_points(self.settings.collection, query=self.embeddings[row].tolist(),
                                         using="description", query_filter=filt, limit=200, with_payload=True).points
        candidates.update(str(point.payload["book_id"]) for point in dense)
        tag_row = self.tags.getrow(row)
        if tag_row.nnz:
            sparse = models.SparseVector(indices=tag_row.indices.tolist(), values=tag_row.data.tolist())
            found = self.client.query_points(self.settings.collection, query=sparse, using="tags",
                                             query_filter=filt, limit=200, with_payload=True).points
            candidates.update(str(point.payload["book_id"]) for point in found)
        candidates.discard(book_id)
        rows = np.array([self.row_by_id[x] for x in candidates if x in self.row_by_id], dtype=int)
        if not len(rows):
            return []
        dense_score = self.embeddings[rows] @ self.embeddings[row]
        genre_score = (self.genres[rows] @ self.genres[row].T).toarray().ravel()
        tag_score = (self.tags[rows] @ self.tags[row].T).toarray().ravel()
        scores = .70 * dense_score + .05 * genre_score + .25 * tag_score
        order = np.argsort(scores)[::-1]
        result = []
        seen_works = {get_book(self.db, book_id)["work_id"]}
        for i in order:
            book = get_book(self.db, self.ids[rows[i]])
            if book and book["work_id"] not in seen_works:
                seen_works.add(book["work_id"])
                book["score"] = float(scores[i])
                result.append(book)
                if len(result) >= limit:
                    break
        return result

    def semantic(self, text: str, limit: int = 10, genre: str | None = None,
                 author: str | None = None) -> list[dict]:
        query = "Represent this sentence for searching relevant passages: " + text
        vector = self.model().encode([query], normalize_embeddings=True)[0].tolist()
        points = self.client.query_points(self.settings.collection, query=vector, using="description",
                                          query_filter=self._filter(genre, author), limit=limit,
                                          with_payload=True).points
        result = []
        for point in points:
            book = get_book(self.db, str(point.payload["book_id"]))
            if book:
                book["score"] = float(point.score)
                result.append(book)
        return result

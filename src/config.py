from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    root: Path = Path(__file__).resolve().parents[1]
    qdrant_url: str = os.getenv("QDRANT_URL", "")
    qdrant_api_key: str = os.getenv("QDRANT_API_KEY", "")
    backend_api_key: str = os.getenv("BACKEND_API_KEY", "")
    allowed_origins: str = os.getenv("ALLOWED_ORIGINS", "")
    open_library_user_agent: str = os.getenv("OPEN_LIBRARY_USER_AGENT", "BookRecommenderResearch/0.1 (local development)")
    collection: str = "books_content_v1"

    @property
    def runtime_dir(self) -> Path:
        return self.root / "artifacts" / "runtime"

    @property
    def feature_dir(self) -> Path:
        return self.root / "artifacts" / "content_features_100k"

    @property
    def embedding_dir(self) -> Path:
        return self.root / "artifacts" / "bge_small_en_v1_5"

    @property
    def catalogue_path(self) -> Path:
        return self.root / "data" / "processed" / "catalogue_100k_processed" / "catalogue.jsonl.gz"

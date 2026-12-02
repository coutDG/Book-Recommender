"""Create Qdrant payload indexes for filterable book fields."""
from pathlib import Path
import sys

from qdrant_client import models

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.config import Settings
from src.store import qdrant_client


def main():
    settings = Settings()
    if settings.qdrant_url:
        raise RuntimeError("Remote index maintenance is disabled for this restricted dataset")
    client = qdrant_client(settings)
    try:
        for field, schema in (
            ("book_id", models.PayloadSchemaType.KEYWORD),
            ("work_id", models.PayloadSchemaType.KEYWORD),
            ("genres", models.PayloadSchemaType.KEYWORD),
            ("author_names_list", models.PayloadSchemaType.KEYWORD),
            ("publication_year", models.PayloadSchemaType.INTEGER),
        ):
            client.create_payload_index(settings.collection, field_name=field, field_schema=schema, wait=True)
            print("Indexed:", field, flush=True)
        assert client.count(settings.collection, exact=True).count == 100_000
    finally:
        client.close()


if __name__ == "__main__":
    main()

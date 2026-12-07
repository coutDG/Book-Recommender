# Book Recommender

The browser app serves a 100,000-book content-based recommender. Next.js provides the page and API proxy. A local FastAPI worker reads SQLite metadata and the saved feature matrices, and uses embedded Qdrant for candidate retrieval. The catalogue and vector index stay on this machine.

**[Open the live Book Recommender](https://book-recommender-five-pied.vercel.app/)**

## Run

```powershell
conda activate book-recommender-system
python -m pip install -r backend/requirements.txt
npm install
npm run dev
```

Open http://127.0.0.1:3000. `npm run dev` starts the Python worker and Next.js together. If the launcher cannot find your Conda Python, set `BOOK_PYTHON` to its full path.

The page starts with two search modes: **Book or author** and **Describe a book**. Results appear after a search. Selecting a book shows its details and recommendations. The UI uses the coverflow component in `components/ui/3-d-coverflow-carousel.tsx` and the BorderBeam search wrapper in `components/ui/border-beam-search.tsx`.

## Data and retrieval

These generated files are required:

```text
data/processed/catalogue_100k_processed/catalogue.jsonl.gz
artifacts/bge_small_en_v1_5/embeddings_*.npz
artifacts/content_features_100k/{genres.npz,tags_tfidf.npz,metadata.json}
artifacts/runtime/books.sqlite
artifacts/runtime/embeddings.npy
artifacts/runtime/qdrant/
```

If the runtime database and Qdrant collection need rebuilding, run `python scripts/build_store.py` after the processed catalogue and feature files are present. The notebooks document how those processed files and embeddings were made; they are not part of the running app.

Book or author lookup uses SQLite. Similar-book retrieval uses Qdrant's BGE and tag indexes to gather candidates, then scores them exactly with **0.70 BGE + 0.25 tags + 0.05 genres**. Describe-a-book search embeds the entered text with BGE and queries Qdrant's description vectors. Existing book embeddings are precomputed; BGE runs at request time only for new text queries.

## Checks

```powershell
npm run build
$env:PYTHONPATH = "."
python -m pytest -q tests
```

The current Goodreads/UCSD data is restricted to academic research. Keep the raw data, derived metadata, embeddings, and Qdrant index local unless you have confirmed the rights needed to publish them.

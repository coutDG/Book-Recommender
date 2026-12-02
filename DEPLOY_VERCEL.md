# Vercel + Qdrant Cloud deployment (no credit card)

This route uses Vercel for the Next.js UI/API and the existing Qdrant Cloud free cluster for vectors and book metadata. The Python API and a separate backend host are not used online. The local `npm run dev` flow remains available.

## 1. Finish the Qdrant data

After `python scripts/build_store.py --upload-cloud` prints `Qdrant validated: 100000`, run this in the **same PowerShell window** that holds `QDRANT_URL` and `QDRANT_API_KEY`:

```powershell
cd "C:\Users\gdeep\OneDrive\Desktop\Book Recommender"
& "C:\Users\gdeep\anaconda3\envs\book-recommender-system\python.exe" scripts\prepare_vercel_data.py --enrich-cloud
```

It adds descriptions, covers, ratings, and contributor details to the existing points without replacing their vectors. It prints progress every 5,000 books and checks a sample at the end. The 7.1 MiB `app/data/search-index.json` has already been generated for title and author search.

## 2. Deploy the website

In the project folder, use the Vercel CLI or import the folder through your preferred Vercel workflow. For the CLI:

```powershell
npx vercel login
npx vercel link
```

In the Vercel project settings, add these **Preview** environment variables:

| Name | Value |
| --- | --- |
| `BOOK_API_MODE` | `qdrant-cloud` |
| `QDRANT_URL` | Your cluster endpoint, beginning with `https://` |
| `QDRANT_API_KEY` | Your Database API key; keep it server-side |
| `NEXT_PUBLIC_BROWSER_BGE` | `1` |

Enable **Vercel Authentication → All Deployments** in the project's **Security → Deployment Protection** settings. Vercel made this available on free plans in September 2026. Only signed-in people with project access can then view the app; this is appropriate for learning with the research-only catalogue.

Then deploy a protected preview:

```powershell
npx vercel
```

The Qdrant key is read only by the Next.js server routes. Browser requests go to `/api/v1/...`; the browser never contacts Qdrant directly. The first **Describe a book** search downloads a quantized BGE model in the browser (roughly 34 MB); subsequent searches can use its cache. Book/author lookup and similar-book retrieval do not download that model.

## 3. Check the deployment

Open the Vercel URL. Search by book title, choose **View book**, and check that recommendations load. Then try **Describe a book**. If book search returns `Book service unavailable`, verify the four Production variables, the cluster endpoint, and that enrichment has finished. Redeploy after changing environment variables.

The source Goodreads dataset is marked by its authors for academic use only and no redistribution. Keep the deployment private for learning unless you have rights to make its book descriptions public.

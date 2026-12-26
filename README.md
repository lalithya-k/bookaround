# BookAround

BookAround is a FastAPI/PostgreSQL and React/Vite reading platform with peer-to-peer lending and a persistent book catalogue.

## Local setup

Configure `backend/.env` from `backend/.env.example`, create the PostgreSQL database named by that configuration, then run:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.migrations
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

In another terminal, run `npm install` and `npm run dev` from `frontend`.

## Catalogue ingestion

Open Library is the primary metadata source. BookAround stores provider data locally and never generates catalogue records with an LLM. Set `OPEN_LIBRARY_CONTACT_EMAIL` when possible so requests are identified. Without it, the importer enforces the documented anonymous rate of at most one request per second.

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.migrations
.\.venv\Scripts\python.exe -m app.catalogue.openlibrary --target 2000 --batch-size 100
```

The importer uses batched Search API requests across fiction, nonfiction, classics, self-help, science, technology, history and Indian literature. Database checkpoints retain the next page per query, so an interrupted run resumes. Source IDs and ISBN indexes make repeats idempotent. Every batch reports imported, duplicate, skipped and failed records.

Audit the stored catalogue or replay a bounded sample without network access:

```powershell
.\.venv\Scripts\python.exe -m app.catalogue.stats
.\.venv\Scripts\python.exe -m app.catalogue.openlibrary --verify-idempotency 50
```

Open Library asks applications to cache responses, avoid using its API as a high-traffic backend, identify regular traffic, and use monthly dumps for true bulk workloads. Default requests are limited to 1/second and identified requests to 3/second. See the [API guidance](https://openlibrary.org/developers/api), [data dumps](https://openlibrary.org/developers/dumps), and [licensing notes](https://openlibrary.org/developers/licensing). The Internet Archive asserts no new rights over database material but warns that underlying contributions may have jurisdiction-specific rights.

Known metadata limitations: Open Library search results supplied descriptions for about half of this initial catalogue. BookAround preserves missing values instead of fabricating content. Cover URLs are remotely hosted and may later change or disappear.

## Verification

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q -W error
.\.venv\Scripts\python.exe -m pip check

cd ..\frontend
npm run lint
npm run build
```

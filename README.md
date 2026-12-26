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

## Phase A embeddings

BookAround uses Sarvam Token Factory `embeddinggemma-2` for the semantic foundation. Inputs contain only catalogue title, authors, subjects and available description, prefixed as required by the provider. Vectors are persisted in PostgreSQL with their model/version, input format version, SHA-256 content hash and source metadata timestamp.

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.migrations
.\.venv\Scripts\python.exe -m app.discovery.pipeline --batch-size 64
.\.venv\Scripts\python.exe -m app.discovery.stats
.\.venv\Scripts\python.exe -m app.discovery.search "books about artificial intelligence" --limit 5
```

The generation command selects only missing or stale hashes, commits each provider batch independently, retries transient failures with bounded backoff and can be safely rerun after interruption. The current catalogue required about 328,123 input tokens and 70 seconds of provider time. At Sarvam's documented ₹2 per million input tokens, that is approximately ₹0.66. No local model runtime is required.

The local PostgreSQL 18.6 installation does not expose pgvector. Phase A therefore stores 768-dimensional vectors in portable `REAL[]` columns and performs exact ranking in the backend, suitable for the current 2.6k-book catalogue. The table uses about 11.17 MiB. pgvector supports PostgreSQL 15+ and can replace this exact scan on a compatible managed deployment without regenerating embeddings.

Official references: [Sarvam Embeddings API](https://docs.sarvam.ai/api/token-factory/embeddings-api), [EmbeddingGemma 2](https://docs.sarvam.ai/api/token-factory/models/embeddinggemma-2), [Sarvam chat models](https://docs.sarvam.ai/api/token-factory/chat-completions), and [pgvector](https://github.com/pgvector/pgvector).

## Phase B hybrid discovery

Authenticated clients can search the canonical catalogue through `GET /discovery/search?q=...`. The default `hybrid` mode fuses catalogue keyword and exact vector rankings with Reciprocal Rank Fusion. `keyword` and `semantic` modes are available for evaluation. Exact ISBN, exact title, exact author and strong title matches receive explicit priority before fused relevance; availability never boosts relevance or excludes a book unless `available_only`, `max_fee` or `max_distance_km` is supplied.

Supported filters are `subject`, `language`, `publication_year_from`, `publication_year_to`, `available_only`, `max_fee` and `max_distance_km`. Distance filtering uses the authenticated reader's saved location. Responses contain canonical book metadata, available-copy count/minimum fee/nearest distance, and keyword rank, semantic rank, component scores, RRF score and exact-match flags. Books with missing or stale embedding hashes remain keyword-searchable but are omitted from semantic scoring.

Run the repeatable live evaluation (six provider calls, one reused query vector per case) with:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.discovery.evaluate
```

Exact ranking over `REAL[768]` is intentionally an MVP implementation: the 2,572-book live catalogue currently takes about 0.41 seconds for keyword retrieval and 1.06/1.08 seconds for semantic/hybrid retrieval after query embedding. Provider query embedding took 0.55–0.77 seconds in the recorded run. Do not expose the ranking diagnostics unchanged as end-user explanations; they are intended for internal evaluation and the upcoming conversational-discovery backend.

## Phase C conversational discovery

Authenticated clients can call `POST /discovery/conversation` with a natural-language message:

```json
{
  "message": "Recommend thoughtful science fiction similar to Dune",
  "context": [],
  "previous_intent": null,
  "limit": 3
}
```

The response contains the validated intent, selected retrieval mode, canonical recommendations with grounded explanations, unsupported constraints and per-request LLM/retrieval/end-to-end metrics. A client may send back the returned `intent` as `previous_intent` and up to six prior user/assistant messages for a follow-up. Explicit language, subject, year, availability, distance and fee constraints are preserved unless the interpreter explicitly clears them.

Phase C uses Sarvam `sarvam-105b` through V2 Chat Completions with strict JSON-schema output. Straightforward ISBN, exact-title and exact-author searches stay on the Phase B keyword path with zero LLM calls. Conceptual and similarity requests use semantic or hybrid retrieval, followed by candidate selection. Every selected ID must exist in the retrieved set, and model evidence must exactly match candidate metadata; invalid selections are discarded and invalid evidence receives a deterministic grounded explanation.

Run the live seven-case evaluation with:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.discovery.evaluate_conversation
```

The recorded evaluation used 10 LLM calls and 13,650 total tokens across exact, thematic, similarity, Hindi, personalized, follow-up and no-result cases. Mean end-to-end latency was 3.47 seconds. The conversation API is stateless: the frontend is responsible for retaining the bounded context and validated prior intent. Official references: [Sarvam-105B](https://docs.sarvam.ai/api/token-factory/models/sarvam-105b), [Chat Completions and structured output](https://docs.sarvam.ai/api/token-factory/chat-completions), and [V2 API reference](https://docs.sarvam.ai/api-reference/chat/chat-completions-v2).

## Phase D discovery frontend

The authenticated `#/discover` route uses the Phase C API directly. It keeps the returned validated intent and at most six user/assistant turns in React state, aborts stale requests, and clears all state on reset or authenticated-user change. Results show canonical metadata and actual availability facts, then navigate through the existing book-detail and borrow flow. Internal metrics and ranking diagnostics are intentionally not rendered.

Deterministic browser verification mocks only the HTTP boundary, so it covers the SPA contract without consuming Sarvam quota:

```powershell
cd frontend
npm run test:discovery-ui
npm run lint
npm run build
```

The smoke journey covers initial and follow-up discovery, exact ISBN, Hindi rendering, unavailable books, empty results, provider failure/retry and navigation into the borrow dialog. Conversations are deliberately not persisted or synchronized across tabs/devices; refreshing or resetting starts over. Live conceptual-query latency remains bounded by the Phase C Sarvam calls and exact vector scan described above.

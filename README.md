# bookaround

A reading platform to discover books, borrow and lend locally, and remember what you read with an AI reading companion.

**Live application:** [bookaround-lovat.vercel.app](https://bookaround-lovat.vercel.app)

**Demo video:** [Coming soon — add demo video link](#demo-video)

Built for the Sarvam AI hackathon track **Read More Books and Memorize**.

## Problem and solution

Finding a book, getting a copy and keeping a reading habit often happen in separate places. Even after finishing a book, readers can lose track of the ideas that mattered to them.

bookaround connects discovery, local book sharing, a personal bookshelf and a reading community. A private AI companion helps readers reflect in their own words and revisit those reflections over time.

## Four core features

| Feature | What you can do |
| --- | --- |
| **Discover** | Search the catalogue or ask for recommendations by mood, interest or goal, with multilingual follow-ups. Results link to real catalogue books and show available copies when present. |
| **Borrow & Lend** | List physical copies, find nearby books, request and accept loans, coordinate privately, confirm handover with a PIN and track returns. Free and test-paid borrowing are supported. |
| **My Bookshelf** | Organize Want to Read, Currently Reading and Read shelves; track pages or percentage, dates and reading statistics; open each book's companion and memories. |
| **Community** | Find and follow readers, browse shared reading activity and public shelves, and publish ratings and reviews with likes and comments. Sharing is opt-in. |

**Payments operate in Razorpay test mode.** Real-money payments and lender payouts are outside this submission.

## Remember what you read

The **AI reading companion** keeps a private conversation for each bookshelf book. Readers can discuss ideas, connect them to personal experiences and try gentle recall prompts through text or voice.

**Reading Memories** automatically saves validated excerpts from meaningful reader reflections. Readers can edit, delete or browse them by book, listen to them, and return to the original excerpt. In-app reminders and guided revisits use progressively spaced review intervals to encourage recall without quizzes or grading.

Conversations and memories stay private. Memories represent the reader's recollections, not verified book facts. The companion uses catalogue metadata, reading progress, conversation context and relevant saved reflections; it has no full-book source and cannot guarantee chapter accuracy or spoiler-free answers.

## Sarvam integration

All Sarvam requests run through the backend; provider keys stay off the browser.

| Product / model | Actual use |
| --- | --- |
| Token Factory — `sarvam-105b` | Interprets discovery requests, selects recommendations from retrieved catalogue candidates, powers book conversations and identifies reader-authored excerpts for memories. Structured outputs are validated locally. |
| Token Factory embeddings — `embeddinggemma-2` | Creates 768-dimensional catalogue and query embeddings for semantic search, combined with keyword matching. |
| Speech to text — `saaras:v4` | Transcribes spoken search requests and reading reflections into editable text. |
| Text to speech — `bulbul:v4-flash` | Reads companion replies and saved memories aloud in supported languages. |
| Language identification — `text-lid` | Detects source language for reading playback. |
| Translation — `mayura:v1` | Translates playback text when the selected listening language differs from the source. |

## Stack and architecture

- **Frontend:** React 19, Vite 8, JavaScript and CSS; Vercel hosting.
- **Backend:** Python 3.13, FastAPI, Uvicorn, Pydantic and Psycopg; Railway deployment configuration.
- **Data:** PostgreSQL, SQL migrations and stored embedding arrays with exact similarity scoring.
- **Integrations:** Sarvam AI, Open Library catalogue metadata, Geoapify location search and Razorpay test checkout.

```mermaid
flowchart LR
    Reader[Browser: React / Vite] --> API[FastAPI backend]
    API --> DB[(PostgreSQL)]
    API --> AI[Sarvam: chat, embeddings, voice, translation]
    API --> Location[Geoapify]
    API --> Payments[Razorpay test mode]
    Import[Open Library importer] --> DB
```

Catalogue books and lendable physical copies are separate: a recommendation does not imply a nearby copy exists. Embeddings live in PostgreSQL arrays; no separate vector database is required.

## Run locally

### Prerequisites

- Python **3.13**, Node.js **24.x** and npm.
- A running PostgreSQL instance; **18** matches the verified project environment. The database role must be able to create the `pg_trgm` extension.
- A Sarvam API key with access and credits for the models above. Geoapify and Razorpay test credentials are needed for location search and paid-loan demos respectively.

Commands below use **PowerShell**, starting at the repository root. On macOS/Linux, use `python3.13 -m venv .venv`, `.venv/bin/python` and `cp` in place of their Windows equivalents.

### 1. Configure and start the backend

```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `backend/.env` before continuing. Create a PostgreSQL role and database matching the `DB_*` values; for example, in `psql` as an administrator, run `CREATE ROLE bookaround LOGIN;`, set its password with `\password bookaround`, then run `CREATE DATABASE bookaround OWNER bookaround;`.

| Backend variables | Configuration |
| --- | --- |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | Local PostgreSQL connection. Alternatively use `DATABASE_URL`; leave `DB_NAME` unset unless intentionally overriding the URL's database. |
| `JWT_SECRET_KEY`, `HANDOVER_PIN_SECRET` | Two distinct random secrets, each at least 32 characters. |
| `SARVAM_API_KEY` | Enables AI discovery, companion, memories and voice. |
| `GEOAPIFY_API_KEY` | Enables locality autocomplete and reverse geocoding. |
| `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` | Test key ID starting with `rzp_test_`, matching secret and a separate webhook secret. Free loans do not require checkout. |
| `CORS_ALLOWED_ORIGINS` | Comma-separated frontend origins; the example includes local development and preview origins. |

Keep `.env` files private. The examples contain placeholders only. Optional voice settings, catalogue contact details and production variables are documented in [DEPLOYMENT.md](DEPLOYMENT.md#required-environment).

```powershell
.\.venv\Scripts\python.exe -m app.migrations
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

API: `http://127.0.0.1:8000` · API documentation: `http://127.0.0.1:8000/docs` · Database readiness: `http://127.0.0.1:8000/ready`.

### 2. Start the frontend

In a second terminal, from the repository root:

```powershell
cd frontend
Copy-Item .env.example .env
npm ci
npm run dev
```

Open `http://localhost:5173` and create an account. `frontend/.env` sets `VITE_API_URL=http://127.0.0.1:8000`. All `VITE_*` values are public; never put secrets in them. The example's `BOOKAROUND_LOCAL_BUILD=1` permits local production previews; leave it unset on Vercel.

### 3. Populate a fresh catalogue

A fresh database starts empty. From `backend`, import metadata and generate embeddings:

```powershell
.\.venv\Scripts\python.exe -m app.catalogue.openlibrary --target 2000 --batch-size 100
.\.venv\Scripts\python.exe -m app.discovery.pipeline --batch-size 64
```

These commands make external requests; embedding generation uses Sarvam credits. Both jobs are resumable. Existing catalogue bundles can instead be imported using the [catalogue transfer runbook](DEPLOYMENT.md#deployment-steps-in-order). Local copies and reader activity are created in the app, not by catalogue import.

### Checks

From `frontend`, run `npm run lint` and `npm run build` (using the copied local environment). From `backend`, run `.\.venv\Scripts\python.exe -m pytest -q -W error`; database tests require a PostgreSQL role allowed to create disposable databases. Detailed browser and provider checks live in the technical reference.

## Demo video

**Placeholder:** add the final demo video URL here before submitting.

## Documentation

- [Deployment runbook](DEPLOYMENT.md): hosting, environment variables, catalogue transfer, webhook setup and release checks.
- [Technical reference](TECHNICAL.md): detailed workflows, API behavior, catalogue tooling and verification commands preserved from the previous README. Historical phase notes describe their respective milestones.
- [Product requirements](PRODUCT.md): user journeys and scope.
- [Progress and known limitations](PROGRESS.md) · [Implementation plan](PLAN.md) · [Stabilization audit](PHASE6_AUDIT.md).

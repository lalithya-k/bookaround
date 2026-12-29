# BookAround

BookAround is a FastAPI/PostgreSQL and React/Vite reading platform with peer-to-peer lending and a persistent book catalogue.

Deployment preparation: see [DEPLOYMENT.md](DEPLOYMENT.md) for ordered Railway/PostgreSQL and Vercel setup, required variables, catalogue-only transfer, provider/webhook configuration, costs and release gates. No deployment or push is authorized by these instructions. Deployment checks/results are in PROGRESS.md section 28.

Phase 6 stabilizes the implemented P2P, discovery, community, private companion, Reading Memories and voice journeys. See [PHASE6_AUDIT.md](PHASE6_AUDIT.md) for prioritized findings, fixes, measured verification, remaining limitations and the manual release rehearsal. Tested demo readiness does not imply unrestricted public-production readiness. Later phase sections below supersede earlier historical scope descriptions.

## Navigation and reading workspace

Desktop and mobile use **Home, Discover, My Bookshelf, Community, Borrow & Lend, Profile**, plus **List a book**. Existing accounts, shelves, copies, conversations, memories and transaction records are reused; this refactor adds no migration or backend contract change.

| Destination | Hash route | Contents |
| --- | --- | --- |
| Home | `#/home` | Catalogue and book details (`#/books/{book_id}`) |
| Available near you | `#/home/available` | Query-free available copies, nearest/fee sorting, free-only and distance filters; open via Overview View All |
| Discover | `#/discover` | Existing conversational discovery and catalogue entry points |
| My Bookshelf | `#/bookshelf` | Want to Read, Currently Reading, Read, progress and reading statistics |
| AI Reading Companion | `#/bookshelf/books/{book_id}` | Private book conversation, existing voice recording and response playback; open from a shelf card |
| Reading Memories | `#/bookshelf/memories?book_id={book_id}` | Private memories and playback; optional book filter, linked from the shelf and companion |
| Community | `#/community` | Following/Everyone activity feed |
| Discover readers | `#/community/readers` | Existing recommendations and username directory |
| Public reader profile | `#/community/readers/{username}` | Public shelves, public statistics, follows and connections |
| Borrow & Lend | `#/borrow-lend` | Borrowing, Lending, My copies, History, Payments and Earnings; handover/return coordination |
| Profile | `#/profile` | Private account/location settings and existing public-profile sharing controls |
| List a book | `#/lend` | Existing physical-copy listing action |

Old `#/library`, `#/community/books/{book_id}`, `#/memories` (including its book filter), and `#/readers/{username}` links replace their history entry with the canonical route. `#/community` now intentionally opens the social feed; personal reading lives in My Bookshelf. Refresh and browser back/forward preserve the current destination. Shelf visibility remains opt-in; private progress, reflections, conversations and memories remain private. Public reviews stay on canonical book details and link from the social feed.

For a manual rehearsal, add a catalogue/discovery book to My Bookshelf, update its reading status/progress, open its companion and voice controls, then follow its filtered memories link and return to the shelf. In Community, browse/follow another reader and open public books/reviews. In Borrow & Lend, inspect all six tabs and complete the existing two-reader handover/return journey. Repeat navigation on a narrow screen and open old bookmarked links. See the verification commands below; run browser suites sequentially because older scripts share default browser storage.

## Final usability and deployment review

Catalogue/detail/Discovery shelf actions now show the actual shelf status in a connected select/save control. New records use **Add to Shelf**; existing status changes use **Save Changes**, with unsaved and successful-save feedback. A shared authenticated lookup avoids one shelf request per card. Shelf status-only writes preserve existing progress, dates and visibility. Explicit Want to Read saves clear progress/dates, with UI guidance/confirmation; chats and memories remain independent.

In My Bookshelf, **Update → Save Progress** defaults to pages when the canonical total is known, and displays percentage derived from that source. Unknown totals default to percentage; existing page counts can be retained. Changing to Read completes progress; partial explicit Read submissions are rejected. Existing progress is retained for date-only edits, including precise percentages and completed-book unknown/changed editions. The database still stores pages OR percentage, not both; API `completion_percent` is derived and nullable when a total is unknown/inconsistent with saved pages. No data migration rewrites legacy entries. If your edition has a different total, choose percentage rather than altering shared catalogue metadata. A known-total percentage record shows an estimated page draft; the exact stored percentage remains until you edit progress or change format and save. Percentage-based page statistics use rounded estimates when a total is available.

Everyone excludes your own activities. Your public reader profile now includes **Recent public activity**, through authenticated `GET /community/readers/{username}/activities`, with the same sharing/current-visibility checks and pagination as the feed. Private shelf fields, reflections, conversations and memories remain excluded. Following, ratings/reviews and opt-in visibility behavior are unchanged. My copies shows the count from the actual owned-copy list, including its unavailable/unlisted rows; it updates on mutations and fresh navigation reads.

Navigation preserves relevant Home search/page extent, filters, bookshelf/Community/Borrow & Lend tabs, reader search, memory filters, Discovery drafts and scroll in memory for the current authenticated SPA session. Back/forward restores these views while fetching current data. Server responses, availability, transactions and authorization are not restored from the view store. Home reconstruction is capped at 100 fresh records; scroll waits up to eight seconds for layout and clamps if content shrinks. User interaction interrupts pending restoration. Hard reload, logout or a different token clears this view state. Discovery restores the last request as an editable draft without automatically spending another AI call.

Sign In/Create Account retain stable brand/story/form-tab alignment. Requirements appear before submission: nonblank name up to 100 characters, username 3–30 lowercase letters/digits/underscores, valid email, registration password 8–128 characters (login permits 1–128), optional location. Passwords retain spaces and Unicode. Field errors identify the failed requirement and associate it with the input. Length checks count Unicode code points like the backend; the native input allows enough UTF-16 units for 128 supplementary characters, rather than silently truncating them. Email syntax remains server-validated and authentication/duplicate-account failures retain their existing security semantics.

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q -W error
$env:BOOKAROUND_APP_URL='http://127.0.0.1:4173'
$env:BOOKAROUND_BROWSER_URL='http://127.0.0.1:9224'
.\.venv\Scripts\python.exe -m app.services.evaluate_catalogue --usability-browser
.\.venv\Scripts\python.exe -m app.services.audit_release
# Optional real Sarvam regression; makes actual provider calls using synthetic readers:
.\.venv\Scripts\python.exe -m app.services.evaluate_predeployment
```

Reports stay in ignored `logs/final-usability-browser.json`, `release-configuration-audit.json` and the existing evaluation reports. The usability evaluator uses real authenticated HTTP/PostgreSQL in a disposable database, including actual registration/login; it needs no model calls. The release audit is read-only and prints flags/file paths rather than secrets. It scans tracked UTF-8 files and built JS for configured non-placeholder secret values of at least 16 characters plus private-key headers; it is not a comprehensive secret/security audit.

**Local verification is not deployment approval.** The current built frontend still targets localhost and local configuration has no approved production HTTPS CORS origin. Rebuild with the production `VITE_API_URL`, set production origins/secrets, and verify HTTPS hosting, database TLS/backups/restore/monitoring, shared edge limits and deployed smoke tests. Razorpay remains test-mode-only; funded refunds/settlement/deployed webhook delivery are not verified. Local migrations are current through 016; this sprint adds no environment variables, dependencies or migration. Physical phones/Safari, full assistive-technology review and public-production controls remain unverified. No deployment or push was performed. See PROGRESS.md section 27 for measured results.

## Catalogue search, available copies and location refresh

Overview and List a Book use the same conservative keyword matcher as Discovery. Case and repeated whitespace are ignored; punctuation between title words becomes a matching boundary. Partial titles and bounded word typos are supported. Generic English cardinal numbers are folded for matching, so `1000 splendid suns` matches `A Thousand Splendid Suns` without a title-specific alias. Exact ISBN/title/author matches retain priority. Distinguishing symbols in `C++`, `C#`, percentages and literal underscores remain meaningful; original Unicode metadata, queries used by AI, conversation text and stored embeddings are not rewritten. No catalogue records are generated to fill gaps.

The read-only audit of 2,572 records found identical results for `Homo sapiens`, `Homo sapiens.` and `Homo:sapiens`: the literal `Simon vs. the Homo Sapiens Agenda` plus two `Sapiens` records. Literal title relevance ranks the Simon title ahead of the shorter partial-title matches; no inferred intent is claimed. `1000 splendid suns` ranks Khaled Hosseini's book first. `alchemis` finds Ben Jonson's `The Alchemist, 1612` and related subject matches; the Paulo Coelho record is stored as `O Alquimista`. Missing English aliases are a metadata/coverage issue, not permission to fabricate a title or reimport records. Exact-scan search currently suits the ~2.6k catalogue; measured audit requests were about 0.60–1.32 seconds locally, not a production latency guarantee.

Overview's unsearched shelf is selected from records with an author plus subjects or description using a daily, account/browser-session seed. Picks and pagination stay stable on navigation/reload within that session; a new session/day can vary them. Search still considers the entire catalogue. This is catalogue rotation, not AI personalization. Overview's microphone is inline beside the search input, has no language dropdown and sends `en-IN`. Multilingual AI Discovery and reading voice are unchanged. Discovery offers English and Indian-language clickable examples, rotating between visits or through More examples without animation. Provider language coverage is described in the [official Sarvam 105B documentation](https://docs.sarvam.ai/api/token-factory/models/sarvam-105b); example quality is not a universal language-quality guarantee.

List a Book searches as you type or press Enter/Search and displays selectable title/author/cover results. Selection is explicit and visible; typing a new query clears it. Enter in that search never submits a listing. Manual Book not found, fees, lending periods and pickup validation remain intact.

**Available near you → View All** browses actual available physical copies without a query. `GET /books/available?sort=nearest|fee&free_only=true&max_fee=50&max_distance_km=10&limit=20&offset=0` requires authentication and returns `items`, `has_more`, `next_offset`, `has_location`. Optional filters are independent; omit ones you do not need. Responses exclude own copies and RESERVED/BORROWED/UNLISTED states and never expose owner coordinates or exact meeting instructions. Cards show real identity, cover, public pickup area, fee and distance, and open the existing borrowing page. Book-specific borrowable copies also exclude the current reader's own copies. Availability can change after browsing; existing server-side request/acceptance checks remain authoritative.

When reader/owner coordinates are missing, browse distances are null, never zero or guessed. Nearest sorting falls back to fee if the reader has no location; unknown-distance copies sort after known distances otherwise. Radius filters exclude unknown distances. Profile links explain setup; the existing book-specific borrowing view still requires a saved reader location and owner coordinates. Existing catalogue/AI copy counts remain inventory totals, while this authenticated browse list is specifically borrowable-by-this-reader.

Location refresh is opt-in for each account in this browser. In Profile (or registration), **Use my current location**, then save, enables one refresh at the next app open when browser permission is already granted. Selecting an autocomplete locality and saving disables that opt-in and keeps the location fixed. Existing accounts default to fixed/manual. The app checks permission without prompting, uses one bounded position lookup, reuses existing reverse geocoding/update APIs and never continuously tracks or refreshes on navigation. Denied/prompt/unsupported permission APIs, timeouts or provider/network failure leave the last saved location intact. This preference is not synchronized across devices; saved account coordinates remain the existing shared profile setting.

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_catalogue_browse.py tests/test_catalogue.py tests/test_polish.py tests/test_discovery.py tests/test_conversation.py -W error
# Read-only audit of actual catalogue records; no provider calls or embedding changes:
.\.venv\Scripts\python.exe -m app.services.evaluate_catalogue
# With production preview :4173 and media-enabled Chromium debugger :9224:
$env:BOOKAROUND_APP_URL='http://127.0.0.1:4173'
$env:BOOKAROUND_BROWSER_URL='http://127.0.0.1:9224'
.\.venv\Scripts\python.exe -m app.services.evaluate_catalogue --browser
```

The browser evaluator creates/drops a separate migrated PostgreSQL database and uses real authenticated HTTP for search, listing, available copies and location persistence. Coordinates/permission/geocoding, Overview transcription and one multilingual example response are deterministic test boundaries; actual numeric/partial-title Discovery requests use the zero-AI keyword fast path. Reports are ignored `logs/catalogue-{search,browser}-evaluation.json`. Other languages and semantic discovery continue through the existing Sarvam integration; no expensive provider calls are added for recommendations or browsing. See PROGRESS.md section 26 for actual checks and limitations.

## Local setup

Configure `backend/.env` from `backend/.env.example`, create the PostgreSQL database named by that configuration, then run:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.migrations
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

In another terminal, run `npm install` and `npm run dev` from `frontend`.

Production builds now require an explicit API origin. Before any local `npm run build`/preview commands below, set `$env:VITE_API_URL='http://127.0.0.1:8000'` and `$env:BOOKAROUND_LOCAL_BUILD='1'` in that PowerShell session (or copy the frontend environment example). Hosted builds use the real HTTPS API origin and must leave `BOOKAROUND_LOCAL_BUILD` unset. Node 24.x is the deployment runtime.

For a fresh Python environment, first run `py -3.13 -m venv .venv` and `.\.venv\Scripts\python.exe -m pip install -r requirements.txt` from `backend`. PostgreSQL must be running, and the test/evaluation database role needs permission to create disposable databases. Copy `frontend/.env.example` to `frontend/.env` if the API address differs. Keep all provider/database/JWT secrets in backend environment configuration; frontend `VITE_*` settings are public build inputs.

`CORS_ALLOWED_ORIGINS` accepts comma-separated frontend origins. Defaults include localhost development (5173) and production preview (4173); set the exact approved HTTPS origins for deployment. Local auth throttling permits 20 login and 10 registration attempts per client IP per minute per process, returning 429 and `Retry-After` before expensive password work. A multi-worker/public deployment also needs shared edge limits and trusted proxy configuration. Validation errors do not echo input values, and API responses are marked `no-store`.

Registration usernames require 3–30 lowercase letters, digits or underscores; passwords require 8–128 characters, without trimming spaces or Unicode. Required names, catalogue titles and meeting details must contain meaningful non-space text. ISBN entry validates identifier format and deduplicates stored identifiers; it is not a checksum guarantee.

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

Search normalization is shared by typed/voice catalogue and discovery retrieval: Unicode NFC, lowercase, collapsed whitespace and trailing sentence punctuation. Internal punctuation and scripts remain meaningful; `C++`, apostrophes and ISBN hyphens are preserved. Original transcriptions/conversation messages are not rewritten. Discover and companion use Enter to submit and Shift+Enter for a newline, including IME protection and duplicate suppression. Listing's catalogue search uses Enter without submitting a copy. Review/comment and memory-edit textareas remain normal multiline editors.

For the full production-browser regression, start `npm run preview -- --host 127.0.0.1 --port 4173`, then launch a **disposable** Chromium with remote debugging and synthetic microphone flags as documented in the Phase 4 section. Set `BOOKAROUND_APP_URL` and `BOOKAROUND_BROWSER_URL` to those local endpoints. Run `npm run test:polish-ui`, `test:discovery-ui`, `test:bookshelf-ui`, `test:companion-ui`, `test:memories-ui` and `test:reading-voice-ui` from `frontend`. Run `python -m app.services.evaluate_social` from `backend` with `BOOKAROUND_SOCIAL_LEGACY_UI=1` for real multi-user social, P2P and location journeys against a temporary API/database. Browser scripts that mock HTTP do not replace those API/database checks or a live provider evaluation.

## Community foundation: personal bookshelf

The authenticated `#/bookshelf` route is the reader's private bookshelf. Books use the existing canonical catalogue identity and can be placed in Want to Read, Currently Reading or Read independently of physical borrowing. A reading record supports either page or percentage progress, optional start/completion dates and reusable timestamps for later companion/social work. Confirming a physical-book return automatically preserves that book in the borrower's Read history.

Authenticated API surface:

- `GET /bookshelf` (optional `reading_status` filter) and `GET /bookshelf/stats`
- `PUT /bookshelf/{book_id}` to add or move one canonical book and update progress/dates
- `DELETE /bookshelf/{book_id}` to explicitly remove the reader's record

Apply migration `010_community_bookshelf.sql` through the normal migration runner. Targeted checks are:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_bookshelf.py -W error

cd ..\frontend
npm run test:bookshelf-ui
```

The browser smoke expects a Chromium debugging endpoint at `127.0.0.1:9222` and the production preview at `127.0.0.1:4173`. Phase 1 is personal-only: public shelves, follows, feeds, ratings/reviews and notes are not implemented here. Phase 2 adds the companion below.

## Phase 2 reading companion

Open **My Bookshelf → Currently Reading (or another shelf) → Reading companion**. Each book has a private conversation that resumes after navigation or refresh. Suggested prompts adapt to inferred fiction/nonfiction metadata. Readers can discuss characters, themes, arguments, general recaps, applications and personal interpretations, including in Hindi or Telugu, without providing notes. Reflections encourage recall conversationally; there are no quizzes or grades.

The companion reuses the existing `SarvamChatService`, `SARVAM_API_KEY` and `sarvam-105b`. Every mode sends bounded catalogue metadata, current status/progress, up to three saved own-book reflections, the latest six saved exchanges and the new message. Explicit feelings in the latest reader message override earlier assistant uncertainty; uncertain book knowledge is distinct from the reader's stated experience. No name, email, coordinates or other books' chats are included. It has no external retrieval, full text or chapter mapping; confident general model knowledge can still be wrong. For unfinished books, replies avoid unsupplied plot events and decline precise chapter recaps rather than mapping page/percentage to a story event. Spoiler precautions are best effort, not a guarantee.

Apply additive migration `011_reading_companion.sql` through the normal runner. Authenticated endpoints are:

- `GET /bookshelf/{book_id}/companion`: book context, starters and latest 30 exchanges; pass `before_id` to load earlier saved exchanges.
- `POST /bookshelf/{book_id}/companion/messages`: `{ "message": "An idea stayed with me…", "request_id": "<UUID>", "expected_revision": 0 }`. Successful replies atomically save both sides. Reuse the UUID when retrying the same request; duplicate delivery returns the saved exchange.
- `POST /bookshelf/{book_id}/companion/reset`: `{ "expected_revision": 1 }`. Deletes this book's messages after the UI confirmation. Shelf/progress stay intact.

Each operation verifies JWT identity and current shelf membership. Removing a shelf book retains its private conversation for re-addition, but the conversation is inaccessible until the book is restored to that user's shelf. Reset explicitly deletes messages. Concurrent changes return 409 and require reload; provider failures do not append partial turns. Metadata/status changes while a reply is generating also invalidate that reply. The UI renders replies as plain text.

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_companion.py -W error
# Uses real Sarvam calls and a disposable PostgreSQL database; copies only selected local metadata:
.\.venv\Scripts\python.exe -m app.services.evaluate_companion

cd ..\frontend
npm run test:companion-ui
```

Browser tests use `BOOKAROUND_BROWSER_URL` (default `http://127.0.0.1:9222`) and `BOOKAROUND_APP_URL` (default `http://127.0.0.1:4173`). Their HTTP boundary is deterministic; the separate live evaluator exercises authenticated APIs, actual provider replies and persisted history across popular fiction, nonfiction, lesser-known titles and a clearly synthetic unknown-book case. Reports remain in ignored `logs/companion-evaluation.json`. Phase 3 below adds memory extraction; running companion evaluation now also triggers eligible background memory work. Phase 4 adds optional voice below; social features, notes and new retrieval pipelines remain outside these milestones.

## Phase 3 reading memories

Open **My Bookshelf → Reading Memories**, or the book-specific link in the companion. Meaningful reader reflections are automatically captured after the companion response and appear immediately, with **Memory captured · Private to you** confirmation and recent excerpts in the companion. No manual save or scheduled-revisit wait is required. You can edit/delete captured memories. Existing saved memories and older suggestions are preserved; older suggestions retain Save/Edit/Dismiss. To recover pending work, choose a book and **Find meaningful moments**. The companion and memory list poll pending extraction for up to about 72 seconds and reload on focus; a provider failure has a five-minute retry cooldown. Overview/Home no longer embeds Reading Memories.

The existing Sarvam 105B client selects up to four exact reader excerpts from a batch of up to eight new exchanges. Structured output supplies the source exchange ID, category and excerpt; the server verifies that the excerpt actually occurs in the reader's message. Short messages up to 800 characters must be preserved whole when selected so negation and attribution are retained. Assistant replies provide limited unverified context, never source evidence. Saved memories represent the reader's own recollections and interpretations, not verified book facts.

Categories are Personal reflection, Key takeaway, Character or story memory, and Interesting idea. All memories are private and stored as reusable Unicode plain `text`, with original `source_excerpt`, user/book IDs, source conversation/exchange and timestamps. Reader edits retain the original source. This format can feed future Bulbul playback without schema changes; extraction consumes persisted exchanges and is independent of text versus future voice input. No Saaras or Bulbul calls are made in this phase.

Migration `012_reading_memories.sql` adds memory and checkpoint tables. The pipeline skips very short inputs and obvious duplicates without an LLM call; the model rejects generic praise, greetings and unrelated requests that pass the inexpensive length gate. Unicode normalization, exact hashes, overlap and sequence similarity suppress duplicates within each user's book, with checks for changed negation/quantities. Successful and no-memory batches advance the checkpoint. A 90-second lease prevents concurrent extraction; provider failure leaves the cursor unchanged and sets a five-minute cooldown. Background tasks are best effort; unprocessed exchanges remain in PostgreSQL and can resume on a later companion message or the explicit recovery action. A background trigger drains up to four batches of eight exchanges; the explicit recovery action handles one batch. Model context includes at most 40 prior memories for deduplication, while server checks consider all saved memories for that book. The pre-deployment fixes require no additional migration or changes to existing memory states.

Authenticated endpoints:

- `GET /reading-memories?book_id=...&before_id=...&limit=20`: paginated private memories.
- `GET /reading-memories/books`: the reader's books, memory counts and pending exchange counts.
- `GET /reading-memories/remember?book_id=...`: up to three saved memories with `next_review_at` due; reads never advance schedules. The normal list has no due-date filter.
- `GET /reading-memories/suggestions?book_id=...`: bounded private candidates awaiting approval.
- `POST /reading-memories/{id}/decision`: `{ "decision": "save", "expected_updated_at": "..." }` (or `dismiss`) for legacy suggestions. Edited candidates keep the original excerpt; stale decisions return 409. New extraction reports actual automatically saved memories in `saved_count`; `suggested_count` remains zero for new captures.
- `GET /reading-memories/review-summary`: retained private due-count/next-date API; Overview no longer renders the full memory section.
- `POST /reading-memories/extract` with `{ "book_id": 47 }`: recover one pending batch independently of the conversation request.
- `PATCH /reading-memories/{id}` with `text`, `category`, and `expected_updated_at`: edit with concurrent-change and duplicate protection.
- `DELETE /reading-memories/{id}`: remove a memory.
- `POST /reading-memories/{id}/revisit`: `{ "scheduled": false }` starts an immediate manual revisit; true requires a due date. Returns a session UUID and book/category-aware prompt, **not the original reflection**.
- `POST /reading-memories/{id}/revisits/{uuid}/reveal`: reveal the owned original reflection.
- `POST /reading-memories/{id}/revisits/{uuid}/complete`: explicitly complete after reveal. Due scheduled sessions advance once; replayed, concurrent and manual sessions cannot repeatedly advance stages. Abandoning a revisit never advances anything.

Resetting a companion conversation retains independently saved memories and original excerpts, while clearing their deleted exchange references. Removing a shelf book also retains private memories. Deleting a memory removes its text; already processed conversations are not re-extracted to restore it. A genuinely new later message may create a new memory.

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.migrations
.\.venv\Scripts\python.exe -m pytest -q tests/test_memories.py -W error
# Live Sarvam extraction from labeled synthetic fiction/nonfiction conversations in a disposable DB:
.\.venv\Scripts\python.exe -m app.services.evaluate_memories

cd ..\frontend
npm run test:memories-ui
```

The evaluation report stays in ignored `logs/memory-evaluation.json` and measures automatic saves. Category distinctions are subjective and lexical deduplication can miss paraphrases across languages or suppress closely overlapping ideas. The prefilter admits reflections of at least 20 characters and four word-like tokens (or eight CJK characters); shorter meaningful reactions can still be missed. Small evaluations do not establish general accuracy. Memories can include plot details the reader already mentioned. There are no quizzes, flashcards, answer evaluation, complex scheduling, notifications or additional vectors.

## Phase 4 voice-based reading companion

Open a bookshelf book's **Reading Companion**. Choose a recording language, select **Record message**, then **Stop recording** (automatic stop at 29 seconds). **Cancel recording** discards it; failed transcription can be retried without recording again. Review/edit the recognized text, select **Use transcription**, then explicitly **Send message**. Existing typed drafts are preserved. This uses the same conversation persistence, Sarvam 105B context/spoiler precautions and memory-extraction hook as typed messages; recording never sends a message automatically.

Each saved companion response and Reading Memory has **Listen**, pause/resume, stop and replay. One shared **Listen in** preference applies to both modules and automatic playback. Different-language text is translated before synthesis; changing language invalidates browser audio and stops previous playback. **Automatically listen to new replies** is off by default and applies only to new successful replies, not loaded history. Browser autoplay blocking produces a manual-playback notice. Starting another playback or a recording stops other playback. Translation/provider failures show an error with manual retry and never silently play English.

### Verified Sarvam contracts (official documentation checked 2026-12-27)

- **Saaras:** explicitly `saaras:v4`, `POST https://api.sarvam.ai/speech-to-text`, multipart `file`, `model`, `mode=transcribe`, `language_code`; server-only `api-subscription-key`. REST accepts up to 30 seconds. Provider formats include WAV, MP3, AAC, AIFF, OGG/Opus, FLAC, MP4/M4A, AMR, WMA and WebM; raw PCM requires mono 16 kHz 16-bit. This reading-companion endpoint deliberately accepts only verifiable mono 16-bit 16 kHz PCM WAV, at most 5 MiB. The browser decodes its MediaRecorder WebM/MP4 locally and converts to WAV; the server validates header/frame bytes and duration and reconstructs only those validated PCM frames before forwarding. No FFmpeg or speech SDK dependency is needed. The pre-existing catalogue voice endpoint is preserved.
- **Language identification/translation:** authenticated backend `POST https://api.sarvam.ai/text-lid` with `input` (first 1,000 characters) determines dominant source language; ambiguous/unsupported results fail safely. Same-language text bypasses translation. Otherwise `POST https://api.sarvam.ai/translate` uses explicit `mayura:v1`, `input` chunks of at most 1,000 characters, `source_language_code`, `target_language_code`, `mode=formal`, `output_script=fully-native`. Originals stay unchanged. Identification, translations and audio are cached per reader/content/target/model/config; no extra LLM or retrieval is involved. [Official identification](https://docs.sarvam.ai/api-reference/text/identify-language) and [translation contract](https://docs.sarvam.ai/api-reference/text/translate-text).
- **Bulbul:** explicitly `bulbul:v4-flash` (not legacy default v3), `POST https://api.sarvam.ai/text-to-speech`, JSON `text`, correct target `language_code`, `model`, `speech_sample_rate=16000`, `output_audio_codec=wav`. Text already translated into the requested language is chunked to at most 2,400 characters (REST maximum 2,500), then PCM chunks are joined into one track. Translation expansion may require more chunks than the original text. Blank `SARVAM_TTS_SPEAKER` uses the documented compatible v4 default `shubh_enhi_ads`; v3 short names are not v4 personas. WAV output remains fixed at mono 16-bit/16 kHz.
- **Languages:** transcription supports `en-IN`, `hi-IN`, `bn-IN`, `kn-IN`, `ml-IN`, `mr-IN`, `od-IN`, `pa-IN`, `ta-IN`, `te-IN`, `gu-IN`, `as-IN`, `ur-IN`, `ne-IN`, `kok-IN`, `ks-IN`, `sd-IN`, `sa-IN`, `sat-IN`, `mni-IN`, `brx-IN`, `mai-IN`, `doi-IN`, plus `unknown` for detection. Translated playback supports English, Hindi, Bengali, Gujarati, Kannada, Marathi, Punjabi, Tamil, Telugu, Malayalam and Odia. Unsupported source/target language detection fails explicitly; code-mixed/romanized text and closely related languages may be misidentified. English/Hindi/Telugu have live translated-output smoke coverage, not a universal language-quality guarantee.
- **Pricing:** documented PAYG estimates exclude taxes: STT ₹0.49/minute, v4 Flash TTS ₹2/1,000 characters, Mayura ₹2/1,000 input characters, language identification ₹0.35/1,000 characters. Configure `SARVAM_STT_INR_PER_MINUTE`, `SARVAM_TTS_INR_PER_1000_CHARS`, `SARVAM_TRANSLATE_INR_PER_1000_CHARS` and `SARVAM_LID_INR_PER_1000_CHARS` for the account plan. Failed/pending attempts are conservative estimates, not invoices.

Official sources: [Saaras model](https://docs.sarvam.ai/api/api-guides-tutorials/models/saaras), [transcription REST reference](https://docs.sarvam.ai/api-reference/speech-to-text/transcribe), [Bulbul model](https://docs.sarvam.ai/api/api-guides-tutorials/models/bulbul), [synthesis REST reference](https://docs.sarvam.ai/api-reference/text-to-speech/convert), [v4 persona catalogue](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/voices) and [current pricing](https://www.sarvam.ai/api-pricing).

The official [language guide](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/how-to/set-the-language) confirms that any v4 persona accepts every supported language; the persona's language tag is not a restriction. Language-specific personas are a quality recommendation, not required for API compatibility.

### Authenticated API, privacy and usage

Apply additive migration `013_reading_voice_usage.sql` with the normal migration runner. Keep `SARVAM_API_KEY` exclusively in `backend/.env`, never a `VITE_` variable. No new service or dependency is required.

- `POST /reading-voice/transcribe`: multipart `file`, `book_id`, optional `language_code=en-IN` and optional `memory_id`. Requires the owned shelf book, or an owned approved memory matching both IDs for a revisit after shelf removal. Returns `transcript`, detected `language_code` and validated `duration_seconds`. It does not create a conversation exchange.
- `POST /reading-voice/synthesize`: `{ "source_kind": "exchange", "source_id": 123, "language_code": "en-IN" }`, or `source_kind=memory`. The server resolves only this reader's saved assistant response/current memory text; it never trusts client-supplied playback text. Companion playback also requires current shelf membership. Returns base64 WAV, content type, provider call count and cache-hit indication. Memory playback remains available after shelf removal, like the independently saved memory itself.
- `GET /reading-voice/usage`: only the authenticated reader's lifetime aggregates by operation/model: attempted calls, seconds or characters, mean provider-operation latency, failed/pending attempts and estimated INR. Cache hits/replay make no provider call and add no charge. Metadata-only reservations are serialized in PostgreSQL to cap each reader at 12 provider attempts/minute, including failures and long-response chunks. No automatic paid retries are made. Failed/pending attempts are conservatively included in estimates, not represented as confirmed billing.

Raw recordings are read, canonicalized, forwarded and closed, not persisted by BookAround. Browser buffers are released after transcription, cancel or unmount; failed recognition retains the temporary WAV only for explicit retry. Cancelling an already uploaded request cannot guarantee cancellation of provider work/billing. Sarvam's own data handling remains subject to its policies. No speech text/audio is stored in the usage ledger. Synthesized audio is cached only in process memory for 15 minutes (32 MiB/128-chunk cap), keyed by reader/source/text hash/language/model/persona. Concurrent requests by the same reader coalesce in one process, and successful chunks can be reused after a later chunk fails. Every request rechecks source access before the cache; edits change its hash and deletion/removal prevents subsequent access. Browser replay uses its existing object URL; URLs are revoked on component teardown/content change. Cache is intentionally not shared across workers/restarts; this is a demo-scale bound, not distributed cost control.

### Verification and manual demo

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_reading_voice.py tests/test_voice.py -W error
# Opt-in: real billed English/Hindi/Telugu translation -> TTS -> autodetected STT.
.\.venv\Scripts\python.exe -m app.services.evaluate_reading_voice

cd ..\frontend
npm run lint
npm run build
npm run preview -- --host 127.0.0.1 --port 4173
# In another terminal with a Chrome remote-debugging endpoint:
npm run test:reading-voice-ui
```

The browser smoke uses real Chromium MediaRecorder/WebAudio PCM conversion and HTML audio playback with deterministic HTTP fixtures; launch Chrome with `--headless=new --remote-debugging-port=9222 --use-fake-ui-for-media-stream --use-fake-device-for-media-stream` and a disposable profile. It covers permissions/cancellation, recognition failure/retry, transcript editing/shared send, default-off and opt-in autoplay, speech failures, playback controls/cache, memory playback, unsupported-browser fallback and 390px layout. It does not claim real microphone/speaker hardware or Safari/mobile-device verification. The separate live evaluator sends the same original English reflection to English/Hindi/Telugu playback, including a saved-memory source, then uses Saaras **without a language hint** to check actual spoken-language detection/transcription. Ignored `logs/reading-voice-evaluation.json` contains text/metrics and `logs/reading-translation-{en,hi,te}-IN.wav` contains only the synthetic output for human audition. No user recording is retained. This round trip is stronger than HTTP status alone, but does not establish accent/naturalness or replace physical-speaker review.

For a manual check, run backend/frontend, sign in, open a shelf book, record an English or Hindi reflection, edit/use/send it, listen/pause/replay the response and a saved memory, then deny microphone permission and confirm typing still works. HTTPS or localhost is required for microphone access. Autoplay policies, device codecs and language/voice quality vary. Speech failures never disable text chat or memory management. No realtime streaming, continuous listening, cloning, retrieval, new vectors or complex audio infrastructure is implemented.

## Natural retention: setup and immediate demo

Apply `016_reading_retention.sql` through `python -m app.migrations`. It adds suggestion lifecycle, `next_review_at`, `review_count`, `review_stage`, private revisit sessions and persisted conversation mode; it reuses `last_revisited_at` as the last explicitly completed revisit. Existing memories remain saved, text/provenance unchanged, initialized to one day after their last revisit or creation. Older memories may therefore already be due. No application records or timestamps need demo edits.

Discuss is the free-form default; Recall gently invites what the reader remembers, Reflect explores personal meaning, and Revisit returns to earlier reflections. Every mode can use up to three saved memories from the same private book. Messages accept optional `mode=discuss|recall|reflect|revisit`; existing clients default to Discuss. UUID retry identity includes mode. Current progress and unfinished-book safeguards still override old conversation/memory context. Replies favor 40–100 words, not a hard word cap. Markdown uses `react-markdown` with raw HTML skipped, a small element allowlist, no images, and HTTP(S)-only links. No model-supplied HTML is executed. The Vite 8 security patch is included; no new backend/provider SDK is needed.

New saves are due after **1 day**; explicit due scheduled completions then schedule **3, 7, 14, and 30 days**, with 30 repeated thereafter. Dates are calculated from completion, not calendar reminders. Revisit now works immediately, even when due, and does not change the stage/count/next date. Only explicit completion updates the last-visited timestamp. A captured due-date snapshot plus row locking makes repeated/concurrent completions safe. There is no background scheduler, correctness grading, flashcard or push notification.

Complete demo, without waiting or changing timestamps:

1. Sign in, add a catalogue book to **My Bookshelf**, set **Currently Reading**, and optionally update progress. Open **Reading Companion**.
2. Leave Discuss selected or choose **Reflect**. Send your own substantive reflection, for example: “The uncertainty in this story reminds me of choosing a new job. I keep thinking about how hard it is to move forward without knowing whether a choice will work out.” Text or reviewed microphone input uses the same pipeline.
3. After the saved reply, wait briefly for **Memory captured · Private to you** and expand **Recent Reading Memories** to see your words. Nothing is published. No Save action is needed. If no moment is selected, continue naturally; selection is best effort, not a promise on every turn. **Find meaningful moments** recovers pending batches after transient failures (five-minute provider-failure cooldown).
4. Open the book's **Reading Memories** link. The automatically captured memory is visible immediately under **Your Reading Memories** with its first upcoming date. Try editing or listening. Choose the single **Listen in** language preference: English, Hindi or Telugu. Select **Listen**, pause/stop/replay; changing target language prepares translated audio instead of reusing English.
5. Select **Revisit now**. Only the book and reflection prompt appear in the dialog. Type a response, or record/review/use a transcript, or choose **Reveal original reflection** without answering. There is no evaluation. Reveal shows your saved reflection; edited memories retain their original source words in a disclosure.
6. Select **Complete revisit**. The UI confirms that the scheduled date is unchanged for this immediate manual revisit. Then **Continue in Reading Companion** transfers the saved reflection and optional response into an editable, unsent Revisit-mode draft. Explicitly send it if you want it persisted; leaving/reloading the draft does not save it. A book removed from the shelf must be added back before continuing its companion; memory revisit/recording/playback still work independently.
7. Stay in **My Bookshelf → Reading Memories**. When genuinely due, Remember This? offers **Start scheduled revisit**; reveal and explicit completion advance once to the next interval. Do not change timestamps to simulate this—automated tests use an injected clock to verify all stages. You can rehearse the entire recall/reveal/complete/continue experience today using Revisit now. Overview/Home has no full memory section.
8. Optionally delete a captured memory, repeat the same reflection to check deduplication, send a greeting, and sign in as another reader to confirm private content is absent. Existing social visibility preferences never publish conversations or memories.

Production browser regression with real local API/PostgreSQL and deterministic provider boundaries (creates/drops a separate database, no changed review timestamps):

```powershell
cd backend
$env:BOOKAROUND_APP_URL='http://127.0.0.1:4173'
$env:BOOKAROUND_BROWSER_URL='http://127.0.0.1:9222'
.\.venv\Scripts\python.exe -m app.services.evaluate_retention
# Actual Sarvam chat/extraction through the production browser (synthetic revisit STT):
$env:BOOKAROUND_RETENTION_LIVE='1'
.\.venv\Scripts\python.exe -m app.services.evaluate_retention
Remove-Item Env:BOOKAROUND_RETENTION_LIVE
# Actual Sarvam context -> automatic extraction -> persisted API visibility, UUID retries/isolation:
.\.venv\Scripts\python.exe -m app.services.evaluate_predeployment
.\.venv\Scripts\python.exe -m pytest -q -W error
cd ..\frontend
npm run lint
npm run build
npm audit
```

See PROGRESS.md sections 24–25 for measured quality, latency/cost and verification limits. The pre-deployment task authorizes a local commit only; do not push or deploy without separate authorization. Real provider interpretation, book facts, source-language detection and translation are fallible: unsupported/misidentified languages fail where detectable, but the app cannot certify every spoken word. A conservative guard removes the observed English numeric-progress plot-guess pattern, not every possible spoiler or factual error. Confirm actual physical-speaker English/Hindi/Telugu quality using the generated synthetic WAVs before a public demo.

## Phase 5 community social features

Community opens **Community feed**, with **Discover readers** and **My reader profile** links. Personal reading tools now live in **My Bookshelf**. “Public” means visible to other signed-in readers, not an unauthenticated internet profile. The private account page remains separate from the public reader profile.

In **Profile**, edit your optional public bio and opt into sharing future public reading activities. Each existing shelf card has **Make public / Make private**; public profiles show only book identity/status and statistics over public entries, not private totals, progress or dates. Existing and new shelf entries are private by default. Activity sharing starts off. Making a shelf entry public does not retroactively publish its history. Only subsequent public status transitions/additions are eligible for the feed, including an opted-in public book's confirmed loan return. Repeated PUTs and progress/date-only changes create no activity.

Book details now provide one independent integer 1–5 rating and optional review (2,000 characters) per reader/book. Save privately by default, or explicitly publish it. Reviews can be edited/deleted and do not require borrowing or shelf membership; shelf removal does not delete them. Public aggregates count only published ratings. Public reviews support idempotent likes and comments (1,000 characters); comment authors can delete their own contributions. User text is rendered as text, not HTML, and public reviews/comments can contain spoilers. Neither private chats nor memories are automatically copied into reviews.

Following/Everyone feeds and public shelves/reviews/comments/connections/directories use bounded keyset pagination (default 20, max 50). Feed cards link to reader profiles and canonical book details. Turning activity sharing off withdraws existing feed history; turning it on does not restore it. Making a shelf entry private withdraws its reading activities; making a review private hides it, its interactions and feed publication. A later explicit review republication can create a new post. Private reviews retain their likes/comments for a possible republication; deleting a review removes its likes/comments/feed publications. Privacy changes affect subsequent reads, not content already viewed/cached by another reader; refresh is manual, not real-time.

Reader recommendations rank overlap with the requesting reader's existing shelf, using only other readers' public books and catalogue subjects. They exclude the reader and already-followed accounts. No shared evidence gives an honest empty state plus username browsing; no locations, LLM calls, embeddings or new recommendation services are used.

### Storage and authenticated API

Apply `014_community_social.sql` and `015_comment_duplicate_key.sql` with the normal migration runner. They extend `users` with bio/activity preferences and existing `user_book` with a visibility flag, and add follows, independent reviews, likes, comments and minimal activity references. Legacy `user_book.rating` values are copied into private `book_review` rows; the original column is retained as a read-only archive, not a second active rating source. Discovery reads the new canonical review ratings. Explicit review deletion also clears any corresponding legacy archived value. The obsolete legacy rating-versus-shelf-status check is removed, without deleting a shelf or rating: readers can rate any catalogue book independently of its shelf status. Comment duplicate checks use a compact database fingerprint so 1,000-character Unicode comments do not exceed B-tree key byte limits. No dependencies or environment secrets are added.

All `/community` endpoints require a bearer token, derive identity on the server and expose allowlisted social fields only:

- `GET/PUT /community/me`: own bio and activity-sharing preferences.
- `GET /community/readers?q=...` and `GET /community/recommendations`: username directory and shared-book/subject matches.
- `GET /community/readers/{username}` and `.../books`: public profile, counts/statistics and public-only shelf.
- `GET .../connections?kind=followers|following`, `PUT/DELETE .../follow`: public connections and idempotent follow/unfollow (self-follow rejected).
- `GET /community/feed?scope=following|everyone`: eligible public activity. Pass `before_id`/`limit` to paginated endpoints; responses contain `items`, `has_more` and `next_cursor`.
- `PATCH /bookshelf/{book_id}/visibility` with `{ "is_public": true }`: owner-only visibility update, without overwriting progress. Existing shelf PUT also accepts optional `is_public`; omission preserves an existing entry's visibility.
- `GET /community/books/{book_id}/reviews` and `.../my-review`: public list/aggregate and independent owner-only draft. `PUT .../review` accepts `rating`, optional `text`, `is_public` and `expected_updated_at` from the last saved review. New duplicates/stale edits receive 409 rather than overwriting; stale editors cannot recreate a deleted review. `DELETE .../review` deletes only the authenticated reader's review.
- `PUT/DELETE /community/reviews/{review_id}/like`: one like per reader/review. `GET/POST .../comments` uses text plus a client UUID `request_id` for safe retries; repeated identical normalized comments are rejected. `DELETE .../comments/{comment_id}` is author-only, including after the parent becomes private.

Database constraints and transactions enforce uniqueness and ownership-bound mutations. Publication/withdrawal triggers cover all shelf writers and serialize with activity preferences, while feed reads recheck current public flags. Social projections never include emails, precise locations, payments/loans, AI conversations, reading memories, personal reflections or exact reading progress/dates. Profiles/follow connections themselves are community-visible. This MVP has no moderation/report/block workflow, social anti-spam throttling, per-post editor, notifications, clubs or direct messaging; review before opening it to an untrusted public audience.

### Verification and two-reader demo

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_social.py tests/test_bookshelf.py tests/test_conversation.py tests/test_migrations.py -W error
# With a production preview and local Chrome debugging endpoint running:
$env:BOOKAROUND_BROWSER_URL='http://127.0.0.1:9222'
$env:BOOKAROUND_APP_URL='http://127.0.0.1:4173'
# Optional: include existing real P2P and location browser journeys in the isolated DB.
$env:BOOKAROUND_SOCIAL_LEGACY_UI='1'
.\.venv\Scripts\python.exe -m app.services.evaluate_social
```

The evaluator creates a uniquely named PostgreSQL database, migrates a synthetic pre-Phase-5 rating privately, starts a temporary localhost API, and runs two authenticated Chromium tabs against real HTTP/PostgreSQL. It checks profile privacy, follows, cross-reader feed updates, 20-item pagination, ratings/edit/delete, likes/comments ownership, safe text rendering, aggregate privacy, visibility withdrawal, recommendations and 390px layouts. Short-lived synthetic test tokens are passed through process environment and the isolated browser profile, never written to reports. It always stops its temporary API and drops the database; application data is not reused or modified. The optional legacy test adapter redirects only browser-test HTTP to this local fixture API. Geocoding/voice boundaries in those older P2P/location tests remain deterministic; no speech/AI calls are needed. `npm run test:social-ui` is the evaluator's internal browser entry and requires its fixture environment, not a standalone mock test.

Reports/screenshots are in ignored `logs/social-browser-evaluation.json`, `social-profile-mobile.png` and `social-reviews-mobile.png`. For a manual demo, sign in as Alice, opt into sharing and make one shelf book public; change its status. As Bob, find/follow Alice, check Following/Everyone, publish a review, and have Alice like/comment. Edit/delete Bob's review and make Alice's entry private; refresh Bob's feed/profile to confirm withdrawal. Keep another entry private and confirm it never appears. Existing companion, memories and voice remain private and independent.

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

## Discovery quality and live evaluation

Broad requests such as mood, personal goals or exploring reading options are valid discovery inputs. The interpreter returns `soft_preferences`, `exploratory`, `response_language` and `explicit_constraints` alongside the existing intent. Inferred genres/interests are retrieval hints; explicit subject/language/year/availability/fee/distance constraints are enforced by the existing retrieval service. Prior clients' populated mandatory fields remain compatible.

Successful conversation responses add `outcome` (`recommendations`, `no_results`, `clarification`, `weak_matches`, or `degraded`) and `notices`. A missing ISBN returns no-results rather than unrelated semantic matches. Unresolved references can request clarification; a vague mood or absent history does not require one. Selection outages can return labeled catalogue retrieval matches, while interpretation failures return HTTP errors with `provider_failure`, `invalid_model_response` or `provider_configuration` codes. Invalid filters are repaired once, then rejected if they still cannot be validated.

Run the real 30-query comparison with the API, Vite and Chrome debugging endpoint running. These calls use the configured Sarvam account; they do not regenerate stored embeddings or write application records:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.discovery.evaluate_quality --phase quality-check --browser
# Re-audit a complete saved run without more provider calls:
.\.venv\Scripts\python.exe -m app.discovery.evaluate_quality --phase quality-check --rescore-only
```

Reports and screenshots are written to ignored `logs/`. Phase labels identify checkpointed runs: rerunning the same label resumes missing cases, while a new label performs a fresh evaluation. The browser authenticates using a short-lived test token in process memory and exercises the real UI/API. The API evaluation uses existing readers with and without history; no names, emails or tokens are written to the report.

The evaluation measures recommendation coverage, unnecessary clarification, metadata-term relevance, exact/explicit constraint adherence, canonical metadata and evidence membership, and request latency. Metadata-term relevance is a coarse proxy, not a human judgment of literary fit; missing recommendations score zero. Grounding checks canonical facts and evidence membership, not full semantic entailment of every explanation. Prompt/schema compatibility is live-tested against the existing [Sarvam V2 contract](https://docs.sarvam.ai/api-reference/chat/chat-completions-v2); language-code regex validation runs locally because the provider rejects that JSON-schema pattern. Intent generation has a 2,200-token limit and one compact-response retry using documented JSON-object mode plus the same local schema validation; provider-reported truncation can raise that retry budget to at most 4,400 tokens. Explicit filter validation still fails safely if interpretation cannot be repaired.

The recorded 30-query comparison improved recommendation coverage from 18/26 to 26/26 expected recommendation cases, unnecessary clarification from 7/30 to 0/30, and the metadata relevance proxy from 66.7% to 94.4%. All 101 final returned books passed canonical/evidence checks. Coverage includes 23 tentative matches and one labeled retrieval fallback. Mean latency increased from 3.27 to 5.50 seconds (p95 5.01 to 9.15 seconds); one restrictive language request failed safely rather than bypassing its filters. See [PROGRESS.md](PROGRESS.md#16-conversational-discovery-quality-refinement-2026-12-26) for the complete results and limitations.

# BookAround — Implementation Plan

## 1. Delivery contract

Deliver the four pillars defined in PRODUCT.md in three implementation days (December 25–27), then refine and submit December 28–29. Follow AGENTS.md. PRODUCT.md is the source of truth for scope; this document defines sequence and gates. Update PROGRESS.md after each milestone. Do not silently drop P0 requirements. Raise tradeoffs early. The schedule is a target, not a guarantee.

## 2. Starting point (historical, not verified against current checkout)

Earlier project discussions describe FastAPI, psycopg, PostgreSQL and React/Vite; `app/main.py`, `database.py`, `routers/{users,books,copies,borrows}.py`, Pydantic schemas and `utils/distance.py`. Existing work includes POST /users, POST /books (ISBN upsert), POST /copies, GET /books (search/pagination), GET /books/{book_id}, GET /books/{book_id}/copies, borrow request/accept/reject/activate/return logic, CORS and a basic frontend book-list integration. Distance and availability filtering were discussed; verify what actually exists. Do not assume endpoints or migrations work merely because they were discussed.

### First 30–45 minutes — audit and unblock
- [ ] Inspect repository, Git status, dependency manifests, schema/migrations, routes, frontend pages and environment requirements.
- [ ] Start database, backend and frontend; exercise existing routes and record baseline failures.
- [ ] Create/update PROGRESS.md with verified functionality, partial functionality, missing work and blockers.
- [ ] Identify minimal schema changes and reuse existing book/copy/borrow identities; do not rewrite working code or introduce an ORM solely for convenience.
- [ ] Confirm payment provider sandbox access, catalog source, Sarvam credentials and documented model capabilities. Request owner decisions only where blocking.
- [ ] Establish a repeatable local startup and seed process; keep secrets out of Git.

## 3. Day 1 — P2P borrowing (Dec 25)

Timebox: remaining hours today; aim for one working vertical slice first, then close gaps. Do not spend the day redesigning the backend.

## 3A. Day 2 catalogue foundation (completed Dec 26)

- [x] Preserve canonical book IDs and physical-copy/loan relationships through additive migration `008_persistent_catalogue.sql`.
- [x] Add normalized authors, descriptions, subjects, ISBN-10/13, covers, languages, external identity and source provenance with uniqueness and search/availability indexes.
- [x] Implement a resumable, throttled, retrying, idempotent Open Library batch importer across eight planned categories.
- [x] Persist 2,505 unique Open Library books; merge/skip 895 duplicate source/ISBN matches without committing raw data.
- [x] Integrate paginated catalogue search, metadata-rich details, cover fallback, local-copy counts, lender catalogue selection and controlled manual add.
- [x] Verify bounded replay idempotency, metadata completeness, migration compatibility, P2P regression, frontend lint and production build.
- [ ] Implement embeddings, semantic retrieval and personalized/AI discovery in a later approved milestone.

## 3B. Day 2 Phase A semantic foundation (completed Dec 26)

- [x] Verify current Sarvam capabilities: `sarvam-105b` is the current 128K-context flagship LLM; deprecated Sarvam-M is unavailable; `embeddinggemma-2` is the current serverless embeddings model.
- [x] Evaluate hosted EmbeddingGemma 2 against local multilingual-E5-small and multilingual MiniLM deployment trade-offs.
- [x] Verify PostgreSQL 18.6 compatibility and local pgvector availability. The server version is compatible, but the `vector` extension is not installed/available locally.
- [x] Add migration `009_book_embeddings.sql` with model, version, input version/hash, dimensions, source metadata timestamp, token accounting and transactional uniqueness.
- [x] Generate grounded document inputs from title, authors, subjects and description with the provider-required retrieval prefix.
- [x] Implement bounded batch/retry generation, missing/stale selection, resumability, idempotent upsert, coverage reporting and exact retrieval audit tooling.
- [x] Persist current embeddings for 2,572/2,572 books and verify no-op replay, multilingual retrieval quality, storage, runtime and duplicate prevention.
- [x] Deliver user-facing hybrid retrieval, grounded conversational discovery and responsive frontend integration in Phases B–D.

## 3C. Day 2 Phase B hybrid retrieval (completed Dec 26)

- [x] Add a reusable backend retrieval service with keyword-only, semantic-only and hybrid modes over canonical books.
- [x] Fuse ranked lists with Reciprocal Rank Fusion while explicitly prioritizing exact ISBN, title and author matches and strong title matches.
- [x] Validate stored input hashes at retrieval time so missing/stale vectors are skipped semantically while books remain keyword-searchable.
- [x] Return grounded metadata, availability and internal component/rank diagnostics; support subject, language, publication-year, availability, fee and saved-location distance filters.
- [x] Avoid vector loading for keyword-only requests, reuse one query vector per evaluation case and skip an unnecessary hybrid embedding call for an exact ISBN.
- [x] Evaluate exact-title, author, ISBN, thematic, Hindi thematic and availability cases across all three modes; fix common-word and short-title lexical noise.
- [x] Run the full backend regression suite and preserve migrations, payments, returns and other P2P behavior.
- [ ] Add LLM query interpretation, recommendation explanations, personalization and frontend integration only in separately approved phases.

## 3D. Day 2 Phase C conversational discovery (completed Dec 26)

- [x] Verify current official Sarvam-105B V2 Chat Completions, structured JSON-schema output, multilingual coverage and usage reporting.
- [x] Implement a provider-isolated structured chat client with bounded timeouts, malformed-response retry, schema validation and safe provider errors.
- [x] Extract intent, semantic query, reference books, interests, genres, language and supported metadata/availability/distance/fee constraints.
- [x] Preserve explicit constraints through a validated prior-intent state and at most six bounded client-supplied conversation turns.
- [x] Adaptively select Phase B keyword, semantic or hybrid retrieval; keep exact ISBN/title/author lookup on a zero-LLM fast path.
- [x] Incorporate existing `user_book` and borrowing history when present without inventing cold-start preferences.
- [x] Validate model-selected IDs against retrieved candidates and evidence against actual metadata; return canonical metadata and actual availability facts only.
- [x] Track calls, prompt/completion/total tokens, retrieval latency and end-to-end latency per response.
- [x] Evaluate exact, thematic, similarity, Hindi, personalized, follow-up and no-result requests against the live catalogue.
- [x] Run focused and full backend regression tests without changing embeddings, retrieval, frontend or P2P behavior.
- [x] Add the responsive conversational frontend in Phase D while retaining bounded state client-side; persistent conversation history remains deferred.

## 3E. Day 2 Phase D discovery frontend (completed Dec 26)

- [x] Replace the Discover placeholder with natural-language input, multilingual starter prompts and bounded conversational refinement.
- [x] Render grounded recommendation cards with catalogue covers, explanations, availability, fees and distance, linked to existing details and borrowing.
- [x] Present applied and unsupported constraints without exposing rankings, model output or usage diagnostics.
- [x] Handle loading, empty, provider-error, retry and reset states; abort stale requests and isolate state by authenticated user.
- [x] Browser-test initial, follow-up, exact ISBN, Hindi, unavailable, no-result, recovery and borrow-navigation journeys.
- [x] Pass frontend lint and production build without backend or P2P changes.

## 3F. Discovery quality refinement (Dec 26)

- [x] Reproduce genre-seeking clarifications through the actual Discover UI and authenticated conversation API; trace interpretation, filtering, selection and rendering.
- [x] Separate explicit constraints from inferred preferences; accept broad, mood, goal and cold-start requests and preserve bounded follow-ups.
- [x] Improve standalone semantic queries and response-language control while reusing existing embeddings and retrieval.
- [x] Distinguish necessary clarification, genuine no-results, weak topic matches, invalid output and provider errors without dropping mandatory filters.
- [x] Add a repeatable 30-query API evaluation with checkpointed local reports, canonical-metadata/evidence checks and a live browser journey.
- [x] Verify isolated regression tests, frontend lint/build, actual API behavior and existing embedding coverage; record measured results in PROGRESS.md.

### D1.1 — Identity and data integrity
- [ ] Inspect existing user and authentication implementation. Add minimal secure authentication if absent; derive acting user server-side, never trust a client-supplied user ID for authorization.
- [ ] Verify canonical books, physical copies, ownership, condition, rental fee, location, availability and loan dates. Add only necessary migrations, constraints and indexes.
- [ ] Preserve existing borrow states where possible; explicitly map them to PRODUCT.md lifecycle. Enforce valid transitions and actor permissions.
- [ ] Prevent concurrent accepted loans for a copy using atomic transactions and database-backed protection. Define reservation release on cancellation/payment failure.

### D1.2 — Listing and nearby discovery
- [ ] Complete list/edit/manage copy UI and APIs, book search/details and available-copy retrieval.
- [ ] Support user location with consent or manually selected area, distance calculation, filtering and sorting; avoid exposing exact residential coordinates/addresses publicly.
- [x] Replace raw coordinate entry with debounced Geoapify locality/city/PIN search, reverse-geocode consented browser coordinates, and allow authenticated location updates while retaining private stored coordinates.
- [ ] Capture a preferred public pickup locality and private meeting instructions on each copy. Show locality/distance in discovery and reveal exact instructions only within an accepted transaction.
- [ ] Show condition, fee, availability and request action. Handle empty catalog and location denial.

### D1.3 — Transaction and payment
- [ ] Borrower requests a copy and period; owner accepts/rejects; both dashboards reflect status.
- [ ] Integrate an approved payment provider in sandbox/test mode (pending owner approval). Create payment server-side from stored fee; verify provider signature/status server-side; make callbacks idempotent. Never store card data or trust client success.
- [ ] Support free borrowing, failed/retried payment and cancellation; document refund/settlement limitations and do not imply real lender payouts if absent.
- [ ] Confirm handover, active loan and due date, return initiation and owner receipt confirmation; restore availability only after valid return or applicable cancellation.
- [ ] Create an accepted-loan conversation for authenticated borrower/lender text messages using REST polling. Reuse it for return coordination; do not add general messaging or WebSockets.
- [ ] Issue a borrower-only one-time PIN at handover readiness. Require lender verification, persist failed attempts, lock brute-force retries and consume the PIN atomically with activation.
- [ ] Show incoming/outgoing requests, active loans and history.

### D1 gate
Two distinct users complete listing with pickup details → nearby discovery without private-detail leakage → request → acceptance → private coordination → verified test payment (or free path) → PIN handover → return coordination → return → availability restored. Test rejection, unauthorized conversation access, PIN brute force/reuse, self-borrow, concurrent acceptance, failed payment and duplicate callback. Run backend tests and frontend build. Commit stable slice and update progress.

## 4. Day 2 — Intelligent discovery (Dec 26)

Suggested allocation: catalog/onboarding 2h; search/feed 3h; assistant 2h; integration/testing 1h. Adjust after audit.

### D2.1 — Catalog and preferences
- [ ] Select legitimate metadata source or reproducible seed catalog; normalize ISBN/book identity, title, author, description, genres and cover links. Deduplicate and handle missing metadata.
- [ ] Implement onboarding with genre and book selection, preference persistence and editing; allow cold-start browsing.
- [ ] Implement Want to Read, Reading and Completed shelves; reuse canonical book IDs and expose shelf actions on book details.

### D2.2 — Semantic search and personalized feed
- [ ] Choose simplest feasible semantic retrieval based on verified available models/services. Evaluate embeddings plus similarity over catalog metadata; a small catalog can use in-process vector scoring. Add vector infrastructure only if justified. Keyword search may be a fallback, not a substitute mislabeled as semantic search.
- [ ] Rank catalog books from preferences, selected books and available metadata; provide Netflix-style rows (interests, similar books, nearby, previous reads where available). Add followed-reader popularity after D3 if data exists.
- [ ] Connect all results to real book detail pages and actual nearby copy availability; never fabricate inventory.
- [ ] Test paraphrases, mood/theme queries, exact titles, empty results and cold starts.

### D2.3 — Sarvam recommendations
- [ ] Implement a shared server-side Sarvam client using official docs, environment configuration, timeouts and structured output validation.
- [ ] Build 'What should I read?' conversational experience using interests, mood, goals and retrieved catalog candidates; provide concise explanations and validated book IDs. Ask clarifying questions when useful.
- [ ] Handle provider failures and malformed output with explicit fallback/error states; do not expose API keys in frontend.

### D2 gate
New reader selects preferences, sees relevant feed, searches by meaning, asks for a recommendation, opens a real book and sees actual copies if available, and updates a shelf. Verify persistence and failure states. Run a small recorded evaluation of search and recommendations (at least five varied queries; note relevance and invalid IDs). Commit and update progress.

## 5. Day 3 — Memorization and community (Dec 27)

Suggested allocation: memorization 4h; community 3h; integration 1h. Protect the retention experience before social stretch work.

### D3.1 — Reading workspace and notes
- [ ] Add book-specific private notes with chapter/topic, create/edit/delete and persistence. Enforce ownership on all endpoints.
- [ ] Build workspace reachable from book details and reading shelves; allow selecting notes as AI context.

### D3.2 — AI diagrams and reading companion
- [ ] Generate mind maps and flowcharts from selected notes using Sarvam; validate structured nodes/edges or restricted Mermaid syntax. Render safely (no arbitrary HTML/script/links), support regeneration and handle invalid output.
- [x] Phase 2: persist private conversations by user/book with bookshelf ownership, reset, idempotent message retries, bounded history and concurrency checks.
- [x] Reuse Sarvam 105B for multilingual fiction/nonfiction discussion, metadata/status/progress context, adaptive starters and natural reflections without requiring notes.
- [x] Apply conservative unfinished-book spoiler precautions; explicitly acknowledge uncertain book/chapter knowledge and missing full text.
- [x] Connect the companion to shelf cards and build responsive conversation, loading, provider error/retry, resume and reset states.
- [x] Verify persistence/privacy/concurrency, browser journeys and live popular/lesser-known book conversations. Record actual results in PROGRESS.md.
- [ ] Add notes-grounded diagrams and supplied-excerpt context in a separately approved milestone. Phase 2 explicitly excludes quizzes, grading and answer evaluation.
- [ ] Test useful and empty notes, invalid diagram output, correct/partial/incorrect answers and provider failures. Keep notes private and send only selected context to the AI provider.

### D3.3 — Community
- [x] Phase 1 foundation: extend `user_book` with progress/dates/timestamps and expose authenticated personal bookshelf CRUD, moves, statistics and return-history synchronization.
- [x] Replace the Community placeholder with responsive Want to Read, Currently Reading and Read tabs; add catalogue, detail and AI-discovery shelf actions.
- [x] Phase 5: add reader profiles, public shelves, follow/unfollow, followers/following; prevent duplicate/self follows.
- [x] Generate activity from permitted shelf transitions and published reviews; show Following/Everyone activity with cursor pagination and empty states.
- [x] Add ratings/reviews on book details, with edit/delete for owner, public aggregates, review likes/comments and strict rating validation. Respect visibility preferences; never publish private reading content.
- [x] Add simple reader discovery using shared books/catalogue subjects, with public-only candidate evidence and no AI calls.
- [ ] Connect followed-reader popularity to discovery if meaningful data exists.

Community Phase 1 was personal-only. Phase 5 now implements the approved profiles/follows/reviews/feed/reader-discovery scope without duplicating that bookshelf. Reading companion Phase 2, reading memories Phase 3 and optional reading voice Phase 4 remain independent private flows.

### D3.4 — Phase 3 reading memories
- [x] Verify existing bookshelf and companion APIs/UI before changes.
- [x] Add private memory storage and durable per-conversation processing checkpoints, leases and failure cooldown.
- [x] Reuse structured Sarvam 105B output to select exact reader excerpts and classify four categories; validate provenance and suppress exact/near duplicates.
- [x] Process persisted exchanges independently of input method after successful companion responses; failures cannot interrupt saved conversations. Provide explicit recovery of pending conversation batches.
- [x] Build responsive Reading Memories with book filter, edit/delete and source revisit. The original seven-day resurfacing is superseded by the approved natural-retention refinement below.
- [x] Keep canonical Unicode plain text ready for future playback; no Saaras/Bulbul integration or new vector infrastructure.
- [x] Verify tests/build/browser journeys and a live fiction/nonfiction extraction corpus; record actual quality, token usage and limitations in PROGRESS.md.

### D3.5 — Phase 4 voice-based reading companion
- [x] Verify existing companion/memory APIs and production browser journeys before changes.
- [x] Consult official current Saaras/Bulbul model, REST contract, language, format, limit and pricing documentation.
- [x] Add microphone record/stop/cancel/retry, local PCM conversion, authenticated format/size/duration checks and editable review before explicit sending.
- [x] Reuse unchanged saved-conversation and input-independent memory pipelines.
- [x] Add authorized saved-response/memory playback, pause/stop/replay and default-off autoplay for new replies.
- [x] Chunk long responses within provider limits, bound ephemeral synthesis caching, keep keys backend-only, preserve text fallback and track attempts/latency/estimated INR.
- [x] Exercise actual English/Hindi Saaras and Bulbul calls, deterministic backend/browser regressions, lint and production build; report results/limits in PROGRESS.md.
- [x] Update setup/environment examples. No streaming, continuous listening, cloning, new retrieval or audio infrastructure.

### D3.6 — Phase 5 community social features
- [x] Inspect existing shelf/rating/profile infrastructure and preserve private defaults; migrate legacy ratings privately into independent canonical-book reviews without deleting original values.
- [x] Add public-within-community reader profiles, public-only statistics/shelves, bio settings, follows and counts/lists.
- [x] Add integer 1–5 ratings, optional reviews, owner editing/deletion, aggregates, review likes/comments, optimistic concurrency and duplicate protection.
- [x] Add Following/Everyone feed, links, keyset pagination and empty states; serialize publication/withdrawal rules across shelf writers including returned loans.
- [x] Add public-evidence shared-book/subject reader recommendations and username browsing, without new AI/provider calls or dependencies.
- [x] Verify multi-user privacy/ownership, withdrawal/no-backfill, concurrent duplicates, responsive browser journeys and existing P2P/discovery/companion/memory/voice regressions. Record actual results in PROGRESS.md.
- [x] Update documentation and commit locally; no direct messages, clubs, real-time notifications, gamification, new social algorithms or deployment.

### D3 gate
Reader saves notes, generates both diagram types, answers a recall question and receives grounded feedback; another reader follows a profile, sees permitted activity and reads a published review. Verify private notes cannot be accessed by other users. Run tests/build, commit and update progress. If time is insufficient, obtain explicit approval for reduced P0 community scope; defer all P1/P2 first.

### Final navigation refactor (2026-12-27)
- [x] Separate the private reading workspace from social Community; default Community to the activity feed.
- [x] Rename My Library to Borrow & Lend and preserve all physical-copy/loan/financial workflows.
- [x] Share desktop/mobile navigation order and active states; canonicalize private/social routes and preserve bookmarked deep links and memory filters.
- [x] Reuse existing frontend components/APIs/data without backend, schema or dependency changes.
- [x] Complete full backend tests, frontend lint/build and production browser regression; document results and commit locally without pushing. See PROGRESS.md section 23.

## 6. Day 4 — Refinement (Dec 28)

### Natural retention refinement (approved 2026-12-27)
- [x] Reuse bookshelf, structured Sarvam 105B, existing extraction checkpoints and backend-only voice services.
- [x] Add optional Discuss/Recall/Reflect/Revisit modes, concise grounded prompting, bounded approved-memory context and safe Markdown.
- [x] Add reader-approved editable/dismissible memory suggestions (historical; new captures automatically save under the 2026-12-29 pre-deployment fix); preserve existing saved memories and original sources.
- [x] Add migration 016 for lifecycle, next review/stage/count and reveal/completion sessions. Use 1/3/7/14/30-day intervals, explicit due completion, idempotent/concurrent safety and non-advancing manual revisits.
- [x] Integrate recall-first text/voice/reveal/complete/continue UI, Home due/upcoming states and shared listening preference without changing navigation.
- [x] Verify official language identification/Mayura/Bulbul contracts; translate before synthesis, bypass same-language translation, cache all relevant parameters and record usage/costs/failures.
- [x] Add deterministic migration/privacy/mode/schedule/translation tests and real API/PostgreSQL browser retention coverage; run existing P2P/social/discovery regressions and live fiction/nonfiction/audio evaluations.
- [x] Finish final verification record: 136 backend tests, 45 focused reading tests, lint/build/audit, production retention/media and existing social/P2P/discovery journeys. See PROGRESS.md section 24.
- [x] Historical retention review approved; owner explicitly requested committing that prior refinement and pushing to main. The current pre-deployment task authorizes a local commit only.

### Critical pre-deployment reading fixes (approved 2026-12-29)

- [x] Trace extraction, checkpoints, candidate state, list filtering and frontend polling; automatically save exact validated reader reflections and keep scheduled resurfacing separate.
- [x] Use latest reader context, persisted bounded history and own-book saved memories in every mode; retain multilingual/spoiler/privacy rules.
- [x] Show capture confirmation and recent memories, fix responsive companion navigation, remove the full Overview memory section and explain automatic capture in empty states.
- [x] Verify real Sarvam conversations/extraction, persistence/reopen, trivial turns, deduplication/isolation, existing speech, backend tests, frontend lint/build and targeted production browser regressions; record evidence in PROGRESS.md section 25 (144 backend tests).
- [x] Update documentation, review the focused diff and commit locally without pushing. No schema migration, new dependency or new AI pipeline.

### Pre-deployment catalogue and availability improvements (approved 2026-12-29)

- [x] Share conservative catalogue/Discovery keyword matching, preserve ISBN/symbol/Unicode ranking, and audit the specified queries against real catalogue coverage.
- [x] Add authenticated query-free available-copy browsing, nearest/fee/free/radius controls, owner/state exclusion, honest unknown distances and existing borrowing links.
- [x] Integrate selectable listing results, inline English Overview voice, rotating multilingual Discovery examples and daily/session-stable catalogue picks without new AI calls.
- [x] Add opt-in once-per-open location refresh with granted-permission checks and saved-location fallback; keep manual locations fixed and navigation free of tracking.
- [x] Verify 155 backend tests, frontend lint/build, six existing browser suites, multi-reader API/PostgreSQL and full free P2P/social/location browser regressions. Record evidence/limits in PROGRESS.md section 26.
- [x] Finish final responsive/voice browser run, update documentation and commit locally without pushing. No catalogue/embedding mutation, new dependency or migration.

### Final usability sprint (approved 2026-12-29)

- [x] Connect shelf status/save controls, preserve omitted progress/dates, default known totals to pages with derived percentage and support unknown totals/legacy editions.
- [x] Exclude own Everyone activity while retaining shared public profile activity and privacy controls; add real My copies counts.
- [x] Restore relevant view preferences/scroll/back-forward within the authenticated SPA session while reloading server data and avoiding AI request replay.
- [x] Stabilize desktop/mobile auth panels and align visible requirements/field errors with backend rules, including Unicode and optional location.
- [x] Run complete backend suite (158 passed), lint/build, six existing browser suites, dedicated real API/PostgreSQL usability, catalogue/availability, retention and social/P2P/location journeys; recheck live Sarvam context/memories.
- [x] Audit configuration/examples, migration state and credential exposure within a stated scan scope. No new environment variables or migrations. Production hosting/API/CORS/secrets/database/paid-provider controls remain unverified; do not deploy.
- [x] Finish final documentation/review and commit locally without pushing. See PROGRESS.md section 27 for evidence and limitations.

- [ ] Run full two-user journey across all pillars, including authentication, payments and AI failures.
- [ ] Check responsive layout, navigation, loading/empty/error/success states, accessibility basics and consistent styling.
- [ ] Evaluate AI with representative catalog queries, notes, diagrams and recall answers; record actual results and limitations.
- [ ] Review authorization, SQL parameterization, transaction races, secrets, privacy, CORS and payment verification.
- [ ] Deploy frontend/backend/database with approved hosting; configure HTTPS, environment variables, migrations and health checks. Verify deployed app, not just localhost.
- [ ] Fix blockers before optional enhancements. Add P1 only if P0 gates are stable.

## 7. Day 5 — Submission (Dec 29)
- [ ] Prepare reproducible demo data: two readers, books, nearby copies, shelves, reviews and sample notes. Label sample data and sandbox payments.
- [ ] Rehearse demo: onboarding → semantic discovery → recommendation → nearby borrow/payment → reading workspace → diagram → recall feedback → community.
- [ ] Write README with setup, architecture, Sarvam usage, environment variable names, tests and honest limitations. No credentials.
- [ ] Record demo video, verify deployed links and public repository as required, check official submission instructions and deadline, submit early.
- [ ] Preserve a stable final commit; avoid last-minute feature additions.

## 8. Scope and dependency controls

P0 is defined by PRODUCT.md. Phase 5 explicitly approves simple reader discovery and review likes/comments; reactions on other activity types remain deferred. The natural-retention refinement explicitly approves simple in-app 1/3/7/14/30-day reviews and translated listening, not complex spaced repetition. Defer waitlists, overdue reminders, further voice features, flashcards, general community messaging, discussion groups and manual diagram editing until core gates pass. Accepted-loan pickup/return coordination is explicitly part of the Day 1 P2P gate. Payment sandbox/provider, real refunds and lender settlement, metadata source, semantic model and hosting are pending decisions; surface access blockers immediately. If real payments are unavailable, do not simulate success as a real integration; request approval for a clearly labeled alternative. Confirm hackathon rules on existing code reuse and submission deadline.

## 9. Codex execution protocol

Use a fresh session per major milestone or independent review. Read AGENTS.md, PRODUCT.md, PLAN.md and PROGRESS.md. Inspect actual code before edits. Plan the current milestone, implement the vertical slice, run tests/build and verify UI/API behavior, fix failures, then report changes, commands/results, unverified items and blockers. Update PROGRESS.md with actual status and commit after review. Use isolated worktrees only for genuinely independent tasks; avoid concurrent edits to shared schema/routes. Never claim a gate passed without evidence. Do not push or deploy without appropriate authorization.

## 10. Final definition of done

All approved P0 acceptance criteria demonstrated on a running application; real Sarvam integration; verified sandbox payment if approved; consistent book identity and persisted state; secure ownership checks; repeatable setup and demo; tests/build results recorded; deployed links and submission verified. Explicitly document any remaining limitations or approved scope reductions.

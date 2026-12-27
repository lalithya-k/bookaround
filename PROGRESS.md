# BookAround — Implementation Progress

> Living document maintained by Codex. Record actual implementation and verification, not planned functionality. Read AGENTS.md, PRODUCT.md and PLAN.md before starting work.

## 1. Current status

- Last updated: 2026-12-27 (AI reading companion Phase 2)
- Current milestone: Persistent private reading companion implemented; verification and live evaluation recorded in section 18.
- Overall status: Community Phase 1 bookshelf and Phase 2 companion are implemented alongside existing P2P/discovery. Companion supports multilingual discussion and natural reflection without notes, quizzes or grading.
- Current branch: `feature/ai-memorization` (local only; not merged or pushed)
- Existing data: Additive migration `011_reading_companion.sql` adds separate private conversation/exchange tables; catalogue, embeddings and existing bookshelf records are preserved.
- Next task: Manually rehearse shelf → companion → resume/reset; then select a separately scoped notes/retention or community social milestone.

### Status legend

- **NV** — Not verified; implementation may already exist.
- **TODO** — Confirmed not implemented.
- **WIP** — Implementation in progress.
- **IMP** — Implemented but not fully verified or not acceptance-complete.
- **DONE** — Acceptance criteria met and verified.
- **BLOCKED** — Cannot proceed; blocker recorded below.
- **DEFERRED** — Explicitly moved out of current scope; record reason.

## 2. Verified repository baseline

| Area | Actual finding | Status |
|---|---|---|
| Architecture | Small monorepo: synchronous FastAPI route functions call psycopg directly; the React/Vite single-page frontend uses a shared environment-configurable API client. No service/repository layer. | IMP |
| Backend | Python 3.13.5; FastAPI 0.141.1, Pydantic 2.13.5, psycopg 3.3.6, Uvicorn 0.54.0. Routers: users, books, copies, borrows. | IMP |
| Database | PostgreSQL 18.6. Six live tables: `users`, `books`, `physical_copy`, `copy_image`, `borrow_transaction`, `user_book`. Local `.env` supplies five DB settings. | IMP |
| Schema management | Six ordered SQL migrations plus `python -m app.migrations`; lifecycle, payment and PIN-handover guards replay successfully and are idempotent. | DONE |
| Frontend | React 19.2.8 + Vite 8.3.4. Responsive authenticated SPA covers catalog/search, nearby copies, listing/management, lifecycle dashboards, private exchange coordination and history. | DONE |
| Authentication | Email/password registration, Argon2 hashes, JWT login/current-user endpoint and bearer dependencies. Copy/borrow identity is derived from the token. | DONE |
| Tests | Pytest creates and drops a uniquely named isolated PostgreSQL database; 22 migration/auth/P2P/coordination/voice/payment tests pass. | DONE |
| Documentation | Product/plan/progress docs exist; frontend README is untouched Vite template. No root/backend setup documentation. | TODO |
| Git | Git repository on `main` with local `feature/p2p-borrowing`; `main` is on origin and feature work remains local. | DONE |
| AI / payments / deployment | Reusable Sarvam and Razorpay REST services exist. Razorpay order, Checkout, capture and verification passed against test mode; refund is blocked by insufficient test balance and live webhook delivery awaits deployment. | IMP |

### Database details

- Live row counts at audit: 6 users, 5 books, 7 copies, 1 `REQUESTED` borrow transaction, 1 user-book row, 0 copy images.
- Existing loan/copy state is consistent for the sole request: loan 1 is `REQUESTED` and its copy remains available.
- Useful constraints exist for IDs, foreign keys, fee/rating/range checks, enumerated status strings, and unique usernames/ISBNs.
- A partial unique index prevents duplicate `REQUESTED` rows for the same copy/borrower.
- Copy status is explicit: `AVAILABLE`, `RESERVED`, `BORROWED`, or `UNLISTED`; the legacy `available` field is retained and database-constrained to match it.
- Loan status is explicit: `REQUESTED`, `ACCEPTED`, `READY_FOR_HANDOVER`, `REJECTED`, `CANCELLED`, `ACTIVE`, `RETURN_REQUESTED`, or `RETURNED`.
- A partial unique index permits only one reserved/active loan per copy. Database triggers reject invalid loan/copy transitions and incompatible edits, while row locks serialize acceptance.
- Copies store an approximate public pickup locality and participant-only exact instructions. Accepted loans get one conversation; messages retain sender and timestamp.
- Handover PINs are derived from a server secret and random per-loan nonce rather than stored in plaintext. Five failed attempts lock activation; database integrity guards require PIN consumption for `READY_FOR_HANDOVER → ACTIVE`.
- `user_book` and `copy_image` exist in the database but have no backend or frontend integration.
- Migrations `001_baseline.sql` through `006_exchange_coordination.sql` are recorded on the existing database. Applying migration `006` preserved all existing rows and added empty conversation/message ledgers.
- Auth migration added nullable `email`/`password_hash` fields so all six legacy users remain intact. New registrations always store both fields.

### Exposed API surface

| API | Finding |
|---|---|
| `GET /health`, `GET /db-health` | Verified HTTP 200. |
| `POST /users` | Registration now requires unique email/username and hashes passwords with Argon2 before storage. Credentials are never returned. |
| `POST /auth/login`, `GET /auth/me` | JWT login and authenticated current-user lookup implemented and tested. |
| `POST /books` | ISBN upsert preserved and now requires authentication; response is validated before commit. |
| `GET /books` | Verified HTTP 200 with search/pagination code and five seeded records. |
| `GET /books/{id}` | Verified HTTP 200 for book 1. |
| `GET /books/{id}/copies` | Uses the authenticated reader location; fee/distance filters work and results expose approximate pickup locality but never exact meeting instructions. |
| `POST /copies`, `GET /copies/mine` | Authenticated creation and owner inventory include public pickup locality and owner-only exact instructions. |
| `PATCH /copies/{id}`, `POST /copies/{id}/unlist` | Owner-only management is implemented; reserved/borrowed copies cannot be edited or unlisted. |
| `POST /borrows` | Requires start/end dates, enforces owner maximum duration, derives borrower and stored fee server-side, and rejects self/duplicate/unavailable requests. |
| `POST /borrows/{id}/accept` | Atomically reserves the copy, cancels competing requests, and takes free loans directly to `READY_FOR_HANDOVER`; paid loans remain `ACCEPTED/PENDING`. |
| `POST /borrows/{id}/reject` | Copy owner authorization and complete response are tested. |
| `GET /borrows/{id}/coordination`, `POST /borrows/{id}/messages` | Accepted transaction participants can read exact meeting instructions and poll/send private pickup/return messages; outsiders and pre-acceptance requests are rejected. |
| `POST /borrows/{id}/handover` | Owner-only activation requires the borrower’s six-digit one-time PIN, enforces five attempts, consumes the PIN atomically and still requires the agreed date/payment gate. |
| `POST /borrows/{id}/return-request`, `POST /borrows/{id}/return` | Borrower initiates return; owner confirms receipt; only confirmation restores availability. |
| `POST /borrows/{id}/cancel` | Borrower or owner can cancel before handover; a reservation is released atomically. |
| Dashboard APIs | Incoming/outgoing requests, active borrowing/lending and terminal history return book, copy and public actor details without email or coordinates. |
| `POST /payments/loans/{id}/order` | Borrower-only, idempotent Razorpay test order creation; amount is derived from the accepted server-side fee in paise. |
| `POST /payments/loans/{id}/verify` | Verifies Checkout HMAC, fetches/captures the provider payment and validates order, amount, currency and `captured` status before readiness. |
| `POST /payments/webhooks/razorpay` | Validates raw-body HMAC with a separate secret and deduplicates provider event IDs before state changes. |
| `POST /payments/loans/{id}/refund` | Participant-only idempotent retry for a failed refund on an already-cancelled loan. |
| `GET /payments/history`, `GET /payments/earnings` | Authenticated transaction and lender-ledger views without secrets or sensitive user data. |

## 3. Product requirement coverage

### Day 1 — P2P borrowing and lending

| Feature | Status | Evidence / remaining work |
|---|---|---|
| User identity and authorization | DONE | Registration/login/JWT verified; protected mutations use the token identity and lifecycle transitions enforce owner roles. |
| Canonical book catalog | IMP | Create/upsert, list/search and detail exist and read paths work. Needs reproducible schema/seed and stronger canonical-ID handling. |
| Physical copy listing | DONE | Create/list-owned/edit/unlist APIs and owner UI include public locality plus private exact meeting instructions. Reserved/borrowed locations cannot be changed. |
| Nearby available copies | DONE | Distance/fee filters and private registration location work; results show approximate pickup locality without exact-detail leakage. |
| Borrow request | DONE | Authenticated dates, maximum duration, self/duplicate/unavailable checks and cancellation are verified. |
| Owner accept/reject | DONE | Authorization, atomic reservation and concurrent acceptance protection are verified. |
| Payment integration | IMP | Real test-mode order, Checkout, capture and server verification passed. Refund logic remains contract-tested, but the real full refund is blocked because the test balance is 98 paise for a 100-paise refund. Live webhook delivery is unverified. |
| Transaction coordination | DONE | Acceptance creates a participant-only conversation; two-way pickup and return messages are REST-polled with sender/content/timestamp. |
| Handover and active loan | DONE | Borrower-only PIN display, lender verification, date/payment gates, attempt locking, reuse prevention and database activation guard are verified. |
| Borrower/lender dashboards | DONE | Incoming/outgoing, active borrowing/lending and role-specific lifecycle actions are integrated and browser-verified. |
| Return and availability restoration | DONE | Borrower initiation, owner receipt and availability restoration are verified. |
| Transaction history | DONE | Terminal borrowing/lending history is integrated in My Library; a separate transition audit log is not part of the current contract. |
| End-to-end lifecycle | IMP | The free browser journey covers public/private pickup data, messaging, PIN handover, return coordination and availability restoration. The paid journey passed through `READY_FOR_HANDOVER` with real Checkout; provider refund completion remains blocked by the test balance. |

### Day 2 — Intelligent discovery

| Feature | Status | Evidence / remaining work |
|---|---|---|
| Catalog metadata and book details | IMP | Minimal metadata/read APIs exist; no descriptions, genres, covers, reviews, or catalog source. |
| Keyword search | IMP | Title/author `ILIKE` search works; this is not semantic search. |
| Voice-based catalog search | IMP | Browser recording and Sarvam `saaras:v4` transcription support English, Hindi and Telugu; exact REST contract is tested, but a live provider response awaits local API-key configuration. |
| Reading shelves | IMP | `user_book` table exists with three statuses and ratings, but no API/UI. |
| Preferences, personalized feed, semantic search, AI recommendations/assistant | TODO | No implementation or Sarvam dependency. |

### Day 3 — Memorization and community

All specified notes, diagrams, companion, recall, profiles, follows, activity and review flows are confirmed missing. A rating column in the unexposed `user_book` table is not a review implementation.

## 4. Documentation/code discrepancies

1. The audited copy/return/response defects are resolved in Phase 1 and covered by isolated API tests.
2. Distance and fee filters now work and are covered by an API test.
3. The active frontend no longer assumes a database user ID; JWT session identity is restored from local storage and validated through `/auth/me`.
4. The baseline migration contains `user_book` and `copy_image`, but neither table has application routes or frontend integration.
5. PRODUCT.md's free lifecycle is end-to-end through API and UI. Razorpay test-mode now provides the paid gate; actual payouts and security deposits remain explicitly deferred.
6. Git is now initialized and `main` is preserved; Phase 1 work is isolated on `feature/p2p-borrowing`.

## 5. Bugs, blockers and limitations

| ID | Severity | Description / impact | Status | Next action |
|---|---|---|---|---|
| D1-01 | Critical | No authentication/authorization; users and loan actors can be impersonated. | Resolved | JWT identity and owner/borrower authorization verified. |
| D1-02 | Critical | Accept/reject/activate omit required `returned_date`; mutation may commit and then return HTTP 500. | Resolved | Complete rows are converted to response models before transaction commit. |
| D1-03 | Critical | Return SQL is invalid and return lifecycle does not match requirements. | Resolved | Borrower return initiation and owner receipt confirmation are implemented and tested. |
| D1-04 | High | Copy creation success path raises a function-subscript error after commit. | Resolved | Correct query result is validated before commit and tested. |
| D1-05 | High | No reproducible schema/migrations; current database cannot be rebuilt reliably. | Resolved | Six ordered, replayable migrations and a migration ledger are verified. |
| D1-06 | High | No payment model/provider or verified callback flow. | Implemented / partially live-verified | Provider Checkout, capture and verification passed. Fund the test balance and retry the existing refund; verify signed webhook delivery after deployment. |
| D1-07 | High | No dashboard/history APIs/UI, copy management UI, or owner workflow. | Resolved | Integrated dashboards, history, copy management and owner actions passed the browser journey. |
| D1-08 | Medium | Nearby `max_distance_km` and `max_fee` parameters are silently ignored. | Resolved | Both filters applied; fee filtering covered by API test. |
| D1-09 | Medium | Frontend hard-codes user 5 and backend URL. | Resolved | Active UI uses JWT identity and `VITE_API_URL` with a safe local default. |
| D1-10 | Medium | No automated tests; only audit smoke checks exist. | Resolved | Twenty-two isolated API tests and an automated browser journey cover the critical P2P, payment, voice and coordination paths; component-level tests remain optional follow-up. |
| D1-11 | Process | Root is not a Git worktree, so changes cannot be safely reviewed/committed as planned. | Resolved | Git initialized with protected `main` and local feature branch. |

## 6. Decisions requiring product-owner input

1. **Authentication:** resolved for Phase 1 — email/password, Argon2 and JWT bearer tokens implemented.
2. **Payments:** resolved for this slice — Razorpay test mode charges the full accepted server-side rental fee before handover; free loans bypass Checkout unchanged.
3. **Cancellation/refunds/settlement:** resolved for this slice — borrower or lender may cancel before handover, captured payments are refunded, and actual lender payout/security deposits are deferred.
4. **Borrowing period:** resolved for Phase 2 — borrower-selected start/end dates must fit the owner's maximum `lending_days`; acceptance preserves the exact period.
5. **Location/handover:** resolved for the MVP — lender-entered public locality is discoverable, exact meeting text is participant-only after acceptance, and no map provider is used. Default discovery radius remains a later product choice.
6. **Repository:** confirm whether `.git` metadata is missing accidentally or this folder is an exported snapshot.

## 7. Prioritized Day 1 implementation plan

1. **Make the baseline reproducible and testable:** add the current schema as a migration, safe demo seed, environment example, startup instructions, and a disposable test database strategy. Add API tests around existing reads and known defects.
2. **Secure identity first:** implement the approved minimal authentication, password storage/token handling, current-user dependency, and ownership checks. Remove all acting-user IDs from public mutation contracts.
3. **Stabilize core resources:** fix copy creation, add owner copy list/edit/availability management, complete nearby filters, configure API base URL, and preserve coordinates as private data.
4. **Define and enforce one lifecycle:** extend transaction/payment fields and states; validate actors and transitions server-side; add database protection against overlapping reserved/active loans. Fix response serialization before exposing UI actions.
5. **Deliver the free vertical slice:** two authenticated users complete list → discover → request period → accept/reject → handover confirmation → active → return requested → receipt confirmed → available. Add incoming/outgoing/active/history APIs and UI during this slice.
6. **Add approved sandbox payment:** calculate from stored copy fee, create server-side, verify callback/signature idempotently, gate paid handover, and cover failure/cancellation without activating or leaking availability. Preserve the already-working free path.
7. **Close the gate:** test unauthorized/self-borrow, duplicate/concurrent acceptance, invalid transitions, free and failed payment, duplicate callback, and availability restoration. Run backend suite, frontend lint/build, and a manual two-user demo.

## 8. Verification log

| Date | Check | Result | Notes |
|---|---|---|---|
| 2026-12-25 | `python -m compileall -q backend/app` | Pass | Syntax compilation only; SQL/runtime defects remain. |
| 2026-12-25 | Import FastAPI app / inspect OpenAPI | Pass | All documented routes appear in OpenAPI. |
| 2026-12-25 | Start Uvicorn on 127.0.0.1:8000 | Pass | Application started successfully. |
| 2026-12-25 | `GET /health`, `GET /db-health` | Pass | HTTP 200; database returned `SELECT 1`. |
| 2026-12-25 | Catalog, detail and copies GET smoke tests | Pass | Five books returned; book 1 and its nearby copy returned. |
| 2026-12-25 | Copy filters with `max_distance_km=0.1&max_fee=0` | Fail | A 2.51 km, ₹15 copy was still returned. |
| 2026-12-25 | Safe borrow negative paths | Pass | Missing copy → 404; self-borrow → 400; no DB mutation. |
| 2026-12-25 | Invalid copy owner path | Pass | HTTP 404; no DB mutation. Success path remains broken by inspection. |
| 2026-12-25 | Borrow response model without `returned_date` | Fail as expected | Pydantic reports required field, confirming transition response bug. |
| 2026-12-25 | `npm.cmd run lint` | Pass with warning | One `react(set-state-in-effect)` warning in `App.jsx`. |
| 2026-12-25 | `npm.cmd run build` | Pass | Vite built 17 modules successfully. |
| 2026-12-25 | Start Vite / request `/` | Pass | Dev server returned HTTP 200 on localhost:5173. |
| 2026-12-25 | CORS from `http://localhost:5173` | Pass | Backend emitted matching allow-origin header. |
| 2026-12-25 | Apply `001_baseline.sql`, `002_user_auth.sql` to existing DB | Pass | All six application-table row counts unchanged; six legacy users preserved. |
| 2026-12-25 | Migration replay | Pass | Second `python -m app.migrations` reported database up to date. |
| 2026-12-25 | `python -m pytest -q -W error` | Pass | 5 tests passed against a uniquely named create/drop PostgreSQL test database. |
| 2026-12-25 | Auth/API lifecycle scenarios | Pass | Registration, Argon2 storage, login, JWT identity, forged IDs, authorization, create/request/accept/reject/activate/return covered. |
| 2026-12-25 | Local migrated-DB smoke test on port 8001 | Pass | Health, DB health and public catalog 200; protected copies endpoint 401 without token. |
| 2026-12-25 | `python -m compileall -q app tests`; `pip check` | Pass | Compilation clean; no broken requirements. |
| 2026-12-25 | Frontend lint/build after Phase 1 | Pass with existing warning | Lint exit 0 with prior effect warning; Vite production build passed. |
| 2026-12-25 | Apply `003_p2p_lifecycle.sql`, `004_p2p_integrity_guards.sql` to existing DB | Pass | Users 6, books 5, copies 7, transactions 1, user-book 1, images 0 before and after. |
| 2026-12-25 | `python -m pytest -q -W error` after Phase 2 | Pass | 8 tests passed against an isolated PostgreSQL database. |
| 2026-12-25 | Complete free two-user lifecycle | Pass | Request dates → ready → handover → active → return request → returned; dashboards and availability verified. |
| 2026-12-25 | Concurrent acceptance and DB transition guards | Pass | Exactly one of two acceptances succeeded; direct `REQUESTED → ACTIVE` SQL was rejected. |
| 2026-12-25 | Phase 2 compile, `pip check`, migration replay, OpenAPI inspection | Pass | No broken dependencies; migration replay idempotent; all 15 Phase 2 paths documented except compatibility alias. |
| 2026-12-25 | Frontend lint/build after Phase 2 | Pass with existing warning | No frontend changes; existing `react(set-state-in-effect)` warning remains; production build passed. |
| 2026-12-25 | `npm.cmd run lint` and `npm.cmd run build` after Phase 3 | Pass | Oxlint completed with no warnings; Vite built 20 modules and produced the production bundle. |
| 2026-12-25 | Isolated production UI journey with two authenticated users | Pass | Registration, listing, discovery, request, cancellation, re-request, acceptance, handover, return initiation, receipt, history and availability restoration passed in headless Edge. |
| 2026-12-25 | `python -m pytest -q -W error` after Phase 3 | Pass | 8 tests passed in 18.87s against a uniquely created and dropped PostgreSQL test database. |
| 2026-12-25 | Test-artifact cleanup | Pass | Stale Vite processes were stopped; no prefixed temporary databases remained before or after verification. The existing application database and live API were not modified. |
| 2026-12-25 | Official Sarvam speech-to-text documentation review | Pass | Confirmed REST `POST /speech-to-text`, `api-subscription-key`, explicit `saaras:v4`, multipart audio, 30-second limit and `en-IN`/`hi-IN`/`te-IN` codes. |
| 2026-12-25 | `python -m pytest -q -W error` after voice search | Pass | 13 tests passed in 22.35s; tests cover auth, validation, empty/provider failures and the exact Sarvam multipart/header/model contract. |
| 2026-12-25 | Frontend lint/build after voice search | Pass | Oxlint completed cleanly; Vite built the production bundle with 20 modules. |
| 2026-12-25 | Isolated production UI journey after voice search | Pass | Simulated microphone record/stop populated the search field and triggered the real catalog search; the complete prior P2P journey also remained green. |
| 2026-12-25 | `pip check` and voice OpenAPI inspection | Pass | No broken requirements; `/voice/transcribe` exposes authenticated multipart input. |
| 2026-12-25 | Live Sarvam transcription | Pending key | No secret was supplied or stored during implementation; do not claim a live provider response until `SARVAM_API_KEY` is configured locally. |
| 2026-12-25 | Official Razorpay documentation review | Pass | Confirmed server-created paise orders, Checkout order binding, HMAC verification using the server order ID, captured-status verification, raw-body webhook HMAC/event deduplication and idempotent refunds. |
| 2026-12-25 | Apply `005_razorpay_payments.sql` to existing DB | Pass | Existing counts remained 6 users, 5 books, 7 copies and 1 loan; new payment/event/earnings tables are empty. |
| 2026-12-25 | `python -m pytest -q` after payments | Pass | 20 tests passed in 42.35s against a uniquely created/dropped PostgreSQL database. |
| 2026-12-25 | Paid lifecycle and adverse cases | Pass | Server pricing, unauthorized access, signature/amount rejection, capture, duplicate verification/webhooks, failure/retry, refund, late-capture refund and failed-refund retry are covered. |
| 2026-12-25 | Frontend lint/build after payments | Pass | Oxlint completed cleanly; Vite built 20 modules and the production bundle. |
| 2026-12-25 | Isolated production UI regression journey | Pass | The complete two-user free flow plus voice search still passed; the temporary database, browser profile and processes were removed. |
| 2026-12-25 | Real Razorpay test-mode order and Checkout | Pass | A disposable borrower paid ₹1 through provider-hosted Checkout in the isolated `bookaround_test_live_razorpay` database; no credential or provider identifier was logged. |
| 2026-12-25 | Real payment capture and backend verification | Pass | Razorpay reported `captured`; BookAround stored `CAPTURED`/`VERIFIED`, transitioned the loan to `READY_FOR_HANDOVER`, and kept the copy `RESERVED`. |
| 2026-12-25 | Real cancellation/refund | Blocked by test balance | Preflight confirmed no existing refund. Razorpay reported 98 paise available against the required 100 paise; cancellation returned 502 and the database transaction rolled back, preserving the captured payment, ready loan and reservation. No duplicate payment was created. |
| 2026-12-25 | Free two-user UI regression after real paid test | Pass | Registration, listing, voice-search mock, request/cancel/re-request, accept, handover, return, history and availability restoration passed against the isolated database. |
| 2026-12-25 | Final backend/frontend verification | Pass | `pytest -q`: 20 passed in 45.93s; Oxlint clean; Vite production build completed with 20 modules. |
| 2026-12-25 | Live Razorpay webhook delivery | Deferred | Requires a deployed HTTPS endpoint; signature and duplicate-event handling remain covered by automated tests. |
| 2026-12-25 | Apply `006_exchange_coordination.sql` to existing DB | Pass | Counts remained 6 users, 5 books, 7 copies, 1 loan and 0 payments; new conversation/message tables are empty. |
| 2026-12-25 | `python -m pytest -q` after exchange coordination | Pass | 22 tests passed in 53.20s against a uniquely created/dropped PostgreSQL database. Coverage includes pickup privacy, participant authorization, messaging, PIN secrecy, five-attempt locking, reuse prevention and database activation guards. |
| 2026-12-25 | Frontend lint/build after exchange coordination | Pass | Oxlint completed cleanly; Vite built 20 modules and the production bundle. |
| 2026-12-25 | Isolated two-user exchange browser journey | Pass | Listing with pickup fields, public locality/private-detail boundary, acceptance, two-way pickup messages, borrower-only PIN, lender PIN activation, return message, receipt, history and restored availability passed in headless Chrome. |
| 2026-12-25 | Coordination verification cleanup | Pass | Disposable database, API/Vite/Chrome processes, logs and browser profiles were removed. Existing application rows were preserved. |

Phase 3 verification used only uniquely prefixed disposable databases. The existing application database contents were preserved.

## 9. Session handoff

### Location selection enhancement (2026-12-26)

- Added migration `007_user_location_name.sql`; all 8 existing users and their stored coordinates were preserved, with nullable readable names for backward compatibility.
- Added a backend-only Geoapify service and `/locations/search` plus `/locations/reverse` proxies. Results are reduced to locality/city/state/PIN/country labels so house numbers and street names are not relayed to the UI.
- Added authenticated `PUT /users/me/location`; nearby-book distance calculations continue using the existing private latitude/longitude columns.
- Replaced registration coordinate fields with a 400 ms debounced location picker, retained current-location consent with reverse geocoding, and added profile location updates. Permission denial, unsupported/unavailable geolocation, empty results, timeouts, provider errors and rate limits have user-facing states.
- Official Geoapify review: autocomplete/reverse geocoding cost one credit per request; the current free allowance is 3,000 credits/day shared across free projects, may return HTTP 429 over limits, and requires Geoapify/OpenStreetMap attribution. Attribution is present in the picker.
- Verification: backend `pytest -q` passed 26 tests in 48.95s; frontend Oxlint and Vite production build passed. A focused isolated headless-browser journey passed debounced search, selection, registration and authenticated profile update. Provider-contract/browser tests use deterministic responses and do not consume quota.
- Live Geoapify verification remains pending because `GEOAPIFY_API_KEY` is not configured in `backend/.env`.

- **Last completed task:** Physical pickup/return coordination and PIN-verified handover.
- **Key files changed:** Additive coordination migration; copy/loan schemas and routes; coordination/PIN service and APIs; dashboard/frontend exchange UI; authorization/API/browser tests; product, plan and progress documents.
- **Database changes:** Added pickup fields, per-loan PIN state, accepted-loan conversations and messages. Migration `006` preserved all existing application rows.
- **Verified working:** Public locality without exact-detail leakage; accepted participant-only conversation; two-way polling messages; borrower-only PIN; lender verification; five-attempt lock; no PIN reuse; return coordination; complete free browser regression.
- **Known limitations:** Messaging is five-second polling by design, with no delivery/read indicators or attachments. Pickup locations are lender-entered text with no map validation. The prior Razorpay refund balance limitation and live webhook deployment check remain.
- **Next recommended action:** Continue with the next approved product milestone; separately fund the Razorpay test balance before a new isolated paid refund verification. Do not push or merge without approval.

## 10. Milestone history

| Date | Milestone / task | Outcome | Commit |
|---|---|---|---|
| 2026-12-25 | Documentation setup | Initial progress template created; application status not verified | — |
| 2026-12-25 | Repository baseline audit | Verified runnable read slice, live schema and build; recorded critical Day 1 gaps and implementation order | Unavailable (not a Git worktree) |
| 2026-12-25 | Day 1 Phase 1 | Reproducible migrations, JWT authentication, authorized lifecycle fixes and isolated API tests completed | Local milestone commit on `feature/p2p-borrowing` |
| 2026-12-25 | Day 1 Phase 2 | Copy management, complete free lifecycle, concurrency/database guards and dashboard APIs verified | Local milestone commit on `feature/p2p-borrowing` |
| 2026-12-25 | Day 1 Phase 3 | Responsive authenticated P2P frontend and automated two-user production UI journey verified | Local milestone commit on `feature/p2p-borrowing` |
| 2026-12-25 | Sarvam voice search | English/Hindi/Telugu recording, backend transcription proxy and catalog search integration contract-tested | Local milestone commit on `feature/p2p-borrowing` |
| 2026-12-25 | Razorpay test-mode payments | Paid Checkout lifecycle, signed callbacks, refunds, history and lender ledger implemented and regression-tested | Local milestone commit on `feature/p2p-borrowing` |
| 2026-12-25 | Razorpay provider verification | Real ₹1 Checkout/capture passed; refund safely diagnosed as blocked by insufficient test balance; free regression remained green | Local verification commit on `feature/p2p-borrowing` |
| 2026-12-25 | Physical exchange coordination | Privacy-safe pickup location, accepted-loan messaging and PIN-gated handover implemented and verified end to end | Local milestone commit on `feature/p2p-borrowing` |
| 2026-12-26 | Human-readable location selection | Backend-only Geoapify search/reverse proxy, debounced registration picker and profile location update implemented and isolated-browser verified; live provider call pending local key configuration | Commit `502043d` on `feature/ai-discovery` |
| 2026-12-26 | Persistent Open Library catalogue | Additive canonical schema, resumable importer, 2,505 real source records, paginated/searchable catalogue UI, lender selection/manual fallback and regression verification completed | This milestone commit |
| 2026-12-26 | AI discovery Phase A | Sarvam EmbeddingGemma 2 pipeline, 100% persistent catalogue coverage, exact multilingual retrieval audit and versioned regeneration controls completed | This milestone commit |
| 2026-12-26 | AI discovery Phase B | Exact-match-aware keyword/vector retrieval, RRF hybrid ranking, availability filters, authenticated API and live six-case evaluation completed | This milestone commit |
| 2026-12-26 | AI discovery Phase C | Sarvam-105B structured interpretation, adaptive retrieval, grounded candidate selection, bounded follow-ups and live seven-case evaluation completed | This milestone commit |

## 11. Persistent catalogue milestone (2026-12-26)

- **Data source:** Open Library selected for the MVP. API calls are ingestion-only and cached in PostgreSQL; BookAround does not depend on Open Library for runtime catalogue reads. Official guidance limits anonymous traffic to 1 request/second and identified traffic to 3/second, discourages bulk API use, and recommends monthly dumps for larger production refreshes. Open Library/Internet Archive assert no new rights over database material but note possible underlying rights uncertainty.
- **Schema and compatibility:** additive migration `008_persistent_catalogue.sql` retained all existing `book_id` values and relationships. It added description, author/subject/language arrays, ISBN-10/13, cover URL, source identity/provenance, manual/source flags, timestamps, duplicate constraints, trigram/GIN/catalogue/availability indexes and ingestion checkpoints.
- **Ingestion result:** 2,505 unique Open Library rows were imported and 895 duplicate source/ISBN matches were merged/skipped; no skipped-invalid or failed records were reported. Six pre-existing manual books remain, for 2,511 total catalogue rows. Query contributions were fiction 517, nonfiction 290, classics 297, self-help 260, science 315, technology 265, history 304 and Indian literature 342. Categories overlap semantically; these are ingestion contributions, not exclusive genre labels.
- **Completeness:** title 2,505/2,505 (100%); authors 2,504 (100.0% rounded); descriptions 1,311 (52.3%); subjects 2,504 (100.0% rounded); ISBN-10 2,430 (97.0%); ISBN-13 2,445 (97.6%); cover URL 2,463 (98.3%); publication year 2,501 (99.8%); languages 2,500 (99.8%); external source ID 2,505 (100%). Missing values are preserved rather than fabricated.
- **Idempotency:** replaying 50 persisted Open Library records produced 50 duplicate outcomes without changing the total. After all eight checkpoints were finalized, rerunning the normal 2,000-target command produced an empty summary and left the total at 2,511.
- **Catalogue experience:** title/author/subject/ISBN search, offset pagination, local availability counts, source labels, rich detail metadata, remote covers with generated fallback, catalogue-only messaging, searchable lender selection and authenticated manual add are integrated. Existing list-shaped `/books` responses remain compatible; `X-Total-Count` exposes the total.
- **AI readiness:** canonical descriptions, authors, subjects/genres, languages and source identifiers are directly queryable for future embedding and recommendation jobs. No embeddings, semantic search, recommendations or AI discovery were implemented.
- **Verification:** migration replay reported database up to date; `python -m compileall -q app tests` passed; `pytest -q -W error` passed 29 tests in 51.19s; `pip check` found no broken requirements; frontend Oxlint passed and Vite production build completed with 20 modules. The suite covers free/paid P2P flows, payment failures/refunds, coordination/PIN, return restoration, migrations and catalogue behavior.
- **Preservation:** the application database still contains 9 physical copies and 2 loan rows after migration/import. No raw datasets, credentials or provider responses were committed.
- **Limitations:** descriptions are available for only 52.3% of imported rows; covers are remote Open Library URLs; subjects are source-controlled and not yet mapped into a curated taxonomy. The targeted API importer is appropriate for the 2k–5k MVP, while a larger production refresh should use Open Library monthly dumps.
- **Next action:** build the separately approved intelligent-discovery milestone on these canonical fields. Do not implement or claim semantic/AI behavior until embeddings/retrieval are explicitly added and verified.

## 12. AI discovery Phase A (2026-12-26)

- **Provider verification:** official Sarvam documentation lists `embeddinggemma-2` as the current serverless embeddings model on `POST /v2/embeddings`: 768 normalized dimensions, 8,192-token input limit, batched strings, required search/document prefixes and ₹2 per million input tokens. Current chat uses `sarvam-105b` (128K context); Sarvam-M is deprecated and rejected. Phase A does not call an LLM.
- **Model selection:** selected hosted `embeddinggemma-2` to reuse the hackathon provider and configured key, avoid local inference infrastructure and support multilingual discovery. Multilingual-E5-small is a viable offline fallback (384 dimensions, about 0.1B parameters, 512-token limit and broad multilingual coverage) but requires a local Transformers/PyTorch runtime. Multilingual MiniLM is also feasible but its model artifacts are roughly 500 MB and it is less retrieval-specific.
- **Storage decision:** the live database is PostgreSQL 18.6, compatible with pgvector's PostgreSQL 15+ requirement, but `pg_available_extensions` exposes `pg_trgm` and not `vector`. With no deployment manifest/provider yet selected, Phase A uses `REAL[768]` plus exact application-side dot-product ranking. This keeps deployment portable; a future pgvector migration can cast/copy the same vectors and add HNSW without provider regeneration.
- **Schema/pipeline:** migration `009_book_embeddings.sql` adds a dedicated table keyed by book/model/version with input version, SHA-256 content hash, dimensions, vector, source metadata timestamp, approximate per-record token usage and embedding timestamp. Inputs are provider-prefixed, deterministic title/authors/subjects/description text capped at 12,000 characters. Missing/stale hashes are batched; successful batches commit independently; transient provider failures receive bounded retries; upserts prevent duplicates.
- **Generation result:** 2-book live contract probe passed in 0.94 seconds/37 tokens. The remaining 2,570 books completed in 69.09 seconds/328,086 tokens with zero failures. Total provider usage was 328,123 tokens, approximately ₹0.66 at documented pricing.
- **Coverage/resources:** 2,572/2,572 books (100%) have unique current hashes and 768-dimensional vectors; zero rows are missing/stale. `book_embedding` occupies 11,714,560 bytes (11.17 MiB). Hosted generation needs no local model/GPU; exact query ranking loads the small vector set in backend memory (roughly tens of MiB) and completed end-to-end provider-plus-ranking samples in 1.90–2.46 seconds on an 8-core, 8 GB development machine.
- **Idempotency:** an immediate full rerun reported 2,572 already current, zero pending, zero embedded, zero failed and zero tokens. The primary key and hash/version selection prevent duplicate rows and unnecessary API spend.
- **Quality samples:** English “epic science fiction on a desert planet” returned Becky Chambers, Children of Time, Foundation and Empire and God Emperor of Dune in the top four. English machine-learning/AI returned Artificial Intelligence Applications and Innovations, Russell/Norvig, The Age of A.I. and The Master Algorithm. Hindi Indian-history search returned India From Curzon to Nehru and After, India/Bharat/Pakistan, Upinder Singh, Romila Thapar and The Discovery of India. Hindi habits/self-improvement returned High Performance Habits, Atomic Habits and Tiny Habits as the top three.
- **Verification:** focused embedding/migration tests passed 4/4. Full `pytest -q -W error` passed 32 tests in 53.79 seconds; compilation passed and `pip check` found no broken requirements. Existing catalogue, authentication, locations, P2P, payments, coordination, PIN and return tests remain green. No frontend files changed.
- **Limitations:** EmbeddingGemma 2's official language-quality breakdown is not published, so Hindi behavior was measured only with representative retrieval probes. Exact `REAL[]` ranking is intentionally limited to the current small catalogue; larger catalogues or higher traffic should enable pgvector. Descriptions remain missing for many source records, and semantic relevance is not yet combined with lexical matches, availability or personalization.
- **Next action:** Phase B may expose a bounded semantic-search API and evaluate hybrid ranking. Do not add personalization, conversational discovery or frontend changes until separately approved.

## 13. AI discovery Phase B (2026-12-26)

- **Architecture:** `HybridRetrievalService` is reusable independently of HTTP and powers authenticated `GET /discovery/search`. It loads canonical metadata and available-copy facts, validates every semantic candidate against the same deterministic Phase A input hash, computes exact normalized dot products over current 768-dimensional vectors, ranks lexical matches, and combines the two ranked lists with RRF (`k=60`). Exact ISBN, exact title, exact author and strong title matches form explicit priority tiers above the fused score.
- **Modes and filters:** `hybrid` is the endpoint default; `keyword` and `semantic` support evaluation. Subject, language and publication-year filters apply to metadata. Availability, fee and saved-reader-distance filters are opt-in; absent an explicit filter, unavailable books remain eligible and availability does not affect relevance. Responses include canonical IDs/metadata, copy count/minimum fee/nearest distance and component ranks/scores/exact flags.
- **Correctness and efficiency:** missing or stale input hashes never enter semantic ranking but remain keyword-discoverable. One request makes at most one Sarvam query-embedding call. Keyword-only mode does not load vectors, and exact-ISBN hybrid lookup skips the unnecessary provider call. The evaluation runner embeds each query once and reuses that vector for semantic and hybrid comparison.
- **Live coverage:** Phase A data was not regenerated. The application database remains at 2,572/2,572 unique current vectors (100%), zero missing/stale rows, 768 dimensions and 11,714,560 bytes.
- **Evaluation:** six curated cases covered exact title, author, ISBN, thematic intent, Hindi thematic intent and explicit availability. Keyword achieved 5/6 hits@5 and MRR@5 0.8333; semantic achieved 3/6 and 0.5000; hybrid achieved 5/6 and 0.7000. Hybrid ranked exact title/author/ISBN/availability targets first. On the thematic habits query it returned Tiny Habits, The 7 Habits of Highly Effective Teens and an Atomic Habits edition in the top three; the evaluator's specific canonical Atomic Habits row was fifth because two catalogue editions share the title.
- **Latency:** excluding the provider call, mean live retrieval was 412.91 ms keyword, 1,062.16 ms semantic and 1,083.36 ms hybrid; observed maxima were 613.38, 1,233.94 and 1,467.13 ms. Sarvam query embedding took 554.32–770.90 ms across the six calls. These exact-scan timings are acceptable for the 2.6k-book hackathon catalogue, not a high-traffic production target.
- **Representative failures:** raw semantic search cannot resolve ISBNs, as expected; hybrid resolves them lexically without a query embedding. The Hindi desert-politics query returned Cadillac Desert semantically but did not place Dune in the top five, and sparse Hindi metadata produced noisy lexical matches. No language-specific overfitting was added. Duplicate/edition-level source records can also split evaluation credit despite returning the correct title.
- **Verification:** focused discovery tests passed 2/2. Final full `pytest -q` passed 34 tests in 55.11 seconds against an isolated migrated PostgreSQL database, covering migrations, authentication, catalogue, embeddings, discovery, locations, payments, coordination, PIN handover and return restoration. `app.discovery.stats` confirmed unchanged 100% live embedding coverage. No frontend files changed, so the previously passing frontend lint/build were not repeated.
- **Scope and limitations:** exact application-side vector scans transfer the current vectors for semantic/hybrid calls and scale linearly. Ranking diagnostics are internal signals, not natural-language explanations. There is no query interpretation, personalization, conversational discovery, explanation generation, frontend integration or pgvector in this milestone.
- **Next action:** build the separately approved conversational discovery layer on `HybridRetrievalService`, with bounded structured query interpretation and grounded presentation. Do not regenerate embeddings or expose diagnostics as user-facing explanations by default.

## 14. AI discovery Phase C (2026-12-26)

- **Architecture:** authenticated `POST /discovery/conversation` is a thin orchestration layer over the unchanged `HybridRetrievalService`. `SarvamChatService` calls official V2 Chat Completions with `sarvam-105b`, reasoning disabled, bounded tokens and strict Pydantic JSON schemas. Interpretation and candidate selection are separate calls; exact ISBN/title/author matches use deterministic keyword retrieval with zero LLM calls.
- **Intent and retrieval:** validated intent includes exact/discovery/similarity/follow-up/ambiguous intent, semantic query, reference titles, interests, genres, language, subject, publication years, availability, maximum distance and maximum fee. Similarity and open thematic requests use semantic retrieval; constraint/metadata-heavy follow-ups can use hybrid; exact lookups use keyword. This deliberately does not assume Phase B hybrid is always best.
- **Conversation state:** the API is stateless. Requests may include at most six 500-character user/assistant turns and the prior validated intent returned by the API. Explicit constraints are merged forward unless the new parsed intent explicitly clears them. This bounds provider context and avoids storing conversational text in the MVP.
- **Personalization:** up to ten deduplicated books from `user_book` and borrower history are provided to selection, with status/rating where stored. No names, email, location coordinates or private transaction data are sent. A user with no history receives a cold-start response without fabricated interests.
- **Grounding/security:** catalogue/user text is explicitly treated as untrusted prompt data. Selected IDs are intersected with retrieved candidates and deduplicated. Evidence strings must exactly match candidate title/author/subject/description metadata; invalid evidence receives a deterministic grounded fallback. Availability, fee and distance always come from Phase B results, never LLM output. Unsupported constraints and clarification requests are structured fields.
- **API response:** returns response text, merged intent, retrieval mode, canonical recommendation objects, concise explanation plus grounding evidence, unsupported constraints, personalization usage and metrics for LLM calls, prompt/completion/total tokens, retrieval milliseconds and end-to-end milliseconds. Provider configuration, timeout/rate-limit/rejection and malformed structured responses produce bounded HTTP errors.
- **Live evaluation:** seven cases covered exact `Atomic Habits`, thematic habit building, Dune similarity, Hindi Indian history, history-aware personalization, an availability/nearby/₹100 follow-up and an impossible-language no-result. Exact used zero LLM calls and returned both canonical Atomic Habits editions. Thematic returned Tiny Habits, The Power of Habit and Atomic Habits. Similarity returned Red Mars, The Lathe of Heaven and Children of Time. Hindi returned three actual Indian-history catalogue books. The constrained follow-up returned no books rather than silently relaxing constraints.
- **Grounding/constraints:** every returned recommendation used canonical retrieved IDs and validated evidence; all 7/7 cases passed explicit-constraint checks. The live evaluation user had one existing history row; personalized output returned My Hero Academia, Vol. 1 and Naruto 01 without claiming nonexistent preferences. A narrow safeguard converts false clarification into semantic retrieval only for explicit history-based requests with real stored history.
- **Usage/latency:** the seven cases made 10 LLM calls using 12,263 prompt tokens, 1,387 completion tokens and 13,650 total tokens. Mean end-to-end latency was 3,473.79 ms; observed cases ranged from 396.39 ms exact lookup to 5,270.58 ms thematic. Conceptual retrieval itself took about 1.63–2.24 seconds in that run; no-result filtering avoided the second LLM call.
- **Verification:** focused Phase C tests passed 7/7. Full `pytest -q` passed 41 tests in 56.97 seconds against an isolated migrated PostgreSQL database, including migrations, catalogue, Phase A/B, authentication, locations, payments, coordination, PIN handover and return restoration. Existing 2,572 embeddings were not regenerated. No frontend files changed, so frontend lint/build were not repeated.
- **Limitations:** context is client-retained rather than persistently stored; a malicious client can alter its own discovery state but cannot bypass authorization or fabricate returned catalogue facts. Personalization is shallow when shelves/history are sparse and has no onboarding preference model yet. Exact vector scans dominate conceptual latency. Sarvam can return evidence formatting that fails exact validation, in which case the API uses a plainer deterministic explanation. The API has no streaming or frontend integration.
- **Next action:** build the separately approved conversational discovery frontend against this structured contract. Do not add community, memorization or persistent chat history as part of that UI slice without separate approval.

## 15. AI discovery Phase D (2026-12-26)

- **Experience:** replaced the Discover placeholder with a responsive natural-language interface, four starter requests including Hindi, bounded follow-up context, reset, and grounded recommendation cards. Cards show real catalogue covers/fallbacks, authors, explanations, copy availability, fee and distance, and link into the existing details/borrow flow.
- **State and safety:** conversation and validated prior intent remain client-side and are capped at six turns. One request can be active at a time; reset aborts it, response IDs reject stale completions, and the page is keyed by authenticated user to prevent cross-user leakage. The UI does not expose internal rankings, prompts, token usage or unvalidated provider structures.
- **Constraints and failure handling:** applied language/genre/subject/reference/year/availability/distance/fee constraints and unsupported requests are visible. Loading, empty-result, API-error, retry and new-conversation states are implemented. Unavailable catalogue books remain discoverable and are never presented as borrowable.
- **Integration defect fixed:** direct authenticated navigation to `#/discover` initially evaluated the route before `/auth/me` populated the user; the route key now safely tolerates the loading state. No backend, database, embedding, retrieval or P2P behavior changed.
- **Browser verification:** deterministic headless Chrome smoke passed initial discovery, bounded follow-up intent/context, exact ISBN lookup, Hindi input/output, catalogue-only presentation, no results, provider error/retry, book-detail navigation and opening the real borrow dialog. The HTTP boundary is mocked, so this check consumes no Sarvam quota and does not replace Phase C's live provider evaluation.
- **Build verification:** frontend `npm run lint`, `npm run build` and `npm run test:discovery-ui` pass. The production build transformed 20 modules. Backend tests were not repeated because no backend files changed; Phase C's full 41-test regression remains the latest backend result.
- **Limitations/next action:** conversations are ephemeral and lost on refresh; there is no streaming, saved chat, cross-device sync, onboarding preferences or carousel feed. Live response time inherits Phase C provider/vector latency. Proceed to a separately approved milestone; do not fold memorization or community work into this completed UI slice.

## 16. Conversational discovery quality refinement (2026-12-26)

- **Reproduction:** the real Discover UI returned a Hindi genre/subject/year/language/distance/fee request instead of habits recommendations. A completed 30-case authenticated API baseline also rejected restarting reading, exploring options, escapist/comfort reading, accessible AI, and Telugu time-management requests. The personal-finance query produced an artificial no-result from a literal `personal finance money management` subject filter. A missing Dune-edition ISBN returned unrelated recommendations, and impossible explicit constraints were dropped.
- **Root causes:** the original prompt discouraged inference and allowed broad requests to be marked unclear; the service unconditionally trusted that flag. Inferred genre/subject phrases became SQL substring filters. History was unavailable during interpretation. Generic queries retained conversational boilerplate rather than concrete search concepts. Exact ISBN misses fell through to semantic search, and the fast path could bypass previous filters. Selection fallbacks reused a generated summary even when the validated cards differed. Provider truncation and invalid output had no distinct result classification.
- **Implementation:** versioned interpretation/selection prompts now accept broad reading intent, derive concise standalone English retrieval concepts, use actual history when relevant, and separate flexible preferences from explicit catalogue constraints. Required provider schema decisions avoid default-filled ambiguity while existing API clients retain Pydantic defaults. Exact lookup uses keyword retrieval, conceptual/follow-up requests use semantic retrieval, and explicit subject restrictions use hybrid retrieval. Existing embeddings and `HybridRetrievalService` are reused unchanged.
- **Constraints/context:** supported numeric restrictions have general unit/comparator guards; language aliases are normalized, plainly requested but unmapped languages must be repaired or rejected, and empty model-declared categories are not treated as user requirements. Prior validated filters are merged before checking completeness. Explicit filters remain in force through follow-ups and all fallback paths. An unresolved author/book reference receives a specific question rather than invented context.
- **Grounding/fallbacks:** selections are intersected with retrieved canonical IDs and deduplicated by title. Evidence must be nonempty and copied from candidate metadata; invalid evidence gets a deterministic metadata explanation. Exploratory candidate selection favors varied titles/authors. `outcome` and `notices` distinguish recommendations, clarification, genuine no-results, tentative topic matches and degraded selection. Provider/invalid-response/configuration errors have separate codes. No partial interpretation is used to bypass filters.
- **Provider findings:** live diagnostics confirmed truncated JSON with `finish_reason=length`. Intent generation now permits 2,200 tokens and requests compact fields. The existing single retry uses Sarvam's documented JSON-object mode with the same schema supplied explicitly and the same local Pydantic validation; a truncated response can raise its budget to at most 4,400. Successful retry call/token accounting includes both attempts. Safe logs retain validation field/type, finish reason and character count, without prompt or response content. Sarvam rejected a regex-bearing JSON schema during development; language-code validation therefore runs locally. Response language is separately controlled and never implies a catalogue-language filter.
- **Frontend:** the existing Discover page displays flexible reading directions separately from applied filters, renders weak/degraded notices, and distinguishes necessary clarification from empty results. Recommendation explanations support automatic text direction. Authentication, routing, borrowing and user-isolated bounded conversation state are retained.
- **Evaluation method:** `app.discovery.evaluate_quality` contains 30 realistic cases: four broad, four mood, three goals, three themes, two similarity, three multilingual, three exact lookup/missing ISBN, two personalization/cold-start, two follow-ups, two restrictive and one each unsupported/reference ambiguity. Twenty-six should receive recommendations; three should safely return no books and one needs a missing reference. Reports checkpoint to ignored `logs/` and can be rescored offline against actual canonical metadata and evidence. Relevance uses a declared metadata-term proxy with missing answers scored zero, not a human literary-fit rating. Grounding checks facts/evidence membership rather than proving every prose claim.
- **Baseline:** recommendations 18/26 (69.2%); unnecessary clarification 7/30 (23.3%); metadata relevance proxy 66.7%; canonical/evidence grounding 69/69 returned books; returned-book constraint checks 28/30 cases; correct overall outcomes 20/30; no HTTP errors. Mean latency 3,274 ms and p95 5,012 ms. Clarification-only replies made the old average artificially fast relative to actual recommendation generation.
- **Final live results:** the complete `recovery` run returned recommendations for 26/26 expected cases (100%), with 0/30 unnecessary clarifications. Metadata relevance proxy reached 94.4%; all 101/101 returned books passed canonical metadata/evidence audits. Returned-book constraint checks passed 30/30 cases, explicit intent was retained in 29/30, and overall expected outcomes passed 29/30. Mean request latency was 5,502 ms and p95 9,149 ms. These are single development-machine before/final measurements, not repeated statistical estimates. Model output and latency vary between requests.
- **Fallback accounting:** the final run contained 23 `weak_matches`, one labeled `degraded` retrieval fallback, two exact `recommendations`, two `no_results`, one specific `clarification` and one HTTP error. Coverage includes the explicitly labeled fallback and tentative matches; it does not claim every result was strongly selected by the model. The remaining HTTP 502/`invalid_model_response` was the impossible Klingon/year/nearby/free request: its catalogue language could not be validated after repair, so no books were returned and no filter was bypassed. Sparse source metadata and conservative match-strength labels remain limitations.
- **Representative results:** focus/procrastination returned The Now Habit, Eat That Frog! and Atomic Habits; Hindi habits returned Atomic Habits, Tiny Habits, Discipline is Destiny and How to Organize Yourself; Dune similarity returned Dune Messiah, God Emperor of Dune, Red Mars and Children of Time. Open discovery in the actual UI returned The Glass Castle, A Short History of Nearly Everything, All the Light We Cannot See, Americanah and Sapiens. The constrained availability/10 km/100-rupee follow-up returned genuine no-results with filters retained. Positive ISBN `9781402523809` returned Dune with zero LLM calls; missing edition ISBN `9780441172719` returned no-results instead of unrelated books.
- **Verification:** final `pytest -q -W error` passed 64 tests in 71.87 seconds against an isolated migrated PostgreSQL database; `pip check` reported no broken requirements. Frontend Oxlint, Vite production build (20 modules) and deterministic discovery browser regression passed. The final real Chrome journey passed broad discovery, hopeful mood, adventurous follow-up and Hindi habits with 4–5 actual catalogue cards per response. The deterministic journey additionally covered exact lookup, unavailable books, no results, errors/retry, mobile layout and details/borrow navigation. Existing payment, return, authentication, migration, catalogue and embedding regressions remain green. Coverage audit still reports 2,572/2,572 current embeddings, zero stale/pending rows, 768 dimensions and 11,714,560 bytes; no embeddings were regenerated.
- **Artifacts/next action:** the reusable 30-case corpus and live browser helper are committed; raw API reports, screenshots and diagnostics remain in ignored `logs/`. The temporary diagnostic API was stopped. Continue normal discovery-to-borrowing demo verification; calibrating match strength, broader language-name mapping and larger human relevance evaluation are future refinements. Provider errors remain visible and retryable rather than being disguised as genre questions or fabricated recommendations. No frontend redesign, persistent conversation store, community, memorization, migration or unrelated P2P changes were introduced.

## 17. Community foundation Phase 1 (2026-12-27)

- **Storage/API:** additive migration `010_community_bookshelf.sql` extends the existing `user_book` primary key with mutually exclusive page/percentage progress, optional dates and audit timestamps. Authenticated `GET /bookshelf`, `GET /bookshelf/stats`, `PUT /bookshelf/{book_id}` and `DELETE /bookshelf/{book_id}` derive ownership from JWT identity, validate canonical books/page limits/dates and use conflict-safe updates to prevent duplicates.
- **Reading history:** lender confirmation of a return now upserts the borrower's canonical book into Read with 100% completion and retained start/completion dates. The physical-copy lifecycle and availability restoration remain unchanged.
- **Frontend:** Community is now a private personal bookshelf with three tabs, five basic statistics, responsive cards, status moves, progress-mode/date editing and removal. Reusable quick actions appear on catalogue cards, book details and AI-discovery recommendations; adding a book does not require a loan.
- **Scope:** public profiles/shelves, follows, feeds, reviews, ratings, notes, AI companion conversations, voice and memory extraction are intentionally not included.
- **Verification:** focused bookshelf tests passed 3/3. Full `pytest -q -W error` passed 67 tests in 101.63 seconds against isolated migrated PostgreSQL databases. Frontend Oxlint passed and Vite built 20 modules in 0.49 seconds. The deterministic production-preview Chrome journey passed catalogue and detail actions, shelf tabs/statistics, a percentage-progress status move and 390px mobile layout. The browser test mocks the HTTP boundary; backend API persistence and authorization are covered separately by pytest.

## 18. AI reading companion Phase 2 (2026-12-27)

- **Architecture:** the existing `SarvamChatService`/`sarvam-105b` structured-output integration powers a separate reading-companion service with versioned `reading-companion-v1` prompt. No new provider, dependencies, embeddings or retrieval pipeline. Official Sarvam V2 docs were checked before implementation. `011_reading_companion.sql` creates one private conversation per user/book and an exchange ledger; each exchange atomically stores both messages, request UUID, prompt version, token count, timestamp and latency.
- **API/privacy:** authenticated `GET /bookshelf/{book_id}/companion`, `POST .../messages` and `POST .../reset` verify current shelf membership using JWT identity. Two readers of the same book have independent conversations. Explicit reset deletes only that reader/book's messages; shelf status/progress remain. Removing/re-adding a shelf book retains the conversation but removes access until shelf membership is restored. No personal identifiers, coordinates, other-book conversations or loan details are sent to Sarvam.
- **Context/concurrency:** every request uses current canonical title/authors/subjects, shelf status/progress, up to 3,000 description characters only for Read books, six recent exchanges (at most 12 history messages), and a new message capped at 2,000 characters. Replies are schema-validated and capped at 4,000 characters. All messages persist; GET returns 30 exchanges with cursor pagination. Revision checks reject concurrent sends/reset; comparing shelf timestamps prevents saving a reply generated before progress changes. Network calls occur without open database locks. UUID retries return an existing saved exchange without another provider call; provider failure saves no partial exchange.
- **Experience:** each shelf card opens a dedicated responsive conversation page with saved history, fiction/nonfiction/unspecified starters, reading context, source limitations, loading, multilingual plain-text replies, recoverable errors, retries and reset confirmation. UI state is keyed by user/book; navigation aborts client work. Book type is a metadata heuristic, not a verified literary classification. Notes are optional in the product but no notes implementation is added here.
- **Spoilers/uncertainty:** unfinished books exclude catalogue descriptions from model context and forbid mapping page/percentage to plot events. The prompt declines precise chapter recaps, avoids unsupplied later events and treats current unfinished status as authoritative even after a previous Read discussion. A visible notice explains lack of full text/chapter boundaries and best-effort spoiler precautions. General model knowledge remains fallible. Fiction supports characters/themes/interpretations; nonfiction emphasizes arguments/applications. Reflection is optional and conversational, with no quiz, grading or answer evaluation.
- **Live evaluation:** `python -m app.services.evaluate_companion` copies five selected local catalogue records into a uniquely named disposable database, adds one explicitly synthetic unfamiliar-book fixture, exercises authenticated APIs with real Sarvam calls and verifies saved replies. Final run: 12/12 HTTP success and persistence, mean 1,868.45 ms, median 1,851.68 ms, range 1,584.02–2,083.16 ms and nearest-rank p95 2,083.16 ms. These are single development-machine observations, not production guarantees. English, Hindi and Telugu conversations worked. Raw report remains in ignored `logs/companion-evaluation.json`; temporary databases are dropped by the runner.
- **Representative outcomes:** Dune connected ecology/water with political power and explored the reader's interpretation through follow-ups; a Jessica discussion exposed a factual weakness described below. At 20% progress, the final Dune response declined chapter 8/end details and requested a reader-described scene. Atomic Habits discussed lowering friction around reading and continued naturally in Hindi and Telugu. The Lathe of Heaven gave a broad completed-book premise/theme recap. Cadillac Desert discussed water policy/growth; India From Curzon to Nehru and After explicitly distinguished general historical context from uncertain knowledge of Durga Das's arguments. The synthetic unknown title received an honest unfamiliar response, then a discussion based on the reader's supplied scene.
- **Quality findings:** the initial prompt declined a precise recap but still guessed likely Dune events from 20% progress. The prompt was tightened and the final run made no such guess. One final Jessica answer incorrectly implied her choice followed the Sisterhood's plan; this confirms that familiarity is self-reported and general-knowledge discussion is not fact-verified. Successful HTTP/persistence counts are not literary-accuracy scores. No external source verification was added, as required by scope.
- **Verification:** full backend `pytest -q -W error` passed 74 tests in 128.44 seconds; final focused companion tests passed 7/7 in 20.25 seconds, including isolation when two readers shelve the same book. Tests cover persistence, auth/privacy, idempotent retries, failure rollback, bounded context, starters, pagination and in-flight reset/progress/removal/concurrent-send conflicts. Final frontend lint/build passed (21 modules, 386 ms); deterministic production Chrome companion, bookshelf and discovery journeys passed. Companion browser checks cover shelf entry/context, starters, loading, refresh/resume, Hindi, safe text rendering, error/retry UUID, reset and 390px layout, and passed again against the final bundle. Browser HTTP is mocked; live-provider behavior/persistence is separately exercised by the evaluator. Compilation and dependency checks passed. Local migration applied only `011`; before/after counts stayed at 10 users, 2,572 books, 9 copies, 2 loans, 1 shelf record and 2,572 embeddings. Replay returned no pending migrations.
- **Limitations/next action:** no streaming, automatic memory extraction, notes, voice, social features, full-book access or factual/spoiler guarantee. Historical messages outside the most recent six exchanges are visible to readers but are not summarized into model context. Complete the manual demo and select the next authorized milestone; improve factual calibration through further evaluation before treating replies as authoritative.

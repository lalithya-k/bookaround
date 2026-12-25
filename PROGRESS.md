# BookAround — Implementation Progress

> Living document maintained by Codex. Record actual implementation and verification, not planned functionality. Read AGENTS.md, PRODUCT.md and PLAN.md before starting work.

## 1. Current status

- Last updated: 2026-12-25 (Razorpay test-mode provider verification)
- Current milestone: Paid P2P borrowing with Razorpay Checkout
- Overall status: Free borrowing remains green. A real Razorpay test-mode ₹1 Checkout, capture, server verification and paid readiness transition passed in an isolated database. The full refund is currently blocked by the Razorpay test account balance (98 paise available for a 100-paise refund); the application rolled back cancellation and preserved the reservation.
- Current branch: `feature/p2p-borrowing` (local only; not merged or pushed)
- Existing data: Preserved; migration `005` left 6 users, 5 books, 7 copies and 1 loan unchanged
- Next task: Ensure the Razorpay test balance can cover a full refund, then run a new isolated paid cancellation/refund verification. Configure and verify live webhook delivery after deployment.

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
| Schema management | Five ordered SQL migrations plus `python -m app.migrations`; lifecycle and paid-payment guards replay successfully and are idempotent. | DONE |
| Frontend | React 19.2.8 + Vite 8.3.4. Responsive authenticated SPA covers catalog/search, nearby copies, listing/management, lifecycle dashboards and history. | DONE |
| Authentication | Email/password registration, Argon2 hashes, JWT login/current-user endpoint and bearer dependencies. Copy/borrow identity is derived from the token. | DONE |
| Tests | Pytest creates and drops a uniquely named isolated PostgreSQL database; 20 migration/auth/P2P/voice/payment tests pass. | DONE |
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
- `user_book` and `copy_image` exist in the database but have no backend or frontend integration.
- Migrations `001_baseline.sql` through `005_razorpay_payments.sql` are recorded on the existing database. Applying migration `005` preserved all existing application rows and added empty payment, webhook-event and earnings ledgers.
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
| `GET /books/{id}/copies` | Uses the authenticated reader location; fee/distance filters work and no client user ID is accepted. |
| `POST /copies`, `GET /copies/mine` | Authenticated creation and owner inventory with book metadata are tested. |
| `PATCH /copies/{id}`, `POST /copies/{id}/unlist` | Owner-only management is implemented; reserved/borrowed copies cannot be edited or unlisted. |
| `POST /borrows` | Requires start/end dates, enforces owner maximum duration, derives borrower and stored fee server-side, and rejects self/duplicate/unavailable requests. |
| `POST /borrows/{id}/accept` | Atomically reserves the copy, cancels competing requests, and takes free loans directly to `READY_FOR_HANDOVER`; paid loans remain `ACCEPTED/PENDING`. |
| `POST /borrows/{id}/reject` | Copy owner authorization and complete response are tested. |
| `POST /borrows/{id}/handover` | Owner-only handover activates only free or server-verified paid loans during the agreed period. Hidden `/activate` alias preserves compatibility. |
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
| Physical copy listing | DONE | Create/list-owned/edit/unlist APIs and owner management UI are verified. |
| Nearby available copies | DONE | Distance/fee filters and private registration location work; browser geolocation and manual coordinates are supported. |
| Borrow request | DONE | Authenticated dates, maximum duration, self/duplicate/unavailable checks and cancellation are verified. |
| Owner accept/reject | DONE | Authorization, atomic reservation and concurrent acceptance protection are verified. |
| Payment integration | IMP | Real test-mode order, Checkout, capture and server verification passed. Refund logic remains contract-tested, but the real full refund is blocked because the test balance is 98 paise for a 100-paise refund. Live webhook delivery is unverified. |
| Handover and active loan | DONE | Free handover, date window, actor and transition checks are verified. |
| Borrower/lender dashboards | DONE | Incoming/outgoing, active borrowing/lending and role-specific lifecycle actions are integrated and browser-verified. |
| Return and availability restoration | DONE | Borrower initiation, owner receipt and availability restoration are verified. |
| Transaction history | DONE | Terminal borrowing/lending history is integrated in My Library; a separate transition audit log is not part of the current contract. |
| End-to-end lifecycle | IMP | The free journey remains browser-verified. The paid journey passed through `READY_FOR_HANDOVER` with real Checkout; provider refund completion remains blocked by the test balance. |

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
4. The live schema contains `user_book` and `copy_image`, which are absent from repository schema/migrations and application routes.
5. PRODUCT.md's free lifecycle is end-to-end through API and UI. Razorpay test-mode now provides the paid gate; actual payouts and security deposits remain explicitly deferred.
6. Git is now initialized and `main` is preserved; Phase 1 work is isolated on `feature/p2p-borrowing`.

## 5. Bugs, blockers and limitations

| ID | Severity | Description / impact | Status | Next action |
|---|---|---|---|---|
| D1-01 | Critical | No authentication/authorization; users and loan actors can be impersonated. | Resolved | JWT identity and owner/borrower authorization verified. |
| D1-02 | Critical | Accept/reject/activate omit required `returned_date`; mutation may commit and then return HTTP 500. | Resolved | Complete rows are converted to response models before transaction commit. |
| D1-03 | Critical | Return SQL is invalid and return lifecycle does not match requirements. | Resolved | Borrower return initiation and owner receipt confirmation are implemented and tested. |
| D1-04 | High | Copy creation success path raises a function-subscript error after commit. | Resolved | Correct query result is validated before commit and tested. |
| D1-05 | High | No reproducible schema/migrations; current database cannot be rebuilt reliably. | Resolved | Two ordered, replayable migrations and migration ledger added. |
| D1-06 | High | No payment model/provider or verified callback flow. | Implemented / partially live-verified | Provider Checkout, capture and verification passed. Fund the test balance and retry the existing refund; verify signed webhook delivery after deployment. |
| D1-07 | High | No dashboard/history APIs/UI, copy management UI, or owner workflow. | Resolved | Integrated dashboards, history, copy management and owner actions passed the browser journey. |
| D1-08 | Medium | Nearby `max_distance_km` and `max_fee` parameters are silently ignored. | Resolved | Both filters applied; fee filtering covered by API test. |
| D1-09 | Medium | Frontend hard-codes user 5 and backend URL. | Resolved | Active UI uses JWT identity and `VITE_API_URL` with a safe local default. |
| D1-10 | Medium | No automated tests; only audit smoke checks exist. | Resolved | Eight isolated API tests and an automated production-build browser journey cover the critical P2P path; component-level tests remain optional follow-up. |
| D1-11 | Process | Root is not a Git worktree, so changes cannot be safely reviewed/committed as planned. | Resolved | Git initialized with protected `main` and local feature branch. |

## 6. Decisions requiring product-owner input

1. **Authentication:** resolved for Phase 1 — email/password, Argon2 and JWT bearer tokens implemented.
2. **Payments:** resolved for this slice — Razorpay test mode charges the full accepted server-side rental fee before handover; free loans bypass Checkout unchanged.
3. **Cancellation/refunds/settlement:** resolved for this slice — borrower or lender may cancel before handover, captured payments are refunded, and actual lender payout/security deposits are deferred.
4. **Borrowing period:** resolved for Phase 2 — borrower-selected start/end dates must fit the owner's maximum `lending_days`; acceptance preserves the exact period.
5. **Location/handover:** confirm manual locality/coordinates and default radius. Recommended: store coordinates privately, expose only rounded distance/locality, and keep address/contact exchange outside the public discovery API.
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

Phase 3 verification used only uniquely prefixed disposable databases. The existing application database contents were preserved.

## 9. Session handoff

- **Last completed task:** Real Razorpay test-mode Checkout/capture verification plus free-flow regression.
- **Key files changed:** This progress record only; no application behavior changed during provider verification.
- **Database changes:** Verification used only `bookaround_test_live_razorpay`; the existing application database was not modified.
- **Verified working:** Real provider order and Checkout, ₹1 capture, server-side signature/provider verification, paid readiness/reservation, rollback on refund failure, and the complete free UI journey.
- **Known limitations:** The real full refund is blocked by a 2-paise test-balance shortfall. Live webhook delivery requires deployment. Actual payouts and security deposits remain deferred.
- **Next recommended action:** Ensure the Razorpay test balance is at least the next payment amount, then run one new isolated paid cancellation/refund journey. The prior disposable database was removed during required cleanup, so that application loan cannot be retried. Do not push or merge without approval.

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

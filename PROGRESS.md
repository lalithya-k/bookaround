# BookAround — Implementation Progress

> Living document maintained by Codex. Record actual implementation and verification, not planned functionality. Read AGENTS.md, PRODUCT.md and PLAN.md before starting work.

## 1. Current status

- Last updated: 2026-12-25 (Day 1 Phase 1 complete)
- Current milestone: Day 1 — Phase 1 identity, migrations and backend safety
- Overall status: Phase 1 verified; authenticated backend lifecycle foundation is ready for the remaining P2P flow
- Current branch: `feature/p2p-borrowing` (local only; not merged or pushed)
- Existing data: Preserved; all six pre-migration table row counts were unchanged
- Next task: Day 1 Phase 2 — copy management, requested borrowing periods, dashboards and the complete free-borrowing flow.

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
| Architecture | Small monorepo: synchronous FastAPI route functions call psycopg directly; React/Vite single-page frontend calls hard-coded REST URLs. No service/repository layer. | IMP |
| Backend | Python 3.13.5; FastAPI 0.141.1, Pydantic 2.13.5, psycopg 3.3.6, Uvicorn 0.54.0. Routers: users, books, copies, borrows. | IMP |
| Database | PostgreSQL 18.6. Six live tables: `users`, `books`, `physical_copy`, `copy_image`, `borrow_transaction`, `user_book`. Local `.env` supplies five DB settings. | IMP |
| Schema management | Ordered SQL migrations plus `python -m app.migrations`; baseline and auth migrations replay successfully and are idempotent. | DONE |
| Frontend | React 19.2.8 + Vite 8.3.4. One `App.jsx` supports catalog search, copy discovery and borrow request for hard-coded user ID 5. | IMP |
| Authentication | Email/password registration, Argon2 hashes, JWT login/current-user endpoint and bearer dependencies. Copy/borrow identity is derived from the token. | DONE |
| Tests | Pytest creates and drops a uniquely named isolated PostgreSQL database; five migration/auth/P2P API tests pass. | DONE |
| Documentation | Product/plan/progress docs exist; frontend README is untouched Vite template. No root/backend setup documentation. | TODO |
| Git | Git repository on `main` with local `feature/p2p-borrowing`; `main` is on origin and feature work remains local. | DONE |
| AI / payments / deployment | No Sarvam integration, payment provider integration, or deployment configuration. | TODO |

### Database details

- Live row counts at audit: 6 users, 5 books, 7 copies, 1 `REQUESTED` borrow transaction, 1 user-book row, 0 copy images.
- Existing loan/copy state is consistent for the sole request: loan 1 is `REQUESTED` and its copy remains available.
- Useful constraints exist for IDs, foreign keys, fee/rating/range checks, enumerated status strings, and unique usernames/ISBNs.
- A partial unique index prevents duplicate `REQUESTED` rows for the same copy/borrower.
- There is no database-backed guarantee limiting a copy to one `ACCEPTED`/`ACTIVE` loan. No migration can reproduce any current constraint.
- `user_book` and `copy_image` exist in the database but have no backend or frontend integration.
- Migrations `001_baseline.sql` and `002_user_auth.sql` are recorded in `schema_migrations` on the existing database.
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
| `POST /copies` | Fixed and tested; owner comes from JWT and forged owner fields are rejected. Response validation occurs before commit. |
| `POST /borrows` | Authenticated borrower is server-derived; self/duplicate checks and copy locking are retained. Requested dates remain Phase 2 work. |
| `POST /borrows/{id}/accept` | Copy owner authorization, row locking, cancellation and complete response are tested. |
| `POST /borrows/{id}/reject` | Copy owner authorization and complete response are tested. |
| `POST /borrows/{id}/activate` | Owner-confirmed handover sets dates and returns a complete validated response. Payment gating remains later work. |
| `POST /borrows/{id}/return` | Invalid SQL fixed; only the owner can confirm receipt, return date persists and availability is restored. A separate borrower return-request state remains Phase 2 work. |
| Dashboard/history APIs | Absent. |

## 3. Product requirement coverage

### Day 1 — P2P borrowing and lending

| Feature | Status | Evidence / remaining work |
|---|---|---|
| User identity and authorization | DONE | Registration/login/JWT verified; protected mutations use the token identity and lifecycle transitions enforce owner roles. |
| Canonical book catalog | IMP | Create/upsert, list/search and detail exist and read paths work. Needs reproducible schema/seed and stronger canonical-ID handling. |
| Physical copy listing | IMP | Authenticated copy creation is fixed and tested. List-owned/edit/delete/manage APIs and UI remain. |
| Nearby available copies | IMP | Authenticated distance/sort and fee/distance filters work. Location consent/update UI remains. |
| Borrow request | IMP | Authenticated identity, self/duplicate guards and locking are tested. Requested period and cancellation remain. |
| Owner accept/reject | IMP | Authorized transitions and complete responses are tested; dashboard integration remains. |
| Payment integration | TODO | No provider, payment data/status, callback, failure handling, refund, or settlement model. Free loans are not explicitly modeled. |
| Handover and active loan | IMP | Owner-authorized handover activation works; payment gating remains out of Phase 1. |
| Borrower/lender dashboards | TODO | No incoming/outgoing/active/history APIs or UI. |
| Return and availability restoration | IMP | Owner receipt confirmation and availability restoration work; borrower return initiation remains Phase 2. |
| Transaction history | TODO | Data is retained, but there is no query API/UI or transition audit trail. |
| End-to-end lifecycle | TODO | Cannot complete the PRODUCT.md acceptance journey. |

### Day 2 — Intelligent discovery

| Feature | Status | Evidence / remaining work |
|---|---|---|
| Catalog metadata and book details | IMP | Minimal metadata/read APIs exist; no descriptions, genres, covers, reviews, or catalog source. |
| Keyword search | IMP | Title/author `ILIKE` search works; this is not semantic search. |
| Reading shelves | IMP | `user_book` table exists with three statuses and ratings, but no API/UI. |
| Preferences, personalized feed, semantic search, AI recommendations/assistant | TODO | No implementation or Sarvam dependency. |

### Day 3 — Memorization and community

All specified notes, diagrams, companion, recall, profiles, follows, activity and review flows are confirmed missing. A rating column in the unexposed `user_book` table is not a review implementation.

## 4. Documentation/code discrepancies

1. The audited copy/return/response defects are resolved in Phase 1 and covered by isolated API tests.
2. Distance and fee filters now work and are covered by an API test.
3. The frontend still assumes pre-existing database user 5 and has no authentication UI. Protected copy/borrow calls now correctly require a bearer token; frontend integration is intentionally deferred beyond this backend phase.
4. The live schema contains `user_book` and `copy_image`, which are absent from repository schema/migrations and application routes.
5. PRODUCT.md requires agreed periods, payment consistency, handover confirmation, return initiation/receipt, dashboards/history, and authorization; none is end-to-end despite similarly named borrow routes.
6. Git is now initialized and `main` is preserved; Phase 1 work is isolated on `feature/p2p-borrowing`.

## 5. Bugs, blockers and limitations

| ID | Severity | Description / impact | Status | Next action |
|---|---|---|---|---|
| D1-01 | Critical | No authentication/authorization; users and loan actors can be impersonated. | Resolved | JWT identity and owner/borrower authorization verified. |
| D1-02 | Critical | Accept/reject/activate omit required `returned_date`; mutation may commit and then return HTTP 500. | Resolved | Complete rows are converted to response models before transaction commit. |
| D1-03 | Critical | Return SQL is invalid and return lifecycle does not match requirements. | Partial | SQL, authorization and receipt confirmation fixed; separate return initiation remains. |
| D1-04 | High | Copy creation success path raises a function-subscript error after commit. | Resolved | Correct query result is validated before commit and tested. |
| D1-05 | High | No reproducible schema/migrations; current database cannot be rebuilt reliably. | Resolved | Two ordered, replayable migrations and migration ledger added. |
| D1-06 | High | No payment model/provider or free/failed/callback flow. | Blocked on decision | Select provider/test mode and policy. |
| D1-07 | High | No dashboard/history APIs/UI, copy management UI, or owner workflow. | Open | Build after lifecycle contract is stable. |
| D1-08 | Medium | Nearby `max_distance_km` and `max_fee` parameters are silently ignored. | Resolved | Both filters applied; fee filtering covered by API test. |
| D1-09 | Medium | Frontend hard-codes user 5 and backend URL. | Open | Replace with authenticated session and environment API base. |
| D1-10 | Medium | No automated tests; only audit smoke checks exist. | Partial | Five backend API tests use an isolated PostgreSQL database; frontend component tests remain. |
| D1-11 | Process | Root is not a Git worktree, so changes cannot be safely reviewed/committed as planned. | Resolved | Git initialized with protected `main` and local feature branch. |

## 6. Decisions requiring product-owner input

1. **Authentication:** resolved for Phase 1 — email/password, Argon2 and JWT bearer tokens implemented.
2. **Payments:** choose provider and confirm sandbox/test credentials. Also define whether the MVP charges the full stored fee at acceptance or before handover, and explicitly approve a free-only first slice while credentials are pending.
3. **Cancellation/refunds/settlement:** define who may cancel in each pre-handover state, whether any test refund is required, and whether lender payout is explicitly out of scope (recommended for MVP).
4. **Borrowing period:** confirm borrower-selected start/end dates versus owner-defined fixed `lending_days`. Recommended: borrower requests start/end within an owner maximum; owner accepts that exact period.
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

No successful mutation was attempted during this audit, so the existing database contents were preserved. Browser-level interaction and a complete two-user journey were not possible because the required UI and secure lifecycle do not exist.

## 9. Session handoff

- **Last completed task:** Day 1 Phase 1 — migrations, authentication, server-derived identity, lifecycle defect fixes and isolated API tests.
- **Key files changed:** Backend migrations/runner, auth router/security/schemas, protected book/copy/borrow routes, tests, dependencies and this progress record.
- **Database changes:** Added `schema_migrations`, nullable `users.email`/`password_hash`, constraints and email index. No existing rows changed or removed.
- **Verified working:** Fresh migration, migration replay, registration/login/JWT, protected ownership, catalog reads, copy creation/filtering and request through return receipt.
- **Known limitation:** Existing legacy users have no credentials and need a later account-claim/reset path if they must log in. The current frontend has not yet been connected to authentication, as required by the Phase 1 scope boundary.
- **Next recommended action:** Stop after Phase 1; on approval, begin Phase 2 with authenticated frontend integration and the complete free-borrowing UX.

## 10. Milestone history

| Date | Milestone / task | Outcome | Commit |
|---|---|---|---|
| 2026-12-25 | Documentation setup | Initial progress template created; application status not verified | — |
| 2026-12-25 | Repository baseline audit | Verified runnable read slice, live schema and build; recorded critical Day 1 gaps and implementation order | Unavailable (not a Git worktree) |
| 2026-12-25 | Day 1 Phase 1 | Reproducible migrations, JWT authentication, authorized lifecycle fixes and isolated API tests completed | Local milestone commit on `feature/p2p-borrowing` |

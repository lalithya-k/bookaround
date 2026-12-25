# BookAround — Implementation Progress

> Living document maintained by Codex. Record actual implementation and verification, not planned functionality. Read AGENTS.md, PRODUCT.md and PLAN.md before starting work.

## 1. Current status

- Last updated: 2026-12-25 (repository baseline audit)
- Current milestone: Day 1 — P2P borrowing and lending
- Overall status: Read-only catalog/discovery slice runs; P2P lifecycle is incomplete and unsafe to demo end to end
- Current branch / commit: Unavailable — `C:\bookaround` is not a Git worktree
- Application code changed in this audit: None
- Next task: Implement the prioritized Day 1 vertical slice in section 7 after resolving the owner decisions in section 6.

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
| Schema management | No SQL schema, migration, seed, Docker, or setup scripts are present. The running database is the only schema source. | TODO |
| Frontend | React 19.2.8 + Vite 8.3.4. One `App.jsx` supports catalog search, copy discovery and borrow request for hard-coded user ID 5. | IMP |
| Authentication | None. APIs trust body/query user IDs; all state transitions are unauthenticated and have no actor/ownership checks. | TODO |
| Tests | No backend or frontend tests and no test configuration. | TODO |
| Documentation | Product/plan/progress docs exist; frontend README is untouched Vite template. No root/backend setup documentation. | TODO |
| Git | Repository root has no `.git`; status, branch, commit and diff history cannot be inspected. | BLOCKED |
| AI / payments / deployment | No Sarvam integration, payment provider integration, or deployment configuration. | TODO |

### Database details

- Live row counts at audit: 6 users, 5 books, 7 copies, 1 `REQUESTED` borrow transaction, 1 user-book row, 0 copy images.
- Existing loan/copy state is consistent for the sole request: loan 1 is `REQUESTED` and its copy remains available.
- Useful constraints exist for IDs, foreign keys, fee/rating/range checks, enumerated status strings, and unique usernames/ISBNs.
- A partial unique index prevents duplicate `REQUESTED` rows for the same copy/borrower.
- There is no database-backed guarantee limiting a copy to one `ACCEPTED`/`ACTIVE` loan. No migration can reproduce any current constraint.
- `user_book` and `copy_image` exist in the database but have no backend or frontend integration.

### Exposed API surface

| API | Finding |
|---|---|
| `GET /health`, `GET /db-health` | Verified HTTP 200. |
| `POST /users` | Implemented with validation and duplicate-username handling; no login/authentication. Success path not mutated during audit. |
| `POST /books` | ISBN upsert implemented; success path not mutated during audit. Nullable ISBNs are not canonical/deduplicated by the unique constraint. |
| `GET /books` | Verified HTTP 200 with search/pagination code and five seeded records. |
| `GET /books/{id}` | Verified HTTP 200 for book 1. |
| `GET /books/{id}/copies` | Verified location-based distance calculation and availability sorting. `max_distance_km` and `max_fee` are declared but ignored. Requires a client-supplied borrower ID and exposes owner IDs. |
| `POST /copies` | Insert is coded, but every successful insert will fail afterward because it reads `create_copy[6]` instead of `created_copy[6]`. Invalid owner path verified as HTTP 404. |
| `POST /borrows` | Request creation, server-stored fee, self-borrow check and duplicate-request check exist. Missing-copy 404 and self-borrow 400 verified. Identity is client-controlled and requested dates are absent. |
| `POST /borrows/{id}/accept` | Row-locks the copy, accepts one request, cancels other requests and marks the copy unavailable. No owner authorization. Response omits required `returned_date`, so a successful DB commit can be followed by HTTP 500 response validation. |
| `POST /borrows/{id}/reject` | State guard exists. No owner authorization; response has the same missing-field failure. |
| `POST /borrows/{id}/activate` | Sets start/due dates from copy lending days. No handover actor/confirmation or payment gate; response has the same missing-field failure. |
| `POST /borrows/{id}/return` | Broken SQL (`SET` assignments lack a comma), no two-step return/receipt flow, no actor authorization, and incomplete response. |
| Dashboard/history APIs | Absent. |

## 3. Product requirement coverage

### Day 1 — P2P borrowing and lending

| Feature | Status | Evidence / remaining work |
|---|---|---|
| User identity and authorization | TODO | Users can be created, but there is no authentication; every user ID and transition is forgeable. |
| Canonical book catalog | IMP | Create/upsert, list/search and detail exist and read paths work. Needs reproducible schema/seed and stronger canonical-ID handling. |
| Physical copy listing | IMP | Create schema/query exists but success response is broken. No list-owned/edit/delete/manage APIs or UI. |
| Nearby available copies | IMP | Distance/sort works against user coordinates. Fee/distance filters do not work; no location consent/update UI or explicit privacy policy. |
| Borrow request | IMP | Basic request and negative checks exist. No requested borrowing period, authenticated borrower, cancellation, or race-focused tests. |
| Owner accept/reject | IMP | SQL/state transitions exist, including a copy row lock, but are unauthenticated and successful responses are broken. |
| Payment integration | TODO | No provider, payment data/status, callback, failure handling, refund, or settlement model. Free loans are not explicitly modeled. |
| Handover and active loan | IMP | A generic `activate` transition exists; it is not tied to payment or authorized handover confirmation. |
| Borrower/lender dashboards | TODO | No incoming/outgoing/active/history APIs or UI. |
| Return and availability restoration | TODO | Current return endpoint has invalid SQL and collapses borrower initiation and owner receipt into one unauthenticated action. |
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

1. PLAN.md describes the prior backend/API baseline accurately at a high level, but route presence overstates usability: copy creation and return are broken, and accept/reject/activate can commit before returning HTTP 500.
2. “Distance and availability filtering” is only partial: availability and sorting work, while both documented optional filters are ignored.
3. The frontend is not a general book-list integration: it assumes pre-existing database user 5 and fixed `http://localhost:8000`, with no identity or configuration.
4. The live schema contains `user_book` and `copy_image`, which are absent from repository schema/migrations and application routes.
5. PRODUCT.md requires agreed periods, payment consistency, handover confirmation, return initiation/receipt, dashboards/history, and authorization; none is end-to-end despite similarly named borrow routes.
6. No repository history is available even though AGENTS.md/PLAN.md expect Git status and milestone commits.

## 5. Bugs, blockers and limitations

| ID | Severity | Description / impact | Status | Next action |
|---|---|---|---|---|
| D1-01 | Critical | No authentication/authorization; users and loan actors can be impersonated. | Open | Choose auth approach, then derive actor server-side. |
| D1-02 | Critical | Accept/reject/activate omit required `returned_date`; mutation may commit and then return HTTP 500. | Open | Centralize transaction serialization and add endpoint tests. |
| D1-03 | Critical | Return SQL is invalid and return lifecycle does not match requirements. | Open | Implement return-request and owner-receipt transitions. |
| D1-04 | High | Copy creation success path raises a function-subscript error after commit. | Open | Fix row reference and test transaction/response behavior. |
| D1-05 | High | No reproducible schema/migrations; current database cannot be rebuilt reliably. | Open | Capture baseline migration before feature schema changes. |
| D1-06 | High | No payment model/provider or free/failed/callback flow. | Blocked on decision | Select provider/test mode and policy. |
| D1-07 | High | No dashboard/history APIs/UI, copy management UI, or owner workflow. | Open | Build after lifecycle contract is stable. |
| D1-08 | Medium | Nearby `max_distance_km` and `max_fee` parameters are silently ignored. | Open | Apply filters and cover boundary cases. |
| D1-09 | Medium | Frontend hard-codes user 5 and backend URL. | Open | Replace with authenticated session and environment API base. |
| D1-10 | Medium | No automated tests; only audit smoke checks exist. | Open | Add isolated DB/API tests and frontend component checks. |
| D1-11 | Process | Root is not a Git worktree, so changes cannot be safely reviewed/committed as planned. | Blocked | Restore/init repository metadata or provide intended repo root. |

## 6. Decisions requiring product-owner input

1. **Authentication:** approve adding minimal password authentication with hashed passwords and bearer tokens, or define the hackathon identity provider. A user switcher alone does not meet the stated authorization requirement.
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

No successful mutation was attempted during this audit, so the existing database contents were preserved. Browser-level interaction and a complete two-user journey were not possible because the required UI and secure lifecycle do not exist.

## 9. Session handoff

- **Last completed task:** Full repository baseline audit and Day 1 gap analysis.
- **Files changed:** `PROGRESS.md` only. Frontend build generated `frontend/dist/` as a verification artifact.
- **Application/database changes:** None; database inspection was read-only and API mutation checks used failure paths.
- **Verified working:** Server startup, DB connectivity, catalog/search code path, book detail, nearby distance/sort, frontend dev startup, lint and production build.
- **Highest-risk gaps:** Authentication, broken committed-mutation responses, invalid return SQL, absent migrations/tests, and payment/lifecycle decisions.
- **Next recommended action:** Resolve section 6 decisions, then execute section 7 steps 1–5 as the first complete free-borrowing slice.

## 10. Milestone history

| Date | Milestone / task | Outcome | Commit |
|---|---|---|---|
| 2026-12-25 | Documentation setup | Initial progress template created; application status not verified | — |
| 2026-12-25 | Repository baseline audit | Verified runnable read slice, live schema and build; recorded critical Day 1 gaps and implementation order | Unavailable (not a Git worktree) |

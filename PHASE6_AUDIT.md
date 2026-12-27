# Phase 6 — Product polish and stabilization

Audit date: 2026-12-27. Severity here means P0 critical, P1 significant usability/reliability, P2 minor polish; these labels do not redefine PRODUCT.md's feature priorities. Scope is the implemented P2P, catalogue/discovery, community, companion, memories and voice journeys. Existing product requirements, providers, migrations and financial business rules are preserved. No dependencies, public deployment, push or merge were introduced.

## Findings and fixes

| ID | Priority | Root cause and impact | Resolution |
|---|---|---|---|
| SEC-01 | P0 | Default request-validation responses echoed submitted input, potentially including passwords/private text. | Return only field paths, error types and validation messages. All API responses use `Cache-Control: no-store` and `nosniff`. Regression checks ensure passwords are absent. |
| SEC-02 | P0 | Login/registration allowed unbounded expensive password work per client. | Bound attempts before hashing/verification: login 20/minute and registration 10/minute per client IP per process, with `Retry-After`, thread locking and at most 4,096 client buckets. Proxy headers are not read directly. See deployment limit below. |
| SEARCH-01 | P1 | Catalogue SQL matched the raw phrase while discovery tokenization discarded Unicode combining marks/punctuation. Voice sentence stops therefore changed matches. | Shared search-only Unicode NFC, lowercase, whitespace collapse and trailing sentence-stop handling. Preserve internal punctuation, scripts/marks, ISBN hyphens, `C++`, `C#`, apostrophes and colons. Escape SQL wildcard characters. Apply the same key to keyword/exact matching and normalize semantic retrieval queries. |
| SEARCH-02 | P1 | Discover textarea had no keyboard submission; lending's embedded search could submit its outer listing form. | Enter submits Discover and companion through native `requestSubmit`, sharing the button handler. Shift+Enter inserts a newline; composing IME Enter and key repeats do not submit. Lending Enter invokes its catalogue-search handler and prevents listing submission. Editorial review/comment/memory fields keep normal multiline behavior. |
| SEARCH-03 | P1 | Uncancelled catalogue requests could overwrite newer results. Pagination used the edited draft and inferred more pages from accumulated length. | Abort stale work, reject stale completions, block identical concurrent searches, retain the submitted query for paging, and derive `hasMore` from the latest page. A changed query can replace an in-flight initial load. |
| SESSION-01 | P1 | Expired credentials did not clear mounted private state; tabs could retain an old reader after another account signed in/out. Any restore failure deleted the token. | Authenticated 401s clear the matching session; storage changes unmount private state. Key the shell by reader. Network restore failures retain credentials and offer retry. Abort/ignore stale restoration responses. |
| PAY-01 | P1 | Failed Checkout scripts stayed mounted, making retries wait indefinitely. Dismissal could reject while server verification was running. | Remove failed scripts; allow reload. Track verification separately from completion, ignore duplicate callbacks/dismissal during verification, and close a failed checkout. Existing server-side payment/order/capture verification is unchanged. |
| P2P-01 | P1 | Form buttons and errors were inconsistent during copy/shelf/loan mutations; polling could overlap and outlive a coordination dialog. | Guard mutations, disable related actions, show editor errors where readers can see them, bound concurrent coordination reads, abort teardown reads and skip hidden-tab polling. Use local calendar dates and a dynamically valid end-date minimum. |
| VOICE-01 | P1 | Catalogue voice search could acquire a microphone after navigation, allow overlapping permission requests or update an unmounted page. Recorder error callbacks could proceed into transcription. | Track permission attempts, release late-acquired tracks, abort uploads on teardown, and stop recorder-error callbacks from uploading. Keep the original transcription visible; normalization happens only at search boundaries. Existing editable companion transcription and source-authorized playback remain intact. |
| META-01 | P1 | A hidden failed cover image could remain hidden after its URL changed. Library/copy APIs omitted available canonical cover metadata. | Track failures by URL and remount changed images; preserve fixed-size title fallbacks. Include canonical cover URLs in loan/owned-copy projections and use them consistently. Covers are lazy/async and do not send a referrer. |
| INPUT-01 | P1 | Registration requirements were only implied by browser rejection; blank names/titles/meeting details could reach storage. | Show username/password rules, align UI length limits with API rules, permit existing short-password login attempts, reject whitespace-only required fields, and include field names in validation feedback. Passwords are never trimmed. ISBN format compatibility is preserved; this phase does not claim checksum enforcement. |
| A11Y-01 | P1 | Dialogs lacked reusable focus management; long content could overflow and navigation focus remained on old controls. | Shared initial focus, Tab/Shift+Tab containment, Escape when idle, return focus, scroll lock, dialog semantics and bounded height. Add skip navigation, route focus/scroll reset, visible keyboard focus and reduced-motion support. |
| PERF-01 | P2 | Changing copy filters refetched unchanged book metadata; older filter responses could win. | Reuse the current page's canonical book metadata and abort superseded copy/filter requests. Catalogue and discovery retain existing results during refinement. |
| UI-01 | P2 | Dynamic scrollbars/loading replacement, long text and mismatched discovery CSS names caused avoidable shifts/inconsistent formatting. | Stable scrollbar gutter and catalogue status space, retained result cards, readable preserved paragraph breaks, wrapping, matching explanation styles and responsive dialogs. No quantitative CLS claim. |
| CLEAN-01 | P2 | An unused prototype had hardcoded localhost endpoints and obsolete unauthenticated borrow calls; frontend documentation was a Vite template. | Remove the unmounted `src/App.jsx` prototype and replace template documentation with actual setup/test instructions. Active pages have no intentionally inert feature controls or fabricated inventory. Empty states and intentional cover fallbacks remain. |

## Verification

The backend fixtures create, migrate and drop a uniquely named PostgreSQL database. Multi-user browser evaluators also use a disposable API/database; social readers now use separate Chromium storage contexts, matching separate browser profiles. Production application records are not reused as test mutation targets. Only a read-only catalogue equivalence check accessed the existing catalogue. Temporary tokens are not committed or written into reports.

Commands run from `backend`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -W error
.\.venv\Scripts\python.exe -m pip check
$env:BOOKAROUND_APP_URL='http://127.0.0.1:4173'
$env:BOOKAROUND_BROWSER_URL='http://127.0.0.1:9223'
$env:BOOKAROUND_SOCIAL_LEGACY_UI='1'
.\.venv\Scripts\python.exe -m app.services.evaluate_social
.\.venv\Scripts\python.exe -m app.services.evaluate_companion
.\.venv\Scripts\python.exe -m app.services.evaluate_memories
.\.venv\Scripts\python.exe -m app.services.evaluate_reading_voice
```

Commands run from `frontend` against the production preview:

```powershell
npm run lint
npm run build
npm run test:polish-ui
npm run test:discovery-ui
npm run test:bookshelf-ui
npm run test:companion-ui
npm run test:memories-ui
npm run test:reading-voice-ui
```

- Backend: 115 tests pass, including search normalization, credentials redaction, throttling, authentication, ownership/privacy, concurrency, catalogue, embeddings, provider failures, payment signatures/capture, PIN limits/reuse, returns, migrations, social, companion, memories and voice. `pip check`: no broken requirements.
- Frontend: lint passes without warnings; production build passes with 25 modules and approximately 99 kB gzipped JS. No dependency additions.
- Browser: all listed scripts pass. New checks cover real keyboard Enter/Shift+Enter/IME/duplicates, stale search completion, submitted-query pagination, lending Enter without a listing POST, cover fallback/recovery, dialog focus/Escape, Checkout retry/dismissal, network session recovery and session expiry. Existing scripts verify safe AI text rendering, Hindi, reset/retry, memory edit/delete/source navigation, actual Chromium MediaRecorder/WebAudio/HTMLAudio, permission/cancel/error recovery, playback controls/cache and 390px layouts.
- Multi-user real HTTP/PostgreSQL: profiles, follows, public/private projections, feed pagination/withdrawal, independent ratings/reviews, likes/comment ownership, registration/location changes, punctuated uppercased voice catalogue lookup, request/cancel/accept, private messages, borrower-only PIN, handover, return and restored availability all pass.
- Live companion: 12/12 API cases succeed and persist; mean measured request latency 2,175.45 ms. These include existing fiction/nonfiction/uncertain-title/spoiler and language cases; no general factual-accuracy guarantee.
- Live memories: 10/10 expected counts; all six saved excerpts grounded in reader text; 5/6 category matches; replay made zero provider calls. Eight extraction calls used 4,373 tokens. Category boundaries remain subjective.
- Live voice: two English/Hindi Bulbul→Saaras round trips transcribed the synthetic text exactly in this run; two TTS and two STT calls, zero provider calls for repeated synthesis. 217 synthesized characters and 16 seconds of recognition total an estimated ₹0.56467 before taxes at configured rates. This does not establish microphone or general recognition quality.
- Existing-catalogue read-only check: `Homo sapiens`, `Homo sapiens.` and `  HOMO   SAPIENS. ` return identical canonical IDs; `Sapiens`/`Sapiens.` also agree. Matching is over actual metadata, not an invented alias between different titles.
- Initial browser failures exposed a disabled search during initial loading and a test browser without a synthetic microphone. The search control was fixed; voice was rerun in an isolated fake-device Chromium. The new Checkout fixture's early-document interception was corrected. All affected checks subsequently passed.

Ignored `logs/` holds browser screenshots and synthetic evaluation reports. No recordings, credentials or generated build output are committed. Run reports are evidence for these cases, not a penetration test, load test, full screen-reader audit or every-device certification.

## Remaining limitations and deployment readiness

**Ready for the tested localhost/demo journeys. Not approved or verified for unrestricted public production.** No public deployment was performed.

| Priority | Remaining item | Deployment implication |
|---|---|---|
| P1 for public deployment | Authentication throttling is bounded in one process; multiple workers/IP rotation require a shared gateway limit. Social anti-spam/moderation/report/block controls remain outside approved MVP scope. | Configure trusted proxy forwarding and shared edge limits; review abuse controls before inviting an untrusted audience. |
| P1 for paid production | Existing Razorpay integration is explicitly test-mode. Real refund funding/settlement and deployed webhook delivery remain unverified; prior test-balance limitations are not resolved here. | Free lifecycle and mocked-provider/backend paid contracts pass. Checkout recovery browser tests use a deterministic boundary; this phase does not claim a new real paid Checkout/refund exercise. |
| P1 for public deployment | HTTPS hosting, production CORS origins, secret rotation, backups, monitoring and deployed smoke testing have not been exercised. JWTs remain in local storage and have no server-side revocation/password recovery workflow. | Supply deployment controls and perform a separate approved release verification; existing text rendering and restricted source access reduce but do not eliminate XSS/session risks. |
| P2 | Remote covers can be missing; metadata can be sparse; semantic retrieval is an exact vector scan at current catalogue scale. | Fallbacks are visible and truthful. No new image/vector infrastructure or search index was introduced. |
| P2 | Memory category match was 5/6; AI familiarity, relevance and spoiler safeguards remain best effort. | Preserve uncertainty/source notices; broader evaluation is future work. |
| P2 | Real phone microphones/speakers, Safari, additional language quality and quantitative performance/accessibility audits are unverified. | Perform the manual device pass below. Only Chromium viewport responsiveness and synthetic-media behavior are demonstrated. |
| Existing scope gap | Onboarding preference UI/carousel feed, independent notes/diagrams and other deferred product features are not implemented by Phase 6. | No dormant controls were added or represented as complete; broader PRODUCT.md completion is not claimed. |

## Manual release rehearsal

1. Use two separate browser profiles. Register/sign in, check validation guidance and location selection, then search a title with/without punctuation and mixed case/spacing. Try ISBN and Hindi/Telugu text.
2. In Discover, use Enter, Shift+Enter and button submissions; refine/reset/retry and open a real book. Search within List a book with Enter before listing a physical copy.
3. As borrower/lender, request and accept, coordinate privately, verify the borrower's PIN in person, request a return, confirm receipt and check availability. Repeat the approved Razorpay test-mode flow and funded refund with webhook delivery in the deployment environment.
4. Save a shelf entry, chat privately, record/edit/send a reflection, listen/pause/resume/replay and review/edit/delete a memory. Deny microphone access and confirm text works. Repeat on a physical phone in English/Hindi.
5. Publish one shelf entry/review, follow from the other account, interact, then withdraw visibility and refresh the other reader's feed/profile. Confirm private progress, messages, memories, emails and exact locations stay private.
6. Test 390px and desktop layouts, keyboard-only dialogs/navigation, expired sessions and a temporary API outage. Review the remaining deployment items before requesting public release approval.

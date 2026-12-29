# BookAround — Product Requirements

## 1. Vision
BookAround is an AI-powered social reading platform that helps people discover, access, read, connect and retain knowledge from books.

**Discover more. Read more. Remember more.**

The Sarvam AI hackathon track is Read More Books and Memorize. The product supports the full reading journey through four connected pillars: P2P borrowing, intelligent discovery, community and memorization.

## 2. Delivery scope
Deliver a functional MVP in three implementation days, followed by two days of refinement. P0 means required for the intended MVP; P1 means stretch scope; P2 means deferred. If P0 scope exceeds available time, raise the tradeoff with the product owner rather than silently dropping features. Preserve existing working functionality.

## 3. P2P borrowing and lending

### P0
- List, edit and manage physical book copies with condition, location, rental fee and availability.
- Discover nearby copies with distance and availability; do not expose private residential addresses publicly.
- Let readers choose or update one area by searching locality, city or PIN code, or by consenting to browser location. Store coordinates privately for distance calculations and show a readable area name instead of raw coordinates.
- Let lenders provide an approximate public pickup locality plus exact meeting instructions. Show only locality and distance during discovery; reveal exact instructions only to the accepted borrower and lender.
- Request to borrow a copy for an agreed period; owner accepts or rejects.
- Integrate a payment provider for paid borrowing; support free borrowing without payment.
- Confirm handover, track active loans and due dates, initiate returns and confirm receipt.
- Show incoming/outgoing requests, active loans and borrowing/lending history.
- Create one private transaction conversation after acceptance for pickup and return coordination. Use authenticated REST polling, not general or real-time messaging.
- Give the borrower a secure one-time handover PIN at `READY_FOR_HANDOVER`; require the lender to verify it before activation, with attempt limits and no reuse.
- Prevent self-borrowing, unauthorized transitions and overlapping accepted loans for the same copy.

### Lifecycle
Discover → Request → Accept/reject → Payment if applicable → Coordinate pickup → PIN-verified handover → Active loan → Coordinate return → Return requested → Return confirmed → Available again.
Handle cancellation and payment failure without incorrectly marking a loan active. Keep payment and loan status consistent; payment success must be verified server-side.

### P1
Waitlists and overdue reminders.

### Acceptance criteria
Two distinct users can list with a public pickup point, locate, request, accept, privately coordinate, pay (test mode acceptable if approved), complete PIN-verified handover and return a copy. Exact meeting details and transaction messages remain participant-only. Both dashboards reflect the correct state; availability is restored only after return confirmation. Free borrowing and failed payments are handled correctly.

## 4. Intelligent discovery

### Catalogue foundation (completed 2026-12-26)
- Open Library is the primary catalogue metadata source. BookAround persists canonical records locally; the provider API is not used as the runtime application database.
- Catalogue records and locally available physical copies are distinct. One canonical `book_id` is reused by copies, loans and future shelves, reviews, notes and recommendations.
- The initial catalogue contains 2,505 Open Library records across fiction, nonfiction, classics, self-help, science, technology, history and Indian literature, plus preserved community-added books.
- Stored metadata includes authors, description where supplied, subjects, ISBN-10/13, cover URL, publication year, languages, external source identity and provenance. Missing source metadata remains missing rather than being generated.
- Embeddings, semantic search and recommendations remain explicitly out of scope for this milestone; the stored description/authors/subjects fields are ready for those future pipelines.

### Phase A semantic foundation (completed 2026-12-26)
- Every canonical catalogue book has one current, persistent 768-dimensional `embeddinggemma-2` vector generated through Sarvam Token Factory from grounded title, author, subject and available description metadata.
- Embeddings are versioned and content-hashed so missing or changed metadata is regenerated while unchanged records are skipped. Generation is batched, transactional, resumable and idempotent.
- Exact semantic retrieval supports English and Hindi queries and now powers the user-facing grounded conversational discovery experience through Phases B–D.

### Phase B hybrid retrieval (completed 2026-12-26)
- Authenticated discovery combines the existing catalogue keyword signals with exact semantic ranking over current `embeddinggemma-2` vectors using Reciprocal Rank Fusion.
- Exact ISBN, exact title, exact author and strong title matches receive explicit priority. Relevance remains primary; physical-copy availability is returned as grounded metadata and excludes candidates only when the reader explicitly requests an availability, fee or distance filter.
- Missing or metadata-stale vectors are excluded from semantic scoring without removing the canonical book from keyword discovery. Results retain canonical IDs and expose bounded internal ranking diagnostics for evaluation and the upcoming conversational layer.
- Phase B adds no LLM query interpretation, generated explanation, personalization or frontend behavior.

### Phase C conversational discovery (completed 2026-12-26)
- Authenticated readers can submit multilingual natural-language discovery requests and bounded follow-ups. Sarvam `sarvam-105b` returns strictly validated intent and candidate-selection structures; exact catalogue lookups avoid unnecessary LLM calls.
- The interpreter extracts semantic intent, reference books, interests, genres, language and supported availability/year/distance/fee constraints, then selects keyword, semantic or hybrid Phase B retrieval without changing the retrieval implementation.
- Existing reading shelves and borrowing history are supplied when present; new readers receive cold-start results without invented preferences. Explicit constraints persist across follow-ups unless explicitly cleared.
- Recommendations are restricted to retrieved canonical IDs. Returned metadata, availability and fees always come from BookAround; evidence must match stored candidate metadata, with deterministic grounded fallback when model evidence is invalid.
- Phase C provides the stateless backend contract used by the Phase D frontend. Conversation persistence, onboarding preferences and recommendation feeds remain separate milestones.

### Phase D discovery experience (completed 2026-12-26)
- Authenticated readers can ask natural-language or exact catalogue questions, use multilingual starter prompts, and refine results through bounded follow-ups retained only in their current browser session.
- Recommendation cards show canonical covers, titles, authors, grounded explanations and real copy count, minimum fee and nearest distance where available. Catalogue-only books remain visible and all cards link to the existing details and borrowing journey.
- The UI clearly presents applied and unsupported constraints, loading, no-result and recoverable provider-error states. Reset aborts active work, and session changes remount the experience to prevent conversation leakage between readers.
- Internal ranking diagnostics, prompts, token counts and raw model structures are not shown. Streaming, saved conversations, onboarding preferences and personalized feeds remain out of scope.

### Discovery quality refinement (2026-12-26)
- Broad, exploratory, mood-based and goal-oriented requests receive starting recommendations without requiring a genre, title or reading history. Search concepts and inferred reading preferences are flexible; only explicit catalogue restrictions become mandatory filters.
- Conversation replies retain explicit filters until the reader removes them. Missing references receive a specific question; broad tastes do not block retrieval. Readers can optionally refine actual recommendations.
- Empty results, tentative topic matches, invalid structured responses and provider outages have distinct outcomes. Tentative or degraded retrieval matches are labeled, and explicit constraints are never removed as a fallback.
- Recommendation metadata and evidence remain restricted to retrieved canonical records. Response language is distinct from catalogue-language filtering, and exploratory selection favors varied titles and authors.

### P0
- Onboard readers by selecting preferred genres and a few books; allow preferences to be updated.
- Provide a Netflix-style personalized feed with book carousels: based on interests, because you liked, similar to previous reads, available nearby, and popular among followed readers where data exists.
- Support semantic natural-language search across available catalog metadata.
- Provide AI recommendations with meaningful explanations and links to real catalog entries.
- Provide a conversational 'What should I read?' experience using mood, interests, goals and preferences.
- Book detail pages show metadata, ratings/reviews and nearby available copies.
- Maintain Want to Read, Reading and Completed shelves.

### P1
Evolving recommendations from reading history and voice-based discovery using Sarvam.

### Acceptance criteria
A new reader can select preferences, see a relevant feed, search by meaning, ask for a recommendation and open a real book detail page with nearby copies when available. Handle cold starts and empty results without inventing availability.

### Pre-deployment catalogue and nearby browsing (approved 2026-12-29)

- Catalogue entry points share Unicode-aware case/whitespace/punctuation matching, partial titles, conservative word typos and generic English cardinal-number equivalence. Exact ISBN/title/author signals retain priority; stored metadata and embeddings are unchanged. Missing catalogue titles/aliases remain coverage gaps, never generated records.
- Overview uses a daily/session-stable rotation of real catalogue records with author and descriptive metadata, with no AI call. Its inline catalogue microphone requests English only. AI Discovery and the reading companion remain multilingual; Discovery shows clickable English/Indian-language examples that change between visits or with More examples, without animation.
- List a Book uses a searchable selectable list with title/author/cover, visible selection and normal listing validation. Search Enter does not submit the listing.
- Overview's Available near you section links to View All without a query. Authenticated results exclude the reader's own copies and all unavailable states; nearest/fee order, free-only and distance filters use real stored fees, locations and availability. Unknown distances stay unknown and fail radius filters. Results open the existing book/borrowing workflow.
- Manually searched locations stay fixed. Explicit Use my current location opts that account/browser into one refresh on future app opens only when permission is already granted. Denial, unsupported APIs, timeout/geocoding/network failure retain the last saved location; navigation does not request location and there is no continuous tracking. The opt-in is scoped to this browser rather than synchronized across devices.

## 5. Community

### P0
- Reader profiles, public reading shelves, follow/unfollow, followers and following.
- Reading activity feed from followed readers: started/completed books, reading-list additions and published reviews, subject to visibility preferences.
- Book ratings and reviews; readers can edit/delete their own contributions.

### P1
Discover similar readers; likes and comments on activity.

### P2
Book discussion groups and general reader-to-reader private messaging. Transaction-specific borrower/lender coordination is part of the P2P P0 flow.

### Acceptance criteria
A reader can follow another reader, see permitted reading activity and publish a rating/review visible on the relevant book page. Private notes and private activity must not leak into the public feed.

### Phase 1 community foundation (completed 2026-12-27)
- Each authenticated reader has one persistent personal bookshelf over canonical book IDs with Want to Read, Currently Reading and Read states.
- Books can be added independently from catalogue, detail and AI-discovery results without borrowing a physical copy. A single `(user_id, book_id)` record prevents duplicates and supports status moves.
- Reading progress supports either current page or percentage, plus optional start and completion dates. Basic totals cover shelf size, active books, completed books, recorded pages and completions this year.
- Confirming a borrowed-book return creates or updates the borrower's Read record so completed borrowing contributes to reusable reading history.
- This phase is private and personal. Public profiles/shelves, follows, activity, ratings and reviews remain later community phases; notes, voice and memory extraction remain separate memorization work. Phase 2 adds companion conversations below.

### Phase 5 community social features (2026-12-27)
- Extend Community with a feed and reader discovery while retaining the existing personal bookshelf. Reader profiles are public within the signed-in community, with username, optional bio, follower/following counts, public shelf entries and statistics computed only from those public entries.
- Follow/unfollow is idempotent and disallows self-following. Reader discovery uses overlap with candidates' public books and catalogue subjects, not locations, AI calls or new recommendation infrastructure. A username directory handles cold starts.
- One independent rating/review per reader/canonical book supports integer ratings 1–5, optional text, edit/delete, public/private visibility, public aggregates, likes and comments. Reviews do not require a loan or shelf membership and survive shelf removal. Only authors can edit/delete their review or delete their comments.
- Following and Everyone feeds show newly shared public shelf additions, reading starts/completions and published ratings/reviews, with cursor pagination and links to profiles/book details. Repeated status writes, progress-only changes and review text edits do not create duplicate posts.
- Existing/new shelf entries, migrated ratings and activity sharing default private/off. Each shelf entry and review has explicit visibility; a separate profile switch controls future feed sharing. Making an entry/review private or turning sharing off withdraws relevant feed history. Turning sharing back on does not backfill private/withdrawn history; explicitly republishing a review is a new publication.
- Public projections exclude email, precise location, payment/loan details, progress/dates, AI conversations, memories and personal reflections. Nothing copies private reading content into social posts automatically. User-authored public reviews/comments may contain spoilers and personal information they choose to publish.
- No direct messaging, book clubs, real-time notifications, gamification or complex social recommendation algorithms.

## 6. Memorization and AI reading companion

### P0
- Create, edit, delete and organize private notes associated with books, optionally by chapter/topic.
- Generate mind maps and flowcharts from selected notes using AI; render structured diagrams and allow regeneration.
- Provide a private book-specific AI reading companion using catalogue metadata, bookshelf status/progress and bounded conversation history, without requiring notes.
- Encourage natural active recall through optional reading reflections. Phase 2 has no quizzes, grading or answer evaluation.

### P1
Flashcards, simple spaced repetition, revision reminders and voice-based recall using Sarvam.

### P2
Manual drag-and-drop diagram editing.

### Acceptance criteria
A reader can resume a private conversation for each bookshelf book, discuss ideas and interpretations, and reflect naturally without notes or grading. Unfinished-book conversations take spoiler precautions and acknowledge unreliable chapter boundaries. Notes and diagrams remain separate future work, with private persistence and validated outputs required when implemented.

### Phase 2 AI reading companion (2026-12-27)
- A dedicated conversation opens from each personal shelf book. Conversations persist by authenticated user and canonical book, including across completed returns and shelf removal/re-addition; access requires current bookshelf membership.
- Sarvam `sarvam-105b` supports discussion of fiction/nonfiction, characters, themes, general recaps, personal interpretations and optional reflections in the reader's language. Metadata-based starters adapt to inferred book type; uncertain metadata receives general prompts.
- Context includes book metadata, current status/progress and the latest six exchanges. Earlier saved messages remain available through history pagination. No external content retrieval or full-book/chapter source is available; confident general model knowledge can assist but is fallible.
- For Want to Read/Currently Reading, do not infer plot location from pages/percentage or introduce unsupplied later events. Precise chapter recaps and guaranteed spoiler-free answers are unavailable. Sparse or unfamiliar books invite honest uncertainty and discussion of reader-described material.
- Readers can reset their saved conversation after confirmation. Provider failures retain existing messages and permit retry; concurrent sends/reset/progress changes cannot silently overwrite each other.
- Automatic memory extraction, notes, diagrams, voice and social features are outside this milestone.

### Phase 3 reading memories (2026-12-27)
- Select meaningful reader-authored excerpts from saved companion exchanges using structured Sarvam 105B output. The pre-deployment fix approved on 2026-12-29 automatically saves validated reflections without a manual save action. Categories distinguish personal reflections, key takeaways, character/story memories and interesting ideas. Greetings, trivial replies, unrelated requests and unadopted assistant claims are excluded.
- Store each memory privately by user and canonical book, with source conversation/exchange, original excerpt, editable Unicode plain text and timestamps. These are reader recollections rather than independently verified book facts. Editing never changes the original provenance.
- Reading Memories supports book-wise filtering, editing, deletion and revisiting the source excerpt. Saved memories survive conversation reset; the source exchange becomes unavailable but the original excerpt remains.
- Remember This? now uses the approved progressive retention schedule below, replacing the original seven-day restriction. It remains an in-app reminder with no grading or answer evaluation.
- A shared pipeline reads persisted exchanges regardless of input method. Checkpoints prevent successful batches from being processed again; trivial/duplicate prefilters and near-duplicate validation limit unnecessary calls and duplicate memories. Extraction failure must never interrupt the companion reply.
- Plain `text` is the reusable memory content for future Bulbul playback. Phase 3 adds no Saaras/Bulbul calls, speech fields, vector infrastructure, quizzes, flashcards, push notifications or community social features.

### Phase 4 voice-based reading companion (2026-12-27)
- Optional microphone messages use Saaras through the authenticated backend. Record, stop, cancel and retry; review/edit recognition before explicitly using and sending the transcript. Text remains available without microphone permission or working voice services.
- Listen to saved companion responses and reading memories with Bulbul. Pause, stop and replay; optional automatic playback applies only to new replies and is disabled by default. One shared listening preference now translates different-language text before synthesis, as specified below.
- Voice-confirmed messages enter the existing conversation and memory pipeline unchanged. Memory content remains private Unicode plain text with no speech-specific schema changes.
- Backend verifies PCM audio format, bytes and actual duration, authorizes each saved-text playback, chunks long synthesis requests, bounds ephemeral audio caching, and records provider attempts/latency/estimated cost without storing recordings or transcripts in telemetry.
- Saaras v4 REST supports English and 22 Indian languages; Bulbul v4 Flash REST supports English and ten Indian languages. Provider availability and quality vary. Use HTTPS or localhost for microphone access, acknowledge recognition errors and browser autoplay restrictions, and preserve the text fallback.
- No real-time streaming, continuous listening, voice cloning, additional retrieval or complex audio infrastructure.

## 7. Shared product experience

### Natural retention refinement (2026-12-27, approved scope)
- Discuss (default/free-form), Recall, Reflect and Revisit reuse the existing Sarvam 105B conversation pipeline. Replies favor concise reader-to-reader discussion and occasional single follow-ups, with fiction/nonfiction context, gentle recall cues, uncertainty and existing progress/spoiler safeguards. All modes may use up to three saved private memories for that reader/book, never another reader's memories or unapproved legacy suggestions. Explicit personal context in the latest reader message overrides older assistant uncertainty or saved interpretations.
- Meaningful reader-authored moments are automatically captured privately and immediately available in **Your Reading Memories**, with subtle capture confirmation in the companion. Readers can edit or delete saved memories. Existing saved memories and legacy suggestions retain their state; legacy suggestions can still be saved/edited/dismissed. Original provenance is immutable, duplicate/dismissed excerpts are suppressed, and extraction stays best effort and input-method independent. This 2026-12-29 change supersedes the manual approval requirement.
- New saves are first due after one day. Explicit completion of a due **Scheduled revisit** advances to intervals of 3, 7, 14 and subsequently 30 days from completion. **Revisit now** is always available and never advances the schedule. Present a book/category-aware prompt before revealing the reflection; allow optional text/voice response, reveal, explicit completion and optional companion continuation, without correctness evaluation. Draft responses are not persisted unless explicitly sent to the companion.
- Reading Memories lives within My Bookshelf, including book-specific companion access; Overview/Home no longer contains the full memory section. Reading Memories separates due prompts from all saved memories, retains book filters/edit/delete/listen and supports immediate save visibility without a manual-refresh dependency. Capture is independent of the revisit schedule. This is simple in-app scheduling, not a scheduler service, notifications or a flashcard engine.
- Shared English/ten-Indian-language listening uses Sarvam text language identification, same-language bypass, Mayura translation when needed and Bulbul synthesis. Failures never silently play English; originals remain unchanged. Private caches/usage accounting include identification, translation, target language and model/configuration. No new retrieval/vector pipeline is introduced.
- Existing navigation, P2P, discovery and community privacy remain intact. Review is required before committing or pushing this refinement.

### Final navigation and information architecture (2026-12-27)
- Desktop/mobile order: Home, Discover, My Bookshelf, Community, Borrow & Lend, Profile, with the existing List a book action.
- My Bookshelf owns Want to Read, Currently Reading, Read, progress, private reading statistics, book-specific AI Reading Companion with existing voice, and private Reading Memories.
- Community owns social feeds, reader discovery, public profiles/bookshelves, ratings/reviews, follows and existing interactions. Personal conversations, reflections and memories remain private; existing visibility controls are unchanged.
- Borrow & Lend replaces My Library and retains physical copies/listings, borrowing/lending, handover/returns, history, payments and earnings.
- Preserve legacy links through redirects and reuse existing components, API contracts and persisted data; no feature expansion or full redesign.

- One account and coherent navigation across discovery, borrowing, community and reading workspace.
- Reuse the same canonical book identity across listings, shelves, reviews and notes.
- Provide loading, empty, error and success states; usable responsive interface.
- Authentication and ownership checks for private data and mutations.
- Seed realistic demo data and provide a reproducible end-to-end demo without misrepresenting sample data as real.

### Final usability refinement (approved 2026-12-29)

- Shelf status and save are one connected control: Add to Shelf for new records and Save Changes for existing status changes, with unsaved/success/error feedback. Progress editing uses Save Progress. Known catalogue totals default to pages with derived percentage; unknown totals default to percentage and retain legacy page counts. The database keeps one progress basis, never both. Omitted fields preserve existing progress/dates; explicit edits replace the selected basis. Marking a new Read transition completes progress, while existing legacy records are not silently rewritten. Edition differences are explained; percentage is available when the shared catalogue total is unsuitable. Want to Read clears reading progress/dates only after an explicit save, with a warning.
- Everyone excludes the current reader's own activity before pagination. Their shared public activities remain on their profile. Existing public/private shelf, review, follow and activity-sharing controls remain authoritative; private conversations/reflections/memories never enter social projections.
- My copies has an actual owned-row count consistent with its existing list, including unavailable/unlisted owned copies. Mutations and navigation reload data; count failures do not fabricate a zero.
- Preserve Home query/page extent, relevant filters/tabs, Discovery drafts and scroll within the signed-in SPA session, including back/forward. Only view preferences are remembered; server data reloads and AI requests are not replayed. Logout/account changes and hard reload clear this in-memory state. Scroll restoration is bounded and may clamp when data/content changes.
- Authentication's shared story/brand/form-tab positions remain stable between modes. Registration requirements and specific accessible field errors mirror backend rules, including Unicode password length and optional location; no new password policy. Server authentication/security rules remain unchanged.
- Keep the established navigation and visual language. Verify local usability and explicitly record unverified production controls rather than claiming deployment readiness from a build alone.

## 8. Sarvam AI integration
Use Sarvam LLM meaningfully for discovery and knowledge retention, including recommendations, grounded reading assistance, diagrams and recall. Speech-to-text for discovery or recall is a stretch goal; text-to-speech is optional. Use official documentation, validate structured output and handle failures. Never let AI invent catalog availability, execute payments or bypass authorization. Do not claim access to full book text without a legitimate supplied source.

## 9. Proposed implementation sequence
- Day 1: P2P borrowing and lending end-to-end.
- Day 2: Intelligent discovery end-to-end.
- Day 3: Community and memorization end-to-end; prioritize the reading companion and retention experience if time is constrained.
- Days 4–5: Integration, testing, UX refinement, deployment and submission preparation.
Detailed tasks belong in PLAN.md.

## 10. Out of scope
Complex payment settlement, delivery logistics, interactive maps, crowdsourced pickup/route matching, real-time or general community messaging, custom ML training, complex multi-agent architecture and full diagram editing are not required for the hackathon MVP. Geoapify geocoding is used only for location search and reverse geocoding.

## 11. Open product decisions
- Payment provider, test versus live mode, refund/cancellation policy, deposits and lender settlement model.
- Default nearby radius remains open. Reader location selection uses Geoapify area search without an interactive map; lender pickup instructions remain separately entered and privacy-scoped.
- Hybrid retrieval is resolved for the MVP: Sarvam `embeddinggemma-2`, exact PostgreSQL `REAL[]` scoring and Reciprocal Rank Fusion with catalogue keyword results. Production-scale pgvector indexing remains a later deployment decision.
- Authentication and privacy defaults, based on existing implementation.
- Exact onboarding selection count and rating scale.
- Complex spaced repetition, notifications and wider voice features remain deferred; the simple retention intervals and existing reading voice are explicitly approved above.

These decisions are not finalized. Codex must not silently assume live financial commitments or destructive architectural changes. The product owner approves material scope changes.

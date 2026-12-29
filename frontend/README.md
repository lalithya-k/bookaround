# BookAround frontend

React/Vite SPA. The active entrypoint is `src/BookaroundApp.jsx`; the obsolete prototype has been removed. Canonical catalogue, borrowing, discovery, community, companion, memories and voice use the shared `src/api.js` client.

See the [navigation route map](../README.md#navigation-and-reading-workspace) for My Bookshelf, social Community, Borrow & Lend and supported old links. Both navigation surfaces share order and active state; List a book remains a separate action. Browser suites must run sequentially because older scripts share browser storage.

## Run

From this directory:

```powershell
npm install
npm run dev
```

Copy `.env.example` to `.env` to customize `VITE_API_URL` (default `http://127.0.0.1:8000`). Vite settings are public: never add database, JWT, Sarvam or Razorpay secrets here. Configure the FastAPI origin allowlist separately. See [root README](../README.md) for backend/database setup and product limitations.

## Production and checks

Overview now includes Available near you and `#/home/available` (View All), real nearest/fee/free/radius controls, stable catalogue picks and an English-only inline microphone. List a Book uses selectable result cards instead of a separate dropdown. Discovery examples rotate in English/Indian languages. Profile's explicit current-location choice opts into once-per-open granted-permission refresh on this browser; manual locality selection remains fixed. See the root README for fallback and coverage limits.

Run `python -m app.services.evaluate_catalogue --browser` from `backend` for isolated real API/PostgreSQL/browser coverage; set preview/debugger environment variables as below. Its geolocation/geocoding, transcription and one multilingual example response are deterministic boundaries, with no new AI calls.

```powershell
npm run lint
npm run build
npm run preview -- --host 127.0.0.1 --port 4173
```

Browser scripts use a running production preview and local Chromium remote-debugging endpoint. Set `BOOKAROUND_APP_URL=http://127.0.0.1:4173` and `BOOKAROUND_BROWSER_URL` to the endpoint. Recording tests require a disposable Chromium profile launched with `--headless=new --remote-debugging-port=9223 --use-fake-device-for-media-stream --use-fake-ui-for-media-stream`.

```powershell
npm run test:polish-ui
npm run test:discovery-ui
npm run test:bookshelf-ui
npm run test:companion-ui
npm run test:memories-ui
npm run test:reading-voice-ui
```

These tests mock HTTP boundaries; voice still uses real browser media conversion/playback. Run `python -m app.services.evaluate_social` from `backend` with `BOOKAROUND_SOCIAL_LEGACY_UI=1` for real multi-user API/PostgreSQL, P2P and location browser checks against disposable data. `test:social-ui` is its internal entrypoint and requires the evaluator fixture, not the application database.

Reading Memories is under My Bookshelf, including each companion's book-specific link; Overview no longer embeds it. Validated reflections save automatically, with a capture confirmation and recent excerpts. Existing suggestions retain their approval controls. Run `python -m app.services.evaluate_retention` from `backend` for real API/PostgreSQL/browser coverage; set `BOOKAROUND_RETENTION_LIVE=1` to also use actual Sarvam chat/extraction. That browser evaluator keeps revisit transcription synthetic; the separate `evaluate_reading_voice` performs real Bulbul/Saaras round trips. Reports/screenshots stay in ignored `logs/` and no application data is reused.

Discover/companion: Enter submits, Shift+Enter adds a newline; IME composition never submits early. Review/comment/memory editors remain multiline. Search normalization belongs to the backend; original voice transcripts and conversation text remain available for review. API 401/session changes clear private UI; temporary API restoration failures offer retry. Sign-in sessions remain in local storage, so separate test readers need separate browser storage contexts.

See [Phase 6 audit](../PHASE6_AUDIT.md) for findings, actual verification and the release rehearsal. No production deployment is implied by a successful build.

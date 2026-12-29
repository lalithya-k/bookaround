# BookAround deployment runbook

Prepared 2026-12-29. Configuration preparation only: no hosting resources created,
no deployment, no remote push. Commands below are for a later authorized deployment.
Use a controlled hackathon demo with Razorpay **test mode**. Real-money operation
is outside this release; refunds/settlement and unrestricted public operation remain unverified.

## Architecture and cost

Keep the existing architecture: Vercel serves `frontend/dist`; browsers call one
FastAPI/Uvicorn container on Railway; that container connects to one persistent
PostgreSQL service over Railway private networking. All AI/geocoding/payment calls
originate on the backend. No Redis, task service, object store, pgvector, paid model
deployment, serverless API proxy or additional database is required.

- Python 3.13, React 19, Vite 8, Node 24; use PostgreSQL 18 to match local verification.
- `book_embedding.embedding` is a portable 768-element `REAL[]`. Exact scoring is
  appropriate for this catalogue, but latency/memory on small hosted instances must be measured.
- Migration 008 needs `pg_trgm` and permission to create the extension. Migration
  tests cover fresh installation and repeat execution through 016. No schema changes
  were added for deployment. Existing migrations are transactional and advisory-locked.
- One Uvicorn worker, one API replica: authentication limits/caches are process-local.
  Do not scale replicas without reviewing those controls. Railway health checks gate
  deployment and can continue checking running replicas; verify Liveness Checks
  availability/settings on the selected service. Serverless services are checked
  only at deployment. No separate monitoring service is added.

Prices checked against official pages on 2026-12-29; estimates exclude tax, domains,
backups, provider traffic and exchange-rate/card fees. Recheck before buying:

| Component | Expected monthly cost / constraint |
| --- | --- |
| Railway Hobby | $5 minimum, including $5 usage; actual bill is the greater of $5 and resource usage, not $5 plus all usage |
| API + PostgreSQL | Budget **$8–15/month** initially; illustrative 0.5–1 GB combined average RAM, 0.02–0.05 average vCPU, 1 GB volume and 1 GB egress is about $5.6–11.5 for 30 days. Measure actual usage; this is not a quote |
| Vercel Hobby | $0 for a personal, non-commercial hackathon demo within quotas; check repository/team eligibility. Commercial deployment requires an eligible paid plan |
| Vercel Pro | From $20/developer/month plus usage; combined hosting budget about $28–35/month if Pro is needed |
| Geoapify Free | $0 within 3,000 credits/day shared across free projects; attribution required, already displayed in the location UI |
| Sarvam PAYG | No monthly subscription required. Embeddings ₹2/1M input tokens; 105B ₹10/₹25 per 1M input/output tokens (introductory pricing through end of 2026); Saaras ₹0.49/min; Bulbul v4 Flash ₹2/1,000 characters. Translation/LID add usage |

Railway service rates currently show $0.00000386/GB-second RAM,
$0.00000772/vCPU-second CPU, $0.00000006/GB-second volume and $0.05/GB egress.
Start with resource/spend alerts, one replica, and no preview databases. A hard
spend cutoff can take the demo offline. Free Railway services can sleep and stop
when credits run out; use Hobby for a dependable scheduled demo. Do not purchase a
paid plan without owner approval.

References: [Railway pricing](https://railway.com/pricing),
[Railway PostgreSQL](https://docs.railway.com/databases/postgresql),
[Vercel pricing](https://vercel.com/pricing),
[Vercel Hobby terms](https://vercel.com/docs/plans/hobby),
[Geoapify plans](https://www.geoapify.com/get-started-with-maps-api/),
[Sarvam pricing](https://www.sarvam.ai/api-pricing).

## Required environment

Secrets belong in Railway service variables, never Git, Vercel, command arguments,
screenshots or catalogue bundles. Generate separate random secrets with a password
manager (at least 32 random bytes each); do not reuse local development values.

| Railway API variable | Value / purpose |
| --- | --- |
| `APP_ENV` | `production` (also set by Dockerfile); activates startup validation |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}`, using the actual PostgreSQL service name; private URL, not TCP proxy |
| `DB_SSLMODE` | `require` for the SSL-enabled template. This encrypts traffic but does not authenticate the server certificate. Use `verify-full` with a trusted CA and matching hostname when available; confirm template certificate behavior first |
| `CORS_ALLOWED_ORIGINS` | Exact approved frontend origin, e.g. `https://bookaround.vercel.app`; comma-separated if needed; no wildcard, path or trailing slash |
| `JWT_SECRET_KEY` | Unique high-entropy secret, minimum 32 characters |
| `HANDOVER_PIN_SECRET` | Separate high-entropy secret, minimum 32 characters |
| `JWT_ACCESS_TOKEN_MINUTES` | `60` (default); rotating JWT secret invalidates existing sessions |
| `SARVAM_API_KEY` | Valid funded Sarvam key with access to all endpoints below |
| `GEOAPIFY_API_KEY` | Backend project key with sufficient daily quota |
| `RAZORPAY_KEY_ID` | Real account's `rzp_test_...` key ID; live keys are intentionally rejected |
| `RAZORPAY_KEY_SECRET` | Matching test key secret |
| `RAZORPAY_WEBHOOK_SECRET` | Separate random secret, minimum 32 characters; match Test-mode webhook settings |

Railway injects `PORT`; do not hardcode it. Leave `DB_HOST`, `DB_PORT`, `DB_NAME`,
`DB_USER`, `DB_PASSWORD` **unset** on the API when using `DATABASE_URL`.
`DB_NAME` intentionally overrides the URL database for isolated local tests;
copying a local value to Railway could select the wrong database.
`PGSSLROOTCERT` can supply libpq's CA file for certificate verification.

Optional Railway variables: `SARVAM_TTS_SPEAKER` (leave unset for the v4 default
`shubh_enhi_ads`; v3 voice names do not work with v4),
`SARVAM_STT_INR_PER_MINUTE=0.49`, `SARVAM_TTS_INR_PER_1000_CHARS=2`,
`SARVAM_TRANSLATE_INR_PER_1000_CHARS=2`, `SARVAM_LID_INR_PER_1000_CHARS=0.35`.
These rates are estimates used for reporting, not provider spending limits.
`OPEN_LIBRARY_CONTACT_EMAIL` is only needed for future Open Library ingestion;
normal production catalogue reads and this transfer do not call Open Library.

Vercel requires only `VITE_API_URL=https://<api-domain>` in Production, at **build
time**, with no API path or trailing slash. Set it separately for any approved
Preview environment. Every `VITE_` variable is public browser code: never place
provider keys, database URLs or JWT secrets there. Never set
`BOOKAROUND_LOCAL_BUILD` in Vercel. For local production previews only, use
`VITE_API_URL=http://127.0.0.1:8000` and `BOOKAROUND_LOCAL_BUILD=1`.

## Deployment steps, in order

1. Review the local deployment commit, approve the hosting spend and the eventual
   push/deployment separately. Choose the final Vercel project name/origin first.
   Disable automatic deployments while configuring services. Keep previews from
   sharing production secrets/database. Use the reviewed commit for both services.
2. Export the source catalogue **before changing any database environment**:

   ```powershell
   Set-Location C:\bookaround\backend
   .\.venv\Scripts\python.exe -m app.catalogue.transfer export ..\catalogue-transfer\catalogue.json
   ```

   The bundle is ignored by Git and creation refuses to overwrite an existing
   file. If it already exists, inspect/use it or choose a new dated filename.
   Default selection is `metadata_source='OPEN_LIBRARY'`. On this checkout that is
   **2,566 books and 2,566 embeddings**, excluding six manual entries. Review any
   desired manual record and explicitly append `--include-book-id <id>` per record
   when making a new export. Do not include synthetic/test entries. No whole-DB
   dump, copies, users, test transactions, shelves, reviews, conversations, memory,
   location, payment, credentials or ingestion checkpoints are transferred.
3. In Railway, create one project/environment and add the official **SSL-enabled
   PostgreSQL** service with a persistent volume. Prefer PostgreSQL 18, a nearby
   region and one node. Confirm `pg_trgm` is available, retain generated DB secrets,
   enable supported backups, and record restore instructions. A volume alone is
   not a backup. Keep the database private except for the temporary import below.
4. Add an API service with repository root directory **`/backend`** and the
   `backend/Dockerfile` build (context is `backend`). Set all Railway variables
   above and these service settings before starting a deployment:

   | Setting | Exact value |
   | --- | --- |
   | Build | Dockerfile; equivalent local check: `docker build -t bookaround-api ./backend` from repository root |
   | Pre-deploy command | `python -m app.deployment && python -m app.migrations` |
   | Start | Use Dockerfile CMD: `uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --workers 1 --proxy-headers` |
   | Health check | `/ready`, 120-second health-check timeout |
   | Replicas | `1`; restart on failure, bounded retries (e.g. 3) |
   | API volume | None; persistent application data is in PostgreSQL |

   Keep Serverless/sleep disabled for the scheduled demo. Enable the service's
   Liveness Checks setting if available and confirm ongoing checks/restart alerts;
   `/ready` checks dependencies, so restarts cannot repair an unavailable database.
   [Current health-check behavior](https://docs.railway.com/deployments/healthchecks).

   Use dashboard settings for this simple deployment. Railway's current docs say
   new services cannot use legacy `railway.toml`/`railway.json` Config as Code and
   existing files stop working on 2027-01-01; this repo deliberately adds neither.
   A new Railway SDK/IaC dependency is unnecessary for two services.
   [Dockerfile behavior](https://docs.railway.com/builds/dockerfiles),
   [pre-deploy commands](https://docs.railway.com/deployments/pre-deploy-command),
   [Config as Code cutoff](https://docs.railway.com/config-as-code).
5. When deployment is authorized, build/start the API. Pre-deploy validates
   configuration and applies migrations 001–016 to the empty target. A failure
   must stop the release; never skip a failed migration. Generate its Railway
   HTTPS domain (target port must match injected `PORT`). Check `/health` and
   `/ready` return 200. `/health` is process liveness; `/ready` checks database
   connectivity and all repository migration versions, returning sanitized 503
   on failure. Neither checks provider billing/availability.
6. Before allowing registrations, import the catalogue. Temporarily enable the
   database TCP proxy and obtain its **public** URL from Railway; a private URL
   cannot be reached from your laptop. The target must be freshly migrated and
   **every application table empty**. The importer locks tables, validates fields,
   bundle checksum, 768-value finite nonzero vectors, model versions and metadata
   input hashes. It preserves canonical IDs/timestamps/vector values and resets
   the books identity sequence. All writes are one transaction; populated targets
   are refused. No overwrite, truncate or merge option exists.

   Run from `backend` in a temporary PowerShell session:

   ```powershell
   $deploymentNames = @('DATABASE_URL','DB_NAME','DB_SSLMODE')
   $deploymentSaved = @{}
   foreach ($name in $deploymentNames) { $deploymentSaved[$name] = [Environment]::GetEnvironmentVariable($name,'Process') }
   $deploymentUrl = Read-Host 'Paste TARGET public PostgreSQL URL (hidden)' -AsSecureString
   try {
     $env:DATABASE_URL = [System.Net.NetworkCredential]::new('', $deploymentUrl).Password
     # Non-empty override prevents dotenv from restoring local DB_NAME.
     $env:DB_NAME = Read-Host 'Exact TARGET database name shown in Railway (usually railway)'
     if ([string]::IsNullOrWhiteSpace($env:DB_NAME)) { throw 'Target database name is required' }
     $env:DB_SSLMODE = 'require'
     .\.venv\Scripts\python.exe -m app.catalogue.transfer import ..\catalogue-transfer\catalogue.json
     if ($LASTEXITCODE -ne 0) { throw 'Dry-run failed; stop and inspect target' }
     .\.venv\Scripts\python.exe -m app.catalogue.transfer import ..\catalogue-transfer\catalogue.json --apply
     if ($LASTEXITCODE -ne 0) { throw 'Import failed; stop and inspect target' }
     .\.venv\Scripts\python.exe -m app.discovery.stats
     if ($LASTEXITCODE -ne 0) { throw 'Embedding verification failed' }
   } finally {
     foreach ($name in $deploymentNames) { [Environment]::SetEnvironmentVariable($name,$deploymentSaved[$name],'Process') }
     $deploymentUrl = $null
   }
   ```

   Do not run local pytest/evaluators while these target variables are active.
   Confirm 2,566 current vectors, no pending/stale records, zero users/copies/loans/
   payments/private content. Disable the TCP proxy after verification. Keep the
   bundle locally protected; it is not an operational private-data backup.
   A repeat import fails safely on the now-populated target. If an import was
   interrupted, inspect counts before retrying; never clear an occupied database.
7. In Vercel, import the reviewed repository with **Root Directory `frontend`**,
   Framework **Vite**, Node **24.x**, install **`npm ci`**, build **`npm run build`**,
   Output Directory **`dist`**. `frontend/vercel.json` supplies build settings and
   security/permission headers. Set Production `VITE_API_URL` to the real API HTTPS
   origin, then deploy when authorized. No frontend server/start command is needed.
   Hash routes (`#/...`) need no SPA rewrite or API proxy.
   [Vite on Vercel](https://vercel.com/docs/frameworks/vite),
   [supported Node versions](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions),
   [monorepo root/build settings](https://vercel.com/docs/builds/configure-a-build).
8. Match the final Vercel HTTPS origin exactly in Railway CORS; redeploy the API
   if it changed. Preview URLs are not automatically trusted: add only explicitly
   approved origins or use a separate test environment. Verify an OPTIONS request
   with Authorization/Content-Type accepts the approved origin and rejects another
   origin. CORS is browser policy, not authentication or a firewall.
9. Configure the Razorpay **Test-mode** webhook as described below, then perform
   the release checks. Keep automatic deployment disabled until both sides and
   backup/restore have been rehearsed. Later releases run the same pre-deploy
   migration command; take a backup before schema/data changes. For application
   rollback use the previous image/build only if compatible with the current
   schema; migrations have no automatic down path. Restore a backup to a separate
   DB for inspection before any destructive recovery.

## Provider configuration and HTTPS verification

| Integration | Existing contract / deployment requirement |
| --- | --- |
| EmbeddingGemma | `POST https://api.sarvam.ai/v2/embeddings`, `embeddinggemma-2`, `encoding_format=float`, 768 dimensions, `api-subscription-key`. Document/query prefixes and hashes remain unchanged. Import existing vectors; do not regenerate on startup |
| 105B | `POST https://api.sarvam.ai/v2/chat/completions`, `sarvam-105b`, structured output plus local validation. Existing bounded retries/timeouts stay in place; provider failures must remain recoverable |
| Saaras | `POST https://api.sarvam.ai/speech-to-text`, `saaras:v4`, multipart audio and explicit language/mode. Browser recording is converted to supported 16 kHz mono WAV; REST provider limit is 30 seconds |
| Bulbul | `POST https://api.sarvam.ai/text-to-speech`, `bulbul:v4-flash`; explicit model required because omitted model defaults to v3. Max provider text 2,500 characters; app chunks/bounds playback. Use a v4 persona, not a v3 speaker |
| Reading playback support | Also needs existing `text-lid` language identification and `mayura:v1` translation endpoints; same Sarvam key and credit balance. Keep documented cost-rate overrides aligned with the account plan |
| Geoapify | Existing backend HTTPS autocomplete/reverse endpoints; keep key on Railway. Do not apply browser-referrer-only restrictions to a server key. If restricting by source IP, verify stable Railway outbound IP capability first; no paid static-egress service is introduced |
| Razorpay | Existing HTTPS REST API and Checkout script; backend sends only the public test key ID to Checkout. Backend verifies order/payment amount/currency/status/signature; live keys remain rejected |

Official contracts checked:
[Embeddings](https://docs.sarvam.ai/api/token-factory/models/embeddinggemma-2),
[105B](https://docs.sarvam.ai/api/token-factory/models/sarvam-105b),
[Saaras](https://docs.sarvam.ai/api-reference/speech-to-text/transcribe),
[Bulbul](https://docs.sarvam.ai/api-reference/text-to-speech/convert),
[Razorpay webhooks](https://razorpay.com/docs/webhooks).

Razorpay Dashboard → Test mode → Webhooks: URL
`https://<api-domain>/payments/webhooks/razorpay`, port 443, no login/redirect,
secret matching `RAZORPAY_WEBHOOK_SECRET`. Subscribe to `payment.captured`,
`payment.failed`, `refund.processed`, `refund.failed`. Raw request bytes and
`X-Razorpay-Signature`/`X-Razorpay-Event-Id` must reach the API unchanged.
The existing handler verifies raw-body HMAC and stores event IDs transactionally.
Use a fresh small test order, verify captured payment and readiness for handover,
replay delivery to confirm no double transition, and send an invalid signature
to confirm rejection. Webhook delivery must be checked in the Dashboard; local
signature tests alone do not verify delivery. Funded refunds and lender payout/
settlement are not verified; the earnings ledger is not a bank transfer.

Both public origins must use HTTPS with valid certificates. `Permissions-Policy`
allows microphone/geolocation only for the frontend's own origin; camera is off.
Use the site in a top-level browser tab, not an embedded preview. The HTTPS API
prevents mixed-content fetch failures. Existing external providers use HTTPS;
check book covers and Checkout in browser network tools. Never replace browser
permission prompts with automatic consent. Check microphone record/stop/cancel,
editable transcript, playback after a click, location allow/deny and manual area
fallback on an actual phone. Safari/iOS audio behavior remains a manual gate.
[Microphone secure-context requirement](https://developer.mozilla.org/en-US/docs/Web/API/MediaDevices/getUserMedia),
[Geolocation](https://developer.mozilla.org/en-US/docs/Web/API/Geolocation_API).

## Release verification and remaining gates

Local regression evidence and exact results are recorded in PROGRESS.md section 28.
An HTTPS build against a placeholder origin proves configuration bundling only;
rebuild in Vercel with the assigned Railway domain. No provider is mocked in the
application; automated regression tests use deterministic provider boundaries.

For the real local API usability evaluator against an HTTPS-configured build,
set `BOOKAROUND_BUILT_API_ORIGIN` to the build's API origin (for this verification,
`https://bookaround-api.example.com`), alongside `BOOKAROUND_APP_URL` and
`BOOKAROUND_BROWSER_URL`, then run
`python -m app.services.evaluate_catalogue --usability-browser`. This redirects
only the configured build origin to the evaluator's disposable localhost API.
The default remains `http://127.0.0.1:8000` for older local builds. The placeholder
domain is a build-test value and is never a deployable production URL.

After deployment, verify in this order:

1. API `/health`, `/ready`, `/db-health`; check TLS in PostgreSQL with
   `SELECT ssl FROM pg_stat_ssl WHERE pid=pg_backend_pid()` on an API connection.
   Check 16 migration versions, catalogue/vector counts and zero imported private data.
2. Inspect frontend response headers and built API URL; test allowed/disallowed
   CORS preflights, real registration/login, reload/hash navigation and logout.
3. Exact-title and multilingual semantic discovery, a grounded 105B recommendation,
   private companion/reflection and automatic memory visibility for its owner only.
4. Actual phone microphone/location allow/deny, English and an Indian-language
   transcription, Bulbul playback and manual location fallback over HTTPS.
5. Two new demo accounts: list a copy, request/accept, free and Razorpay test-paid
   paths, private coordination, PIN handover, return and restored availability.
   Verify cross-account isolation and duplicate webhook handling. No old test
   transactions or accounts are imported; create intentional demo records afresh.
6. Review logs for secrets/private content, confirm budget/quota alerts, make a
   database backup and prove restoration to an isolated target. Retain appropriate
   access restrictions before sharing the demo link.

Remaining gates: provider account credits/model permissions, deployed webhook
delivery/refund test balance, actual hosted TLS/CORS/health and latency, backup/
restore, phone/Safari and deployment approval. Docker's Linux engine was unavailable
locally, so the container has not been executed here; clean Linux dependency
resolution was checked separately. Existing wider-public controls (shared abuse
limits, moderation, account recovery/revocation) are not added in this deployment
preparation and still need review before unrestricted public/real-money use.

The fresh live 105B evaluator did not fully pass: initial five-turn reflection/
memory checks passed, then the seeded-denial context check rejected a reply saying
"family" because it requires the literal word "father". This is reported as a
failed live evaluation, not a full regression pass; no prompt or test assertion
was weakened for deployment preparation. Narrow live embedding, Saaras, Bulbul,
language-ID/translation and Geoapify checks succeeded with generic synthetic input.

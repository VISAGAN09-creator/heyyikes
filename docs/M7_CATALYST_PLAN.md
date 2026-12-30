# M7 Catalyst Development Provisioning & Async OCR Worker Proof Plan

**Status:** Planning & local adapter readiness complete; **zero remote Catalyst writes executed**.  
**Target:** Existing **heyyikes / Development** project in **India**, Project ID `113264000000025001`.  
**Baseline inventory (29 December 2026 read-only MCP check):** 0 Data Store tables, 0 Stratus buckets, 0 AppSail services, 0 Job Pools; Native Hosted Auth, Embedded Auth, Third-Party Auth, and Public Signup all disabled.

---

## 1. Architecture Alignment & Fail-Closed Guardrails

The local codebase implements narrow interfaces in `backend/app/auth.py`, `backend/app/repository.py`, and `backend/app/storage.py`. Their Catalyst cloud counterparts live in [`backend/app/catalyst_adapters.py`](../backend/app/catalyst_adapters.py):

- `CatalystAuthVerifier` -> `SessionVerifier` (`resolve`, `revoke`)
- `CatalystDataStoreRepository` -> `Repository` (`records`, `export`, `document`, `delete_conversation`)
- `CatalystStratusFiles` -> `PrivateFiles` (`put`, `read`, `delete`)
- `CatalystJobPool` -> `JobPool` (`enqueue_import`, `get_job_status`)

All four adapters require explicit Catalyst environment configuration (`CATALYST_PROJECT_ID`, `CATALYST_ENVIRONMENT`, `CATALYST_REGION`, plus `CATALYST_STRATUS_BUCKET` / `CATALYST_JOB_POOL_ID` where applicable) and the official `zcatalyst_sdk` package. They **fail closed with `RuntimeError`** if config or SDK is absent, refuse `APP_ENV=local`, reject local/synthetic/mock settings under `APP_ENV=production`, and never fall back silently to SQLite or local disk.

---

## 2. Step-by-Step Development Provisioning Plan (After Approval)

### Step A — Pre-Write Inventory, Quota & Cost Re-Verification (Read-Only)
1. Re-run Catalyst MCP read-only discovery for Project `113264000000025001` (`Development` environment) to confirm inventory is unchanged.
2. Confirm India region capabilities, free/paid tier quotas, Stratus GB-month rates, AppSail memory-hour pricing, Job Scheduling runtime limits, and set a hard spending cap before creating any resource.

### Step B — Data Store Schema Provisioning (14 Idempotent Tables)
Apply [`infrastructure/catalyst/schema.json`](../infrastructure/catalyst/schema.json) idempotently (create missing tables/columns only; never drop tables automatically):
- `Profiles`, `Accounts`, `Statements`, `Imports`, `Movements`, `SourceRows`, `ImportAudit`, `Overrides`, `MerchantRules`, `ConfirmedTransfers`, `Conversations`, `AgentMessages`, `Entitlements`, `UsageCounters`.
- Verify Catalyst Data Store constraints in Development:
  - 64-bit `BigInt` precision beyond `2^53 - 1` (e.g., `9007199254740993`).
  - Single-column `IsUnique` enforcement on composite-key columns (`owner_account_key`, `owner_checksum_key`, `owner_account_ref_key`, `owner_row_key`, `owner_rev_key`, `owner_tx_key`, `owner_pattern_key`, `owner_pair_key`, `owner_day_metric_key`).
  - ZCQL pagination across >300 rows using `LIMIT offset, 300` with stable `ORDER BY ROWID`.
  - Table Scopes & Permissions: `direct_client_access` denied for `AppUser`; owner-scoped reads/writes mediated exclusively by AppSail backend with `owner_id` derived from verified session.

### Step C — Private Stratus Bucket Provisioning
1. Create private bucket `heyyikes-dev-originals-113264000000025001` (subject to global availability) using the **Authenticated** permission template.
2. Enable **Data Encryption** at rest and sensitive-data protections.
3. Enforce strict owner-prefix object keys (`originals/{owner_id}/{hex32_key}`) and block broad collaborator/public access.
4. Verify with two synthetic test accounts (`user_a`, `user_b`) that anonymous HTTP requests and cross-tenant object reads return `403`/`404`, and API-mediated downloads verify SHA-256 checksums and return `Cache-Control: private, no-store`.

### Step D — Authentication Setup (Native Hosted + Restricted Google OAuth)
1. Enable **Native Catalyst Hosted Authentication** in `heyyikes -> Development -> Cloud Scale -> Authentication`.
2. Keep public signup disabled initially; invite **2 controlled synthetic tester accounts** (`user_a`, `user_b`) with least-privileged `AppUser` role.
3. Before enabling public signup (required by Catalyst for Google Social Login), deploy and verify a **Basic I/O Custom User Validation** function that denies all signups outside the 2 approved synthetic test emails.
4. Register exact Development redirect URIs and origin in Google Cloud Console (Testing audience only) and store the Google Client Secret exclusively in Catalyst's console configuration (never in Git, Docker build args, or `NEXT_PUBLIC_*`).
5. Prove the FastAPI `zcatalyst_sdk.initialize(req=...)` integration at the AppSail ingress: verify spoofed headers (`X-Owner-Id`, `?owner_id=`) are ignored, expired/revoked tokens return `401`, and logout revokes the session.

### Step E — AppSail FastAPI Service & Static Web Hosting
1. Deploy the FastAPI backend (`backend/Dockerfile` non-root UID `10001`, pinned deps) to AppSail Development with server-side env vars:
   - `APP_ENV=development`, `DATA_MODE=synthetic`, `AUTH_MODE=catalyst`, `STORAGE_PROVIDER=catalyst`, `REPOSITORY_PROVIDER=catalyst`, `JOB_PROVIDER=catalyst`, `LLM_PROVIDER=mock`, `OCR_PROVIDER=tesseract`, `OCRIA_ENABLED=false`, `ZIA_FALLBACK_ENABLED=false`.
2. Deploy the static Next.js export (`frontend/`) to Catalyst Web Client Hosting (or AppSail Node if hosted auth callback routing requires server headers), setting `ALLOWED_ORIGINS` to the exact Development web origin (never `*`).

---

## 3. Async OCR Worker Proof Plan (`CatalystJobPool` + Binary Verification)

AppSail HTTP endpoints have a documented 30-second execution ceiling, whereas Catalyst Job Functions allow up to 15 minutes (`docs/ARCHITECTURE.md`). Local M3 extraction (`backend/app/extract.py`) depends on native `pdfplumber`/`pypdf` plus `tesseract-ocr`, `tesseract-ocr-eng`, and `poppler-utils` inside a resource-bounded child process (`RLIMIT_AS=1GB`, `RLIMIT_CPU=35s`, `OMP_THREAD_LIMIT=1`, 180 DPI PNG, 12s per-page OCR timeout).

### Required Proof Checks Before Enabling Cloud Ingestion
1. **Runtime & Binary Availability Check:**
   - Determine whether the Catalyst Development Job Pool / Job Function runtime natively provides `tesseract` (`>= 5.x`) + `eng.traineddata` + `poppler-utils`, or requires a custom Linux Docker/OCI image (mirroring `backend/Dockerfile`).
   - Run a one-off Development diagnostic job executing `tesseract --version`, `tesseract --list-langs` (verifying `eng`), and `pdfinfo -v`.
2. **Synthetic OCR Benchmark & Resource Measurement:**
   - Upload `icici-scan.pdf` (1-page synthetic scanned fixture, local baseline `390.3 ms`) and a 12-page synthetic scanned PDF to Stratus under test account `user_a`.
   - Dispatch via `CatalystJobPool.enqueue_import(owner, statement_id, object_key)` — passing **only opaque IDs**, never raw PDF bytes or passwords.
   - Record cold-start latency, per-page OCR duration (must remain `< 12s/page`), peak RSS memory, and exact parsed row parity against the M3 gold output.
3. **Lease, Retry & Password-Unlock Semantics:**
   - Simulate worker interruption/timeout mid-job; verify lease expiry reclaims the job without double-inserting `Movements` or `SourceRows` (idempotency via `owner_account_ref_key` and `owner_row_key`).
   - Verify password-protected PDFs never persist passwords in Job Pool parameters, Data Store rows, or logs.
4. **OCR Engine Boundaries:**
   - Keep `OCRIA_ENABLED=false` (pending OpenRAIL license & weight-hash review) and `ZIA_FALLBACK_ENABLED=false` (pending India data-handling terms, consent, and cost approval).

---

## 4. Manual Approvals Required Before Any Remote Write

| Gate | Resource / Action | Owner Approval Required Before Execution |
|---|---|---|
| **G1** | Re-check project `113264000000025001` & set spending cap | Approve India Development billing ceiling, tier quotas, and price schedule |
| **G2** | Provision 14 Data Store tables (`schema.json`) | Approve table definitions, single-column `IsUnique` key strategy, and owner-scoped permissions |
| **G3** | Create Stratus bucket `heyyikes-dev-originals-113264000000025001` | Approve bucket creation, Authenticated template, Data Encryption, and retention settings |
| **G4** | Enable Native Hosted Auth + Custom User Validation + Google OAuth | Supply/approve 2 synthetic test identities, approve Custom User Validation gate, and enter Google OAuth Client ID/Secret in Catalyst Console |
| **G5** | Deploy AppSail FastAPI + Job Pool OCR worker container | Approve AppSail service tier, OCI/custom runtime choice for `tesseract-ocr`, and exact `ALLOWED_ORIGINS` |
| **G6** | Any future `production` or real-data enablement | Separate security audit sign-off, two-tenant live isolation proof, export/deletion proof, and explicit user consent |

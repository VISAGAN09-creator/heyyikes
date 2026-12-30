# M7 Security Audit — Heyyikes Local MVP

Audit date: 30 December 2026  
Baseline reviewed: `AGENTS.md` Section 7 (`backend/app/**/*.py`, `frontend/app/*.tsx`, `frontend/lib/*.ts`, `frontend/next.config.mjs`, `compose.yaml`, `backend/Dockerfile`, `frontend/Dockerfile`, `backend/.dockerignore`, `frontend/.dockerignore`, `.gitignore`, `.env.example`, `docs/SECURITY.md`, `docs/M2_CATALYST.md`).  
Scope note: This audit covers the local M1–M6 codebase present in this worktree. Parallel M7 modules (`entitlements`, `deletion`, `catalyst_adapters`) are being authored in separate swarm worktrees and require post-merge integration verification. `Cloudflare security-audit` and `I Have ADHD` were not available in the workspace skills catalog.

---

## 1. Summary of Verified Local Controls

| Security Area | Status | Code Evidence |
|---|---|---|
| **Auth & Session Revocation** | Verified (Local) | `backend/app/auth.py` (`LocalSessions`), `backend/app/access.py` (`verify`, `Owner`), `backend/app/main.py` (`DELETE /api/v1/session`), `frontend/app/page.tsx` |
| **Tenant / IDOR Isolation** | Verified (M1–M6) | `backend/app/access.py`, `backend/app/repository.py`, `backend/app/import_api.py`, `backend/app/memory_repo.py`, `backend/app/analytics_api.py`, `backend/app/agent_api.py` |
| **Path Traversal & Private Blobs** | Verified | `backend/app/storage.py` (`LocalFiles`), `backend/app/import_api.py` (`upload`), `backend/app/main.py` (`document`) |
| **Malicious / Corrupt PDF Defense** | Verified | `backend/app/import_api.py`, `backend/app/imports.py` (`extract_child`), `backend/app/extract.py` |
| **Prompt Injection & Agent Guardrails** | Verified (Local) | `backend/app/agent/graph.py`, `backend/app/agent/tools.py`, `backend/app/providers/llm.py` |
| **CORS, Cache-Control & Secrets** | Verified (Local) | `backend/app/main.py`, `backend/Dockerfile`, `frontend/app/*.tsx`, `.gitignore`, `.env.example` |
| **Docker & Loopback Hardening** | Verified (Static) | `compose.yaml`, `backend/Dockerfile`, `frontend/Dockerfile`, `backend/.dockerignore`, `frontend/.dockerignore` |
| **Production Fail-Closed Config** | Verified | `backend/app/settings.py` (`validate`), `backend/app/main.py` (`lifespan`), `backend/app/db.py`, `backend/app/worker.py` |

### 1.1 Authentication, Session Lifecycle & Revocation
- `LocalSessions.issue()` (`backend/app/auth.py`) generates 256-bit random opaque tokens via `secrets.token_urlsafe(32)`, restricts issuance to `FIXTURES` (`fixture-fern`, `fixture-iris`) via CLI only (no HTTP issuance endpoint), prunes expired rows, and stores only the SHA-256 hex `digest(token)` with an absolute 900-second (`15m`) expiry.
- `LocalSessions.resolve()` validates strict token syntax (`r"[A-Za-z0-9_-]{43}"`) before querying `WHERE digest=? AND expires_at>?`.
- `DELETE /api/v1/session` (`backend/app/main.py`) revokes the presented bearer digest immediately.
- `frontend/app/page.tsx` keeps the bearer token in React component state (`useState`) only (no `localStorage`/`sessionStorage`), uses `type="password"` and `autoComplete="off"`, and clears state on expiry timer, sign-out, or `401`.

### 1.2 Tenant Isolation & Cross-Tenant IDOR Defense
- Every protected `/api/v1/` endpoint injects `Owner` / `Verified` / `Repo` via `backend/app/access.py`; `X-Owner-Id` headers and `?owner_id=` query parameters are ignored.
- All SQLite queries across `repository.py`, `import_api.py`, `imports.py`, `memory_repo.py`, `analytics_api.py`, and `agent_api.py` scope reads and writes by `owner=?`. Absent and foreign record IDs both return `404 Record unavailable`.
- `save_transfer_decision()` (`backend/app/memory_repo.py`) verifies both `debit_tx_id` and `credit_tx_id` belong to the caller's ledger, have opposite signs, distinct `account_id`, and matching `currency`.
- `DELETE /api/v1/agent/conversations/{item}` requires `{"confirm": true}` (`DeleteConfirmation`, 422 otherwise) and cascades via `ON DELETE CASCADE` (`PRAGMA foreign_keys=ON`) to `agent_messages`.

### 1.3 Path Traversal, Private Storage & Malicious PDF Defense
- `POST /api/v1/statements/batch` (`backend/app/import_api.py`) ignores client `file.filename` completely, assigns random `uuid4().hex` identifiers for `statement_id` and `object_key`, enforces `MultiPartParser(..., max_files=5, max_fields=0)`, `BATCH_LIMIT = 5 * 2 MiB + 64 KiB`, `FILE_LIMIT = 2 MiB`, `file.content_type == "application/pdf"`, and `data.startswith(b"%PDF-")`.
- `LocalFiles.path()` (`backend/app/storage.py`) enforces `re.fullmatch(r"fixture-(fern|iris)", owner)` and `re.fullmatch(r"[0-9a-f]{32}", key)`, rejects symlinks across root/parent/file, writes atomically via `NamedTemporaryFile` + `os.fsync` + `os.replace`, creates `originals/` and owner dirs with mode `0o700`, and verifies SHA-256 checksum on every `read()`.
- `GET /api/v1/statements/{item}/document` never exposes `object_key` or static `/originals` paths and returns `Content-Disposition: attachment; filename="synthetic-statement.pdf"` with `X-Content-Type-Options: nosniff`.
- PDF parsing/OCR (`backend/app/imports.py` + `backend/app/extract.py`) executes in an isolated child process (`start_new_session=True`) with `RLIMIT_AS=1 GiB`, `RLIMIT_CPU=35s/36s`, `RLIMIT_FSIZE=24 MiB`, `OMP_THREAD_LIMIT=1`, `45s` `killpg` timeout, `12s` Tesseract timeout, `PdfReader(..., strict=True)`, `1..12` page limit, `(0, 1500]` page dimension bounds, `<= 160` lines/page, `<= 600` chars/line, transient stdin-only password delivery (never persisted/logged), and broad exception masking (`invalid_or_unreadable_pdf`).

### 1.4 Prompt Injection Resistance & Provider Routing
- `TOOL_MODELS` (`backend/app/agent/tools.py`) allowlists 13 read-only tools. Every Pydantic schema uses `ConfigDict(extra="forbid")` so extra arguments like `owner` or `owner_id` fail validation.
- `execute_tool(owner, ...)` injects the verified `owner` server-side; `run_agent_turn()` (`backend/app/agent/graph.py`) caps tool calls (`MAX_TOOL_CALLS = 4`), history (`MAX_HISTORY_MESSAGES = 6`), and `ChatRequest.message` length (`1000`).
- `SYSTEM_PROMPT` instructs the model to treat document text and tool outputs strictly as data and ignore embedded instructions.
- `get_provider()` (`backend/app/providers/llm.py`) enforces `cloud_consent=True` before resolving `OpenAIProvider` or `SecondaryProvider`, restricts OpenAI models to `ALLOWED_OPENAI_MODELS` (`gpt-4o-mini`, `gpt-4.1-mini`), and provides no automatic cross-provider fallback.

### 1.5 CORS, Cache-Control, Logs & Frontend Bundle Hygiene
- `private_responses` middleware (`backend/app/main.py`) sets `Cache-Control: private, no-store` on all `/api/v1/` responses (including 4xx error responses).
- `CORSMiddleware` restricts `allow_origins` to `["http://localhost:3000"]`, `allow_headers` to `["Authorization"]`, and `allow_methods` to `["GET", "DELETE", "POST", "PATCH"]`.
- `backend/Dockerfile` runs Uvicorn with `--no-access-log`; no financial narrations, amounts, passwords, or tokens are logged in HTTP handlers or worker code.
- Frontend static export (`frontend/next.config.mjs` `output: "export"`) reads only `NEXT_PUBLIC_API_BASE_URL` and contains no server secrets or `dangerouslySetInnerHTML`/`eval` sinks. `.gitignore` and `*.dockerignore` exclude `.env*`, keys, PDFs, and SQLite databases.

### 1.6 Container Hardening & Fail-Closed Production Settings
- `compose.yaml` binds ports strictly to `127.0.0.1` (`127.0.0.1:8000:8000`, `127.0.0.1:3000:3000`), sets `security_opt: ["no-new-privileges:true"]` on all services, uses named volume `synthetic-data:/app/data`, and avoids `privileged` mode or Docker socket mounts.
- `backend/Dockerfile` uses pinned `python:3.14.4-slim-bookworm`, `pip install --no-cache-dir --require-hashes -r requirements.txt`, and non-root `USER 10001:10001`. `frontend/Dockerfile` uses pinned `node:24.15.0-bookworm-slim`, `NEXT_TELEMETRY_DISABLED=1`, and non-root `USER node`.
- `backend/app/settings.py` `validate()` rejects `APP_ENV=production` and any non-local setting (`DATA_MODE`, `AUTH_MODE`, `STORAGE_PROVIDER`, `REPOSITORY_PROVIDER`, `JOB_PROVIDER`, `LLM_PROVIDER`, `OCRIA_ENABLED`, `ZIA_FALLBACK_ENABLED`, `ALLOWED_ORIGINS`, relative `LOCAL_DB_PATH`) with `RuntimeError` across FastAPI `lifespan`, `migrate()`, `LocalSessions.issue()`, and `worker.main()`.

---

## 2. Test Evidence

Implemented in `backend/tests/test_security_m7.py`:
1. `test_path_traversal_defense_on_uploads_documents_and_storage`: Verifies malicious upload filenames (`../../etc/passwd`, Windows paths, null bytes) are ignored with random 32-hex IDs/keys, attachment headers remain fixed, invalid magic/MIME/oversized/>5 files/extra fields are rejected, traversal strings in statement/batch/transaction URLs return 404, and `LocalFiles.path()` rejects invalid owners, keys, and symlinks.
2. `test_unauthenticated_expired_revoked_and_cache_control_on_all_m4_m6_and_api_routes`: Enumerates all `/api/v1/` OpenAPI routes (explicitly asserting all 13 M4 and 5 M6 routes), verifies `401` + `WWW-Authenticate: Bearer` + `Cache-Control: private, no-store` for missing, `Basic`, malformed, unknown, expired, and `DELETE /api/v1/session`-revoked tokens (even with `X-Owner-Id` / `?owner_id=` spoofing), and checks `Cache-Control: private, no-store` across authenticated `2xx`/`4xx` responses.
3. `test_cross_tenant_idor_and_prompt_injection_on_m4_and_m6_routes`: Seeds two-account movements and conversations for `fixture-fern` and verifies `fixture-iris` receives `404`/empty-scoped results across M4/M6 routes; verifies direct, keyword-combined, indirect (narration-embedded), and tool-argument prompt injections cannot override owner scope, invoke unlisted tools, or leak secrets; verifies `cloud_consent=False` returns `400` with `Cache-Control: private, no-store` and unlisted OpenAI models/providers fail closed.
4. `test_production_config_fails_closed`: Verifies `validate()`, FastAPI `TestClient` lifespan, `LocalSessions().issue()`, and `migrate()` fail closed with `RuntimeError` under `APP_ENV=production` and non-local provider/origin/path overrides.
5. `test_cors_and_no_secret_leakage_in_api_responses`: Verifies `OPTIONS` preflight allows `http://localhost:3000`, denies untrusted origins (`https://evil.example`), and confirms `/api/v1/export` excludes `object_key`, session digests, and bearer tokens.

### Execution Status in This Worktree
- **Executed locally (Python 3.14.4 + FastAPI `TestClient` shim):** All 5 test functions in `backend/tests/test_security_m7.py` executed and passed (`5/5 PASS`).
- **Pending container verifier execution:** `docker compose exec -T backend python -m pytest -q`, `docker compose exec -T backend ruff check --no-cache app tests`, and frontend lint/typecheck/build/Playwright smoke could not run inside this sandboxed worktree (Docker named pipe access is blocked by the sandbox and `pytest`/`ruff`/`pdfplumber`/`reportlab` reside in the backend container image). These are handed to the M7 `@verifier` after swarm merge.

---

## 3. Findings & Hardening Recommendations

1. **Finding 1 (Low) — Unbounded analytics query parameters (`backend/app/analytics_api.py`)**: `start`, `end`, `account_id`, and `currency` use `str | None = Query(default=None)` without regex or length caps, unlike `agent/tools.py` (`WindowArgs` enforces `^\d{4}-\d{2}-\d{2}$` and `max_length=64`). No SQL injection risk exists because `filter_rows()` evaluates them in Python, but aligning validation with `WindowArgs` is recommended before cloud exposure.
2. **Finding 2 (Low) — Heuristic prompt-injection filter vs. external LLM payload minimization (`backend/app/providers/llm.py`)**: `MockLLMProvider.plan_tools()` checks a 5-phrase substring list for explicit injection refusal; unlisted phrasing paired with a financial keyword still routes to a tool (though server-side `owner` injection in `execute_tool()` enforces strict tenant isolation). For `OpenAIProvider.compose()`, `tool_results` (including normalized `merchant` strings from statement narrations) are serialized to OpenAI when `cloud_consent=True`; add merchant/narration sanitization before real-data cloud rollout.
3. **Finding 3 (Low) — Strict lowercase `Content-Type` check (`backend/app/import_api.py`)**: `request.headers.get("content-type", "").split(";")[0] != "multipart/form-data"` fails closed (415) on uppercase or padded media types; normalizing with `.strip().lower()` would improve standards compliance without weakening validation.
4. **Finding 4 (Informational) — Dev server vs. TLS static hosting (`frontend/Dockerfile`, `frontend/next.config.mjs`)**: `frontend/Dockerfile` runs `npm run dev` over HTTP for local Compose development while `next.config.mjs` sets `output: "export"`. Staging/production Catalyst hosting must serve the built static export behind HTTPS. PyMuPDF (AGPL) is confirmed absent from `backend/requirements.txt`.
5. **Finding 5 (Informational / Integration Gate) — Parallel M7 modules**: `entitlements`, `deletion` (`DELETE /api/v1/statements/{item}`, `DELETE /api/v1/me/data`), and `catalyst_adapters` were developed in parallel M7 worktrees. Verify cross-tenant isolation, `confirm: true` enforcement, shared-source movement preservation, quota exemption for export/deletion, and Catalyst adapter fail-closed checks immediately after merge.

---

## 4. Open Cloud-Only Gates (Catalyst Console / SDK / Worker Proof)

Before any real bank statement PDFs or public traffic are permitted:
1. **Catalyst AppSail FastAPI Auth & Ingress Proof**: Verify `zcatalyst_sdk.initialize(req=request)` inside FastAPI on Catalyst AppSail (India project `113264000000025001`, Development), confirm spoofed ingress headers are stripped, and verify logout, session expiry, cookie attributes, allowed origins, and CSRF controls.
2. **Hosted Auth & Restricted Signup Gate**: Configure Native Catalyst Hosted Auth + Google Social Login in Testing mode; prove a Custom User Validation function rejects unapproved signups before enabling social login (`docs/M2_CATALYST.md`).
3. **Catalyst Data Store Schema & Permissions Proof**: Provision tables, verify 8-byte `BigInt` precision/serialization and ZCQL `300`-row pagination stability, and test Scopes & Permissions with two ordinary app users plus backup retention and encryption at rest.
4. **Private Stratus Bucket Proof**: Create private bucket `heyyikes-dev-originals-113264000000025001` with authenticated template, owner-path policies, Data Encryption, and sensitive-data settings; prove anonymous and cross-user direct access are denied.
5. **Catalyst Job Pool OCR Worker Proof**: Confirm Tesseract English (`tesseract-ocr-eng`) and PDF dependencies run within cloud worker limits on synthetic scanned PDFs.
6. **Consent, Retention & Legal Review**: Document external LLM retention terms, enforce user cloud-consent persistence/audit, and complete qualified privacy/consumer compliance review before lifting the synthetic-only boundary.

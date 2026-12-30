# M7 local • 30 December 2026

Scope: v6 entitlements schema (`backend/app/entitlements_schema.py`, `backend/app/entitlements.py`, `GET /api/v1/entitlements`, atomic `BEGIN IMMEDIATE` quota enforcement on import batch cap and chat turns, export/deletion exempted), owner-scoped statement deletion and full data erasure (`backend/app/deletion.py`, `DELETE /api/v1/statements/{item}`, `DELETE /api/v1/me/data`), fail-closed Catalyst adapter interfaces and 14-table Data Store spec (`backend/app/catalyst_adapters.py`, `infrastructure/catalyst/schema.json`, `docs/M7_CATALYST_PLAN.md`), security audit and regression tests (`backend/tests/test_security_m7.py`, `docs/M7_SECURITY_AUDIT.md`), v6 schema/router wiring (`backend/app/{db,main,import_api,agent_api}.py`), and `compose.yaml` read-only mount `./infrastructure/catalyst:/infrastructure/catalyst:ro`.

**Local M7 passed.** No live Catalyst provisioning, remote deployments, or real financial records were exercised; open Catalyst cloud gates require explicit user approval per [M7_CATALYST_PLAN.md](M7_CATALYST_PLAN.md) and [M7_SECURITY_AUDIT.md](M7_SECURITY_AUDIT.md).

## Verification

| Actual command | Result |
|---|---|
| `docker compose up --build -d --wait --wait-timeout 180` | Exit 0; `migrate` exited 0 (v6 schema ready), `backend`, `worker`, `frontend` healthy |
| `docker compose exec -T backend python -m pytest -q` | Exit 0; 51 passed in 28.71s (M1–M6 + `test_entitlements.py`, `test_deletion.py`, `test_catalyst_adapters.py`, `test_security_m7.py`) |
| `docker compose exec -T backend ruff check --no-cache app tests` | Exit 0; all checks passed |
| `npm.cmd run lint`, `npm.cmd run typecheck`, `npm.cmd run build`, `npm.cmd run smoke` (in `frontend/`) | All exit 0; static export generated, 3 Playwright tests passed |

## Next steps
- Review [M7_CATALYST_PLAN.md](M7_CATALYST_PLAN.md) and [M7_SECURITY_AUDIT.md](M7_SECURITY_AUDIT.md) and explicitly authorize Catalyst Development provisioning, Stratus private bucket setup, Catalyst Auth, and async OCR worker deployment before any remote write or real-data onboarding.

# M6 local • 30 December 2026

Scope: bounded read-only agent graph (`backend/app/agent/{graph,tools}.py`), 13 Pydantic-validated tools with server-injected owner scope, typed LLM provider adapters (`backend/app/providers/llm.py`: deterministic `MockLLMProvider`, allowlisted `OpenAIProvider` behind explicit `cloud_consent`, `SecondaryProvider` stub), v5 `agent_messages` schema, `POST /api/v1/agent/chat`, `GET /api/v1/agent/conversations/{id}/messages`, interactive `ChatPanel`, and M6 evaluation suite (`backend/tests/test_agent.py`).

**Local M6 passed.** No live cloud LLM API calls were made; `OpenAIProvider` was verified with mocked HTTP responses and explicit consent gating.

## Verification

| Actual command | Result |
|---|---|
| `docker compose up --build -d --wait --wait-timeout 180` | Exit 0; v5 migration applied, `backend`, `worker`, `frontend` healthy |
| `docker compose exec -T backend python -m pytest -q` | Exit 0; 30 passed (M1–M5 + M6 golden questions, prompt injection, tenant isolation, tool budget, provider errors, mocked OpenAI HTTP) |
| `docker compose exec -T backend ruff check --no-cache app tests` | Exit 0; all checks passed |
| `npm.cmd run lint`, `npm.cmd run typecheck`, `npm.cmd run build`, `npm.cmd run smoke` (in `frontend/`) | All exit 0; 3 Playwright tests passed |

## Next steps
- **M7 — Catalyst integration, asynchronous worker proof and security**: requires explicit user approval before provisioning Catalyst Data Store tables, Stratus bucket, Auth settings, or Job Pool.

# M5 local • 30 December 2026

Scope: complete functional Next.js static-export frontend (`frontend/app/{page,analytics,workspace_extras,imports,layout,globals.css}`, `frontend/lib/api.ts`) covering landing/auth, Overview, Statements, Transactions (with audited corrections), Analytics, Insights (with transfer confirmation), Simulator, Chat (owner-scoped history + M6 notice), and Settings (export + synthetic-mode disclosure).

**Local M5 passed.** Static export (`output: "export"`) builds cleanly with zero frontend secrets.

## Verification

| Actual command | Result |
|---|---|
| `npm.cmd run lint`, `npm.cmd run typecheck`, `npm.cmd run build` (in `frontend/`) | All exit 0; static export generated |
| `docker compose up --build -d --wait --wait-timeout 180` | Exit 0; `backend`, `worker`, `frontend` healthy |
| `npm.cmd run smoke` (in `frontend/`) | Exit 0; 3 Playwright tests passed (`overview.spec.ts`, `imports.spec.ts`, `m5_workspace.spec.ts`) |

## Next steps
- **M6 — LangGraph agent and provider adapters**: bounded read-only tool graph, deterministic mock adapter, OpenAI + second user-selected provider adapter, prompt-injection & tenant-isolation evals.

# M4 local • 30 December 2026

Scope: pure Decimal/minor-unit financial engine (`backend/app/financial_engine/`), owner-scoped v4 financial memory (`transaction_overrides`, `merchant_rules`, `correction_audit`, `confirmed_transfers`), analytics/insights/scenario APIs, and deterministic unit + API isolation tests.

**Local M4 passed.** Pure financial logic stays independent of FastAPI, SQLite, Catalyst, OCR, and LLM.

## Implemented capabilities
- **Normalization & overrides** (`normalize.py`): deterministic channel detection (`UPI`, `ATM`, `NEFT`, `IMPS`, `RTGS`, `card`, `cheque`, `cash`, `unknown`), merchant/category rules, user transaction overrides and reusable merchant rules applied first.
- **Transfers & refunds** (`transfers.py`): one-to-one internal transfer matching across owned accounts within 3 days; ambiguous/unconfirmed pairs require confirmation; confirmed transfers excluded from income/expense while retained in gross cashflow; refund/reversal candidate detection.
- **Aggregations** (`analytics.py`): currency-grouped gross inflows/outflows vs classified income/expense, category/merchant breakdowns, monthly trends, chronological running-balance history (missing balances never zero-filled), coverage and evidence IDs.
- **Intelligence & simulator** (`intelligence.py`): recurring obligation vs subscription detection, median/IQR anomaly detection with insufficient-history guard, >=2-month moving-average forecast with uncertainty range, discretionary savings opportunities, and exact-arithmetic what-if simulator.
- **API routes** (`analytics_api.py`): `PATCH /api/v1/transactions/{id}`, `GET /api/v1/transactions/{id}/audit`, `GET /api/v1/analytics/{overview,cashflow,categories,merchants,monthly,recurring,anomalies,forecast}`, `GET /api/v1/insights`, `POST /api/v1/transfers/confirm`, `POST /api/v1/scenarios/simulate`.

## Verification

| Actual command | Result |
|---|---|
| `docker compose up --build -d --wait --wait-timeout 180` | Exit 0; v4 migration applied, `backend`, `worker`, `frontend` healthy |
| `docker compose exec -T backend python -m pytest -q` | Exit 0; 26 passed (M1 foundation, M2 tenancy, M3 ingestion, M4 pure engine + API/isolation) |
| `docker compose exec -T backend ruff check --no-cache app tests` | Exit 0; all checks passed |
| `npm.cmd run lint`, `npm.cmd run typecheck`, `npm.cmd run build`, `npm.cmd run smoke` (in `frontend/`) | All exit 0; 2 Playwright tests passed |

## Next steps
- **M5 — Complete functional frontend** through Motion Sites + Codex: overview, statements, transactions, analytics, insights, simulator, agent chat, settings.

# M3 local • 30 December 2026

Scope: bounded batch uploads, one durable local worker, page-level native/OCR extraction, source-linked staging, validated commits and review. Verify fixture gold rows, overlap, repeated imports, distinct same-amount purchases, corrupted inputs, OCR failures, private files, migrations and browser workflow. Preserve the December M1 overview, M2 sessions and root Northstar prototype. Dependencies are local PDF libraries (`pdfplumber`, `pypdf`, `pypdfium2`, `reportlab`, `pillow`) and the existing English Tesseract 5.3.0 binary.

**Local M3 passed. Live Catalyst integration, OCRia-Nano/LiteParse and Zia remain unconfigured and unverified.**

## Measured extraction results (synthetic fixtures)

| Fixture | Pages & method | Rows parsed | Validation issues | Measured time |
|---|---|---|---|---|
| `sbi-native.pdf` | 2 native | 3 | 0 | 22.4 ms |
| `sbi-overlap.pdf` | 1 native | 2 | 0 | 7.7 ms |
| `hdfc-native.pdf` | 1 native | 2 | 0 | 6.1 ms |
| `icici-scan.pdf` | 1 OCR (180 DPI) | 2 | 0 (held in `needs_review` until human approval) | 390.3 ms |

Supported synthetic formats: `SBI`, `HDFC`, and `ICICI` fictional INR layouts (`synthetic-inr/1` in `backend/app/statement_parser.py`). All other bank layouts and real statements are unsupported.

## Verification

| Actual command | Result |
|---|---|
| `docker compose config --quiet`, `docker compose up --build -d --wait --wait-timeout 180` | Exit 0; `migrate` exited 0, `backend`, `worker`, `frontend` healthy |
| `docker compose exec -T backend python -m pytest -q` | Exit 0; 19 passed (M1 foundation, M2 tenancy, M3 gold extraction, overlap, duplicates, same-amount rows, corrupt PDFs, OCR empty/failure, password unlock, lease recovery, mixed pages, two-user isolation) |
| `docker compose exec -T backend ruff check --no-cache app tests` | Exit 0; 0 errors |
| `npm.cmd run lint`, `npm.cmd run typecheck`, `npm.cmd run build` (in `frontend/`) | All exit 0; static export generated |
| `npm.cmd run smoke` (in `frontend/`) | Exit 0; 2 Playwright tests passed (`overview.spec.ts`, `imports.spec.ts`) |

## Limitations & next steps

- Only the 3 synthetic INR layouts (`SBI`, `HDFC`, `ICICI`) are supported; OCRia-Nano/LiteParse and Zia are disabled.
- Statement deletion and full account deletion are not yet implemented (deferred to M7).
- Next milestone: **M4 — Financial engine, deterministic analytics and scenarios** (pure Decimal/minor-unit analytics, channel/merchant normalization, internal transfer matching, recurrence, anomalies, forecasts, what-if simulator).

# M2 local • 30 December 2026

Scope: upgrade populated version-1 SQLite volumes, introduce a local session verifier and private blob/repository interfaces, protect the existing overview and expose owner-scoped synthetic records and originals. Acceptance requires two concurrent fictional identities, guest/invalid/expired/revoked denials, private download and mutation isolation, idempotent migration, retained M1 totals and a browser smoke. Prerequisites are the M1 Docker stack and synthetic fixtures. Live Catalyst work requires separate approval.

**Local M2 passed. Live integration remains pending approval and verification.** The M1 synthetic database was backed up inside the named volume at `/app/data/pre-m2-o2830khq.sqlite` with the services stopped. A restore into a scratch database passed integrity and ledger-count checks. The live local volume then migrated to v2. The frontend, backend and worker were healthy afterward. The root Northstar prototype was preserved.

| Actual command | Result |
|---|---|
| `docker compose config --quiet`, `docker compose build`, `docker compose up -d --wait --wait-timeout 180`, `docker compose ps` | Exit 0; loopback web/API, worker healthy. |
| `docker compose run --rm --no-deps backend python -m pytest -q`, then `docker compose exec -T backend python -m pytest -q` | Both exit 0; 11 passed. Tests use fresh synthetic databases and two simultaneous sessions. |
| `docker compose run --rm --no-deps backend ruff check --no-cache app tests` | Exit 0 after sorting imports. |
| `docker compose run --rm --no-deps frontend npm run lint`, `npm run typecheck`, `npm run build` in the same one-off frontend context | All exit 0; static export generated. |
| `npm.cmd run smoke` from frontend/ | Exit 0; 1 Chromium test passed after narrowing an alert locator. Invalid sign-in, Fern balance and download, sign-out, Iris balance and isolation. |
| Worker image's `pdfinfo`, run against both private originals in the backend container | Exit 0; two readable one-page PDFs. |

Protected-route tests enumerate the published OpenAPI routes and check anonymous, malformed, unknown and expired credentials. Other tests cover revocation, owner-scoped lists/details across five collections, export, confirmed conversation deletion, denial of foreign file IDs, missing/damaged originals, stable private keys on replay and migration of previously populated M1 data. The browser displayed ₹23,585.10 for Fern and ₹36,850.00 for Iris.

**Files added:** backend/app/{auth,repository,storage,fixture_pdf}.py, backend/tests/{conftest,test_tenancy}.py and docs/M2_CATALYST.md.

**Files updated:** backend/app/{main,db,settings}.py, backend/tests/test_foundation.py, frontend/app/page.tsx, frontend/tests/overview.spec.ts, compose.yaml, .env.example, README.md and docs/{API_CONTRACT,ARCHITECTURE,DATABASE_SCHEMA,DECISIONS,SECURITY,PROGRESS}.md. No dependencies added.

For local access, issue a 15-minute fixture token using the README. The [live M2 resource and sign-in checklist](M2_CATALYST.md) identifies the required manual actions. Next functional milestone is M3 synthetic PDF ingestion and reconciliation. The local fixtures exercise storage and tenancy only; they establish no bank-format coverage. Cloud identity/permissions, full account and shared-statement deletion, hosted CI and the unavailable Cloudflare audit skill remain unverified.

# M0 and M1 • 29 December 2026
M0 covers repository and tool inventory, official documentation, local/cloud adapter decisions and release gates. Acceptance requires recording the evidence and distinguishing account-level unknowns.
M1 covers backend/, frontend/, compose.yaml, synthetic seed and worker, a read-only demo, locks and CI. Acceptance requires migration, loopback startup, health checks, repeatable two-user fixtures, isolation and exact-value tests, Tesseract English, lint, strict types, static build and a browser smoke. The existing Northstar prototype stays separately accessible.
Prerequisites are Docker Desktop Linux and access to public dependency registries on first build. Cloud credentials are unnecessary.

## Outcome

M0 discovery and M1 local acceptance passed. Work was performed on the existing monarch-clone branch with its uncommitted prototype. Windows build 26300, Docker Linux 29.10.2, Compose 5.8.1, Node 24.15.0, Python 3.14.4 and Codex CLI 0.180.0 were observed. Live MCP discovery was performed through this session. See [decisions](DECISIONS.md) for the confirmed India project and [security](SECURITY.md) for remaining gates.

Created the FastAPI service, schema migration, atomic fixture worker and tests under backend/, the Next.js shell, runtime contract validation and browser test under frontend/, service Dockerfiles and build allowlists, compose.yaml, .env.example and a local-equivalent GitHub Actions workflow. Extended the existing README and ignore rules. M1 images include development test tools. Release images are a separate staging deliverable.

| Actual command | Result |
|---|---|
| `git check-ignore .env` | Exit 0, ignored |
| `docker compose config --quiet` | Exit 0 |
| `docker compose up --build -d --wait --wait-timeout 180` | Exit 0 on initial creation and rebuild with persisted state |
| `docker compose ps` | Exit 0, frontend, backend and worker healthy; published ports on 127.0.0.1 |
| `docker compose logs --tail=100 backend worker` | Exit 0, normal startup |
| `docker compose exec -T backend python -m pytest -q` | Exit 0, six passed; configuration rejection, both owners, failed-job rollback, concurrent claims, idempotence, schema readiness, precision beyond JavaScript safe-integer range |
| `docker compose exec -T backend ruff check --no-cache app tests` | Exit 0 after correcting Windows build-context execute bits and fixture setup |
| `docker compose exec -T frontend npm run lint` and `docker compose exec -T frontend npm run typecheck` | Both exit 0 |
| `docker compose run --rm --no-deps frontend npm run build` | Exit 0, static export generated |
| `docker compose exec -T worker tesseract --version` and `docker compose exec -T worker tesseract --list-langs` | Both exit 0; 5.3.0, eng and osd |
| `docker compose exec -T backend id -u` and `docker compose exec -T frontend id -u` | Both exit 0, 10001 and 1000 respectively |
| `npm.cmd run smoke` from frontend/ | Exit 0, one Chromium test passed against Docker after rebuild; ₹23,585.10, three scoped entries and evidence navigation |
| `docker compose run --rm --no-deps -e APP_ENV=production backend python -m app.db` | Expected exit 1; rejected APP_ENV before opening the database |

The second user's two rows total ₹36,850.00. All amounts are synthetic. No PDF extraction, live model call, Catalyst sign-in or deployed integration was exercised. CI commands were exercised locally; the hosted workflow has not run. npm reported that the pinned ESLint 9 line is out of support; review compatibility with the Next.js lint plugins before a release.

## Handoff

The local stack is running at http://localhost:3000. No manual action is required to use it. To stop it while retaining fixtures, run `docker compose down`. Before live M2 tests, review the India Development resource plan and authorize specific changes. Configure test users and the exact Google callback under Catalyst Authentication and Google Cloud Console only after approval. Keep secret values out of chat.

Next is M2 identity, tenancy, repository and private storage. Acceptance requires ownership checks on all implemented resource paths, denial tests for guests/expired sessions and cross-user access, exact ID/amount round trips, authorized private downloads and a verified development auth flow. Select the second live model provider before M6. Bank-format support remains unverified until M3.

# Heyyikes 💸(A Finance Agent)

### Wait—I spent *that* much?

Heyyikes is a **personal financial intelligence agent** designed to help you understand where your money goes—and decide what to do next.

The idea is simple: upload bank statement PDFs, turn transactions into a clear financial picture with source-page provenance, and ask questions or simulate what-if changes using exact arithmetic.

> **Current status:** Heyyikes has completed **M1–M7 locally** in Docker using **synthetic data only**. It runs with local 15-minute fixture sessions, SQLite (schema v6), private local statement files, Tesseract OCR, and a deterministic mock LLM provider. Live Zoho Catalyst provisioning, cloud authentication, live LLM API calls, and real bank statements remain unconfigured and require explicit approval before use.

---

## The idea

Bank statements scatter activity across accounts, months, and overlapping PDFs. Heyyikes consolidates them into verifiable records:

```text
Bank statement PDFs (native or scanned)
        ↓
Extract, OCR, and reconcile balances
        ↓
Normalize, match transfers, and store memory
        ↓
Analyze cash flow, anomalies, and forecasts
        ↓
Ask a read-only agent and simulate what-if scenarios
```

Every answer, chart, and simulation ties back to exact integer minor-unit calculations, stated assumptions, coverage windows, and transaction source IDs—without payments, trading, or autonomous financial actions.

## What Heyyikes is built to do

- **Bring statements together** — Batch-upload multiple bank statement PDFs across accounts and handle overlapping periods idempotently.
- **Extract and validate** — Parse native PDF text first, fall back to Tesseract OCR on scanned pages, check running/closing balances, and flag uncertain rows for review.
- **Show the bigger picture** — Separate gross cash inflows/outflows from classified income/expenses, grouped strictly by currency.
- **Remember financial history** — Persist owner-scoped transaction corrections, reusable merchant rules, and confirmed internal transfers separately from chat history.
- **Answer questions safely** — Run a read-only, bounded agent graph over 13 Pydantic-validated tools with server-injected user scope.
- **Support decisions** — Surface recurring obligations vs. subscriptions, median/IQR spending anomalies, qualified forecasts, and an exact what-if savings simulator.
- **Keep user control** — Export JSON snapshots and delete individual statements (preserving movements still shared with overlapping imports) or wipe all personal records regardless of plan limits.

The initial target is a cloud web app on Zoho Catalyst, with future exploration of offline PC and compatible mobile editions sharing the pure Python financial core.

## What works today (Local M7)

The local Docker workspace currently provides:

- **Multi-PDF ingestion & review (`M3`)**: Batch upload up to 5 PDFs (2 MiB each), durable SQLite worker (`heyyikes-worker-1`), `pdfplumber` + Tesseract 5.3.0 (`eng`), transient password unlock, review/audit trail, and page/line provenance across 3 synthetic INR layouts (`SBI`, `HDFC`, `ICICI`).
- **Pure financial engine & memory (`M4`)**: Exact minor-unit/`Decimal` analytics, channel/merchant normalization, one-to-one transfer matching with confirmation, recurring/anomaly/forecast intelligence, audited corrections (`PATCH /api/v1/transactions/{id}`), and what-if simulation (`POST /api/v1/scenarios/simulate`).
- **8-tab web workspace (`M5`)**: Next.js static export (`Overview`, `Statements`, `Transactions`, `Analytics`, `Insights`, `Simulator`, `Chat`, `Settings`) with zero frontend secrets.
- **Bounded read-only agent (`M6`)**: 13 owner-scoped tools, `MockLLMProvider` active locally, allowlisted `OpenAIProvider` behind explicit `cloud_consent` (mock-HTTP tested), and `SecondaryProvider` interface.
- **Quotas, deletion & Catalyst readiness (`M7`)**: Race-safe `free_mvp` quotas (with export/deletion always exempt), shared-source statement deletion (`DELETE /api/v1/statements/{id}`), full owner erasure (`DELETE /api/v1/me/data`), fail-closed Catalyst adapter skeletons, and a 51-test backend suite.

The workspace uses **synthetic data only**. It is not connected to a real bank or live cloud account.

---

# Getting started

## Prerequisites

You need:

- Docker Desktop running with **Linux containers**.
- A terminal opened in the Heyyikes project directory.
- A web browser.

Node.js and npm are additionally required on your host if you want to run the Playwright browser smoke tests from `frontend/`.

## 1. Start the application

Open PowerShell in the project directory and run:

```powershell
docker compose config --quiet
docker compose up --build -d --wait
docker compose ps
```

The `frontend`, `backend`, and `worker` containers should appear as healthy (with `migrate` completing schema v6).

Open the workspace:

**[http://localhost:3000](http://localhost:3000)**

Compose supplies the local synthetic configuration from [`.env.example`](.env.example). The browser connects through `localhost`; the containers communicate with one another through Compose networking.

## 2. Sign in with a fictional user

Issue a local 15-minute bearer token in your terminal:

```powershell
docker compose exec backend python -m app.auth fixture-fern
```

Paste the command's output into the **Local session token** field in the workspace.

To test tenant isolation with the second fictional user, run:

```powershell
docker compose exec backend python -m app.auth fixture-iris
```

### Local session behavior

- Each token lasts **15 minutes** (stored server-side as a SHA-256 digest).
- **Sign out** revokes the current token (`DELETE /api/v1/session`).
- Refreshing the page clears the browser's in-memory token.
- Keep tokens out of chat messages, commits, and logs.

## 3. Explore the API

With the application running, open:

**[http://localhost:8000/docs](http://localhost:8000/docs)**

All `/api/v1/*` routes enforce Bearer authentication, server-derived owner scoping, and `Cache-Control: private, no-store`.

## 4. Run checks and tests

### Backend tests and linting

```powershell
docker compose exec backend python -m pytest -q
docker compose exec backend ruff check --no-cache app tests
```

### Check available OCR languages

```powershell
docker compose exec worker tesseract --list-langs
```

### Frontend checks

```powershell
docker compose exec frontend npm run lint
docker compose exec frontend npm run typecheck
docker compose run --rm --no-deps frontend npm run build
```

A separate build container keeps the running development server's cache independent.

### Browser smoke tests

Run these commands from the project root (use `npm.cmd` in Windows PowerShell if `npm.ps1` is blocked by execution policy):

```powershell
cd frontend
npm ci
npx playwright install chromium --only-shell
npm run smoke
cd ..
```

The Playwright suite tests M2 session isolation, M3 scanned PDF OCR upload/review/rejection, and M5/M6 analytics, simulator, transactions, settings, and agent chat.

## 5. Stop the application

From the project root:

```powershell
docker compose down
```

SQLite data and synthetic original PDFs persist in the private named Docker volume (`synthetic-data`).

---

# Project direction

## Current milestone: M7 (Local complete · Cloud pending approval)

All local milestones (`M1` through `M7`) are implemented and verified in Docker:

- `M1–M2`: Docker foundation, v1–v2 schema, bearer sessions, two-user isolation, private blob storage.
- `M3`: Multi-PDF upload, durable worker, `pdfplumber` + Tesseract OCR, balance validation, review/audit, source provenance.
- `M4`: Pure minor-unit financial engine, transfer/refund detection, recurrence, anomalies, forecasts, what-if simulator.
- `M5`: Complete 8-tab static-export Next.js frontend.
- `M6`: Bounded read-only agent graph, 13 validated tools, deterministic mock + consent-gated OpenAI adapter.
- `M7`: Server-side quotas/entitlements, shared-source statement deletion & full data erasure, fail-closed Catalyst adapters, and security regression suite.

## Next milestone: Approved Catalyst Dev Provisioning & M8 Handover

Before any remote cloud writes or real statements:

1. Review and approve the Development provisioning plan (India Project ID `113264000000025001`).
2. Provision the 14 Data Store tables, private Stratus bucket, Native Hosted + restricted Google Auth, AppSail FastAPI service, and Job Pool OCR worker proof.
3. Re-run two-user isolation, auth callback, async OCR, export/deletion, and quota tests in staging (`M8`).

## Technology stack

| Layer | Local (Verified) | Cloud Target (Pending Approval) |
|---|---|---|
| Frontend | Next.js 16 (static export), React 19, TypeScript, Tailwind CSS | Catalyst Web Client Hosting / AppSail |
| Backend | Python 3.14, FastAPI, Pydantic v2 | Zoho Catalyst AppSail |
| Agent orchestration | Bounded read-only graph + 13 typed tools (`MockLLMProvider`) | OpenAI (`cloud_consent`) + user-selected secondary provider |
| Data & files | SQLite (v6) + private local files (`0700`/`0600`) | Catalyst Data Store + private Stratus bucket |
| PDF & OCR | `pdfplumber`, `pypdf`, `pypdfium2`, Tesseract 5.3.0 (`eng`) | Bounded worker / Catalyst Job Pool (OCRia-Nano/Zia opt-in deferred) |
| Environment & QA | Docker Compose, Pytest (51 tests), Ruff, Playwright (3 E2E specs) | Staged Catalyst Development verification |

See the project documentation for details, schemas, and audit findings:

- [Milestone evidence](docs/PROGRESS.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Catalyst M7 provisioning plan](docs/M7_CATALYST_PLAN.md)
- [Security audit & open gates](docs/M7_SECURITY_AUDIT.md)
- [Live Catalyst M2 prerequisites](docs/M2_CATALYST.md)

---

# Earlier prototype: Northstar

Northstar is the earlier standalone personal finance dashboard preserved alongside Heyyikes.

It demonstrates account balances, transactions, cash flow, and a monthly spending plan using fictional sample data.

## Open Northstar

Open `index.html` in a browser. No build step or dependencies are required.

## How its data works

The dashboard uses fictional accounts and transactions stored in `app.js`. Transactions added through the interface persist in browser local storage.

- Cash flow sums income and expenses while excluding transfers and hidden items.
- Net worth combines account assets and liabilities.
- Adding a transaction does not update an account balance; balances are treated as separate provider data.
- Nothing is uploaded or connected to a bank.

## Reference research

The prototype was informed by publicly described personal finance concepts and Monarch's published help pages:

- [Understanding Data Providers and Connections](https://help.monarch.com/hc/en-us/articles/33707613533972-Understanding-Data-Providers-and-Connections)
- [Creating Your Budget in Monarch](https://help.monarch.com/hc/en-us/articles/360048883631-Creating-Your-Budget-in-Monarch)
- [Cash Flow](https://help.monarch.com/hc/en-us/articles/20504904768020-Cash-Flow)
- [Privacy and Security](https://help.monarch.com/hc/en-us/articles/360048393572-Privacy-and-Security)
- [Transfers and Credit Card Payments](https://help.monarch.com/hc/en-us/articles/360048393292-Transfers-and-Credit-Card-Payments)
- [Transaction Rules](https://help.monarch.com/hc/en-us/articles/360048393372-Transaction-Rules)
- [Editing Transactions](https://help.monarch.com/hc/en-us/articles/360048393532-Editing-Transactions)

Monarch's exact private categorization model, sync scheduling, matching thresholds, and backend architecture are not established by these sources. Northstar is a local prototype; it does not connect to financial institutions or reproduce Monarch's private implementation.

---

<p align="center">
  <strong>Heyyikes</strong><br>
  From <em>"Where did my money go?"</em> to <em>"What can I do differently?"</em>
</p>

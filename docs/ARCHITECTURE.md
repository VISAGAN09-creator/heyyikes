# Runtime boundaries
```mermaid
flowchart LR
  Browser --> API[FastAPI with verified scope]
  API --> Blob[Private original PDF]
  API --> Job[Durable import record]
  Job --> Worker
  Worker --> Extract[Native geometry or bounded page OCR]
  Extract --> Review[Staging and reconciliation]
  Review --> Ledger[Committed evidence-linked ledger]
  API --> Graph[Bounded read-only LangGraph]
  Graph --> Tools[Typed scoped calculations]
  Tools --> Ledger
  Tools --> Check[Validate evidence and format exact numbers]
  Check --> Browser
```
The diagram is the target. M1 exercises only a fixed fictional ledger, an atomic fixture job and an original Next.js shell. FastAPI owns the contract. Static export suits client-side fetching. Hosted login callbacks, custom domains and credentialed CORS require a staging test before deciding between Web Client Hosting and Node AppSail. [Next.js export constraints](https://nextjs.org/docs/app/guides/static-exports)

## Configuration

[.env.example](../.env.example) lists every active M2 setting and its default. Compose passes only NEXT_PUBLIC_API_BASE_URL to Next.js. APP_ENV, DATA_MODE, AUTH_MODE, STORAGE_PROVIDER, REPOSITORY_PROVIDER, JOB_PROVIDER, LOCAL_DB_PATH, ALLOWED_ORIGINS, LLM_PROVIDER, OCR_PROVIDER, OCRIA_ENABLED and ZIA_FALLBACK_ENABLED are server-side. Console-issued sessions bind a request to one of the two fictional subjects. Direct Python startup requires explicit configuration; Compose supplies it. The future cloud names, owners and manual credential locations are in [the environment checklist](../ENVIRONMENT_CHECKLIST.md). Local mode has no consumer for cloud secrets.

| Boundary | Local development | Planned Catalyst |
|---|---|---|
|Identity|Verified local bearer session|Native hosted email/Google, verified request-scoped SDK subject|
|State and originals|SQLite, private volume|Data Store owner queries, private Stratus|
|Jobs|Single worker, atomic SQLite transaction|Job Scheduling with durable status|
|Runtime|Linux containers on loopback|AppSail managed or custom OCI after regional checks|
|Financial answers|Fixed fixture cash movement and evidence|Pure finance core, bounded tools, LangGraph and consented provider|
Document imports should return 202 before processing. The documented AppSail request ceiling is 30 seconds and Job Functions allow up to 15 minutes. Neither establishes that the project's jobs can load Tesseract. Before cloud integration, run a timed English-page synthetic extraction with cancellation, retry and memory measurements in the approved pool. [AppSail limits](https://docs.catalyst.zoho.com/en/faq/serverless/appsail-resource-limits/) · [Job Functions](https://docs.catalyst.zoho.com/en/serverless/help/functions/job-functions/)

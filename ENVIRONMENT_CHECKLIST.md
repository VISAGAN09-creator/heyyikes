# Heyyikes — Manual setup, credentials and environment checklist
29 December 2026 • Windows + Docker Desktop

## 1. What must you do personally?

You do NOT have to create database tables manually or paste keys into source code.
Codex can create local configuration templates, implement integrations and inspect the
available MCP tools. Remote provisioning, billing and third-party authorization are
manual approval boundaries.

| Task | Required when | Your action |
|---|---|---|
| Start Docker Desktop; confirm hello-world | Now | Already done |
| Open/create local Git directory | Now | Reuse existing repo, or create D:\Heyyikes |
| Create private GitHub repo (recommended) | Before remote push | Confirm repo and authenticate Git |
| Verify Catalyst MCP | Now | codex mcp list, then /mcp inside Codex |
| Verify Motion Sites MCP | Now | Check tools available; authorize account if needed |
| Confirm Catalyst portal/project/region | Discovery | Create/select Heyyikes development project; share only non-secret identifiers |
| Catalyst CLI, if required | Before CLI linking/serving/deploying | Install/login on host; approve OAuth browser flow |
| Confirm Catalyst runtime auth method | Before cloud integration | Codex identifies exact supported SDK pattern; you approve scopes/credentials |
| Native email login | Before real auth tests | Configure development sign-in/sign-up/reset and test inbox |
| Google OAuth | Before Google login tests | Configure OAuth consent/test users and callback URI, store secret in Catalyst console |
| Configure runtime LLM providers | Before live AI tests | Select provider(s)/models, get separate developer API credentials and spending caps |
| Zia OCR | Optional later | Confirm availability, data terms, limits/cost; authorize fallback |
| OCRia-Nano | Evaluation later | Approve model download/license and compare against synthetic fixture gold data |
| Cloud staging deploy | After functional MVP gates | Approve resource plan, region, costs and destination |
| Real statements | LAST | Security signoff, informed consent, appropriate test environment, approval |

For the first local M0/M1 milestone, no real bank PDFs, Catalyst secrets, Google OAuth
secrets, OCR API key or LLM API key are required. A deterministic demo provider and
synthetic data make development/test possible before paid services or private data.

## 2. Catalyst console and optional CLI

1. Sign in to https://console.catalyst.zoho.com/ (choose your actual data center/portal).
2. Create/select project Heyyikes in the development environment. Do not create
   duplicate projects if one exists. Record project ID, region/data-center, organization/
   portal, project domain and dev ZAID only if applicable to the selected auth flow.
3. Confirm the project has appropriate access to Authentication, Data Store, Stratus,
   AppSail, Job Scheduling and Zia OCR. User approves provisioning/cost before writes.
4. Ask Codex to inspect Catalyst MCP tools' actual permissions and API coverage.
   MCP authorization is for developer operations; it is not the running app's credential.
5. If CLI is required, on your host:

       npm install -g zcatalyst-cli
       catalyst --version
       catalyst login

   Authorize the correct data center in browser. Follow the official docs for
   associating an existing project and initializing components (e.g. catalyst init);
   ask Codex to validate the target and avoid overwriting repo files. Do not run
   catalyst deploy or switch to production during initial setup.
6. For AppSail, verify request-scoped official Python SDK initialization/auth mapping.
   A local Docker service that calls a cloud API may require a different supported
   OAuth/service authorization flow; Codex must confirm scopes, refresh behavior and
   region-specific URLs. Don't assume there is a single universal Catalyst API key.
   Never use a developer's personal CLI session as the production identity. Only
   provision service credentials that the approved architecture actually needs.

Where to place credentials:
- Catalyst-hosted authentication: console configuration (not source).
- Development server: ignored backend env file or secret store/mount, not in prompt.
- Cloud runtime: Catalyst supported runtime configuration/secret handling; restrict
  access to collaborators and avoid storing secrets in committed app-config JSON.
  Catalyst docs describe environment variables as visible to authorized collaborators;
  use a supported secret mechanism where available, rotate and limit permissions.
- Frontend: only documented public project config and API/hosted-login URLs.
- Google OAuth client secret: Catalyst console for the chosen OAuth integration;
  do not put it in NEXT_PUBLIC variables.
- MCP auth: Codex's own protected configuration/login, not application env.

## 3. Authentication: Google + email

Initial recommendation: Native Catalyst Hosted Authentication (or Embedded if the
verified frontend/deployment flow requires it). Email means signup/sign-in/password
reset via Catalyst; use its supported verification settings. No bespoke password DB.

1. In the development project's Authentication configuration, enable the chosen
   native auth type and enable signup only for approved testing. Use synthetic tester
   identities, restrict access as practical; no public launch yet.
2. In the Catalyst Social Logins configuration obtain the precise Google callback URI.
   Catalyst documents app-domain and environment ZAID placeholders. Substitute the
   actual development values exactly; do not guess the redirect URL or reuse prod.
3. In Google Cloud Console (https://console.cloud.google.com/) create/select the OAuth
   project, configure consent screen and authorized test users, create a Web application
   client and register the exact authorized callback(s) and origins where required.
   Paste the client ID and secret in Catalyst's Google login configuration.
4. Test verified sign-in, logout, reset, expired session, denied consent and callbacks.
   Configure account linking deliberately; do not merge users solely on an unverified
   email address. Confirm backend gets and verifies session/user identity via an
   officially supported Catalyst flow, not a browser-supplied user ID.
5. Before production, independently configure the real environment domain and ZAID/
   callback(s), rotate/restrict credentials as appropriate, and verify allowed origins,
   cookie/CSRF settings and account deletion. If production public signup is required,
   approve it separately.

## 4. Runtime AI provider credentials

Codex CLI's OpenAI models write code. Heyyikes' own LangGraph agent calls runtime
models via separately configured provider adapters. A ChatGPT/Codex subscription is
not automatically runtime API billing.

The initial live provider proposal is OpenAI, with a second provider selected by you
after evaluating data policy, cost, tool calling and region (e.g., Anthropic or Gemini).
The architecture must support switching models/providers through configuration; do
not hardcode model IDs or silently send data to another provider on failure.

- OpenAI: https://platform.openai.com/api-keys (developer account, key, budget).
- Second provider: use its official developer dashboard, only if approved; use
  separate environment keys and budgets. Codex verifies currently supported model IDs.
- Do not create live keys until ready to test adapters. Always scope test keys, avoid
  logging them, set application usage caps and revoke/rotate any key accidentally leaked.
- No raw statement uploads to a model provider by default. Send only necessary selected
  data/aggregates, with user consent and documented retention/training settings.
  Local synthetic demo provider is useful for repeatable evaluation, not a real AI.

## 5. OCR choices and what to install

- PyMuPDF/pdfplumber: direct PDF text/table extraction. Confirm acceptable license
  before commercial launch; PyMuPDF is AGPL or commercial licensed.
- Tesseract: install binary and language data through the Linux backend Dockerfile.
  No Windows Tesseract installation required. No API key or cloud billing.
- OCRia-Nano: LlamaIndex documents CPU-based OCR/layout/table parsing through LiteParse
  and ONNX runtime. Model variants and dependencies may change. Pin a verified version,
  review the model license for intended commercial use, agree to downloading weights,
  cache outside repo, then benchmark on the same synthetic pages as Tesseract.
  Vendor benchmarks do not demonstrate our bank statement accuracy.
- Zia: Catalyst Python OCR docs describe PDF support and a 20 MB input size limit;
  check actual plan/region, current SDK, cost and file handling terms before enabling.
  Use compliant supported Catalyst credentials, not an invented ZIA_API_KEY.
  Cloud fallback disabled by default, explicitly enabled for approved tests. Failure
  should route to review, not automatically transfer sensitive text to another provider.

## 6. Environment variable checklist / contract

Codex must first create .gitignore, .dockerignore and .env.example with safe defaults.
The following names are **Heyyikes application conventions**, not necessarily Catalyst
SDK-defined env variables; reconcile exact official SDK expectations at M0. Blank means
not configured, not a literal empty production secret. Never hardcode examples as keys.

| Variable | Synthetic local value | Cloud / owner |
|---|---|---|
| APP_ENV | local | development/staging/production; server |
| DATA_MODE | synthetic | approved cloud mode; server |
| AUTH_MODE | local_test | catalyst; server (dev test identity prohibited in cloud) |
| STORAGE_PROVIDER | local | catalyst; server |
| REPOSITORY_PROVIDER | sqlite | catalyst; server |
| JOB_PROVIDER | local | catalyst verified job adapter; server |
| LOCAL_DATA_DIR | /app/data | local only; volume |
| LOCAL_DB_PATH | /app/data/heyyikes.db | local only |
| NEXT_PUBLIC_API_BASE_URL | http://localhost:8000 | public API origin; frontend only |
| ALLOWED_ORIGINS | http://localhost:3000 | exact trusted origins; server |
| NEXT_PUBLIC_CATALYST_LOGIN_URL | blank | documented public login URL if selected |
| CATALYST_PROJECT_ID | blank | development project ID; server |
| CATALYST_REGION | blank | selected actual region/data center; server |
| CATALYST_PROJECT_DOMAIN | blank | actual project domain; server/public if needed |
| CATALYST_ENVIRONMENT | development | explicit environment; server |
| CATALYST_STRATUS_BUCKET | blank | provisioned private bucket identifier; server |
| CATALYST_JOB_POOL_ID | blank | supported job pool, if needed; server |
| CATALYST_CLIENT_ID | blank | conditional: only if approved local service OAuth requires |
| CATALYST_CLIENT_SECRET | blank | conditional secret; server only |
| CATALYST_REFRESH_TOKEN | blank | conditional secret; server only |
| LLM_PROVIDER | mock | approved configured provider, e.g. openai; server |
| LLM_MODEL | blank | pinned actual supported model; server |
| OPENAI_API_KEY | blank | secret when OpenAI runtime selected |
| SECOND_LLM_PROVIDER | blank | optional configured allowlist identifier |
| SECOND_LLM_MODEL | blank | approved model ID |
| SECOND_LLM_API_KEY | blank | conditional secret, map to SDK variable as documented |
| OCR_PROVIDER | tesseract | verified provider; server |
| OCRIA_ENABLED | false | optional eval flag |
| ZIA_FALLBACK_ENABLED | false | consent + explicit approved cloud use |
| MAX_UPLOAD_MB | 10 | proposed per-file initial limit, tune after evaluation |
| MAX_PDF_PAGES | 50 | proposed limit, tune safely |
| MAX_FILES_PER_BATCH | 5 | proposed bounded batch |
| WORKER_CONCURRENCY | 1 | dev default |
| MAX_AGENT_TOOL_CALLS | 6 | proposed configurable maximum |
| LOG_LEVEL | INFO | structured redacted logging |

Define a strict production configuration validator; mode values/strings above are
proposed and must be kept consistent with implemented code and .env.example. A cloud
mode must fail closed if required credentials, identity or storage are missing. Only
explicit local synthetic mode uses mock auth and storage. Any additional signing/session
secrets or SDK params must derive from the actual verified integration; Codex should
not fabricate them or ask for values it does not need. Use secret mounts/file references
where supported, and avoid dumping env values to terminal output.

Safe start, after Codex creates scaffold:

    Copy-Item .env.example .env
    git check-ignore .env
    docker compose config --quiet

Skip Copy-Item if .env already exists. Keep secret values outside the Git working tree
where practical. Public Next.js vars are embedded in client builds: never put credentials
in NEXT_PUBLIC_*. If changing public API URL, rebuild where needed. For local auth
testing set only a synthetic user identity in controlled local fixtures; never bypass
cloud auth. For cloud deploy configure secrets in intended runtime, not local .env
uploaded into image. Document how to rotate/revoke and inspect config without values.

## 7. Manual approval gates

A. M0 discovery: confirm project, region, selected bank formats, actual Motion Sites
   and Catalyst capabilities, provider choices and technical blockers.
B. Before provisioning: review table definitions, bucket, scopes, AppSail/jobs plan,
   limits, cost and region. Approve only development environment writes.
C. Before live integration: enter credentials personally in intended secret location,
   select test OAuth users, approve runtime LLM/OCR data handling and spending policy.
D. Before deployment: approve test results, staging destination and rollback plan.
E. Before real statements or public access: full security audit, two-user isolation,
   redaction, deletion/export, provider terms and data retention, privacy and relevant
   regulatory review, explicit consent. Start with synthetic records by default.

Do not send API key values or bank PDFs in chat or master prompts.

## Official documentation / verification references (29 December 2026)
- Catalyst CLI install: https://docs.catalyst.zoho.com/en/getting-started/installing-catalyst-cli/
- CLI login: https://docs.catalyst.zoho.com/en/cli/v1/login/login-from-cli/
- Python SDK AppSail: https://docs.catalyst.zoho.com/en/sdk/python/v1/serverless/appsail/implement-sdk-in-appsail/
- AppSail variables: https://docs.catalyst.zoho.com/en/serverless/help/appsail/appsail-configurations/
- Hosted auth: https://docs.catalyst.zoho.com/en/cloud-scale/help/authentication/native-catalyst-authentication/hosted-authentication-type/introduction/
- Social logins: https://docs.catalyst.zoho.com/en/cloud-scale/help/authentication/social-logins/introduction/
- Catalyst OCR: https://docs.catalyst.zoho.com/en/sdk/python/v1/zia-services/ocr/
- OCRia-Nano: https://developers.llamaindex.ai/liteparse/guides/ocria-nano/
- Model weights and license: https://huggingface.co/llamaindex/OCRia-nano
- PyMuPDF license: https://pymupdf.readthedocs.io/en/latest/about.html
- Motion Sites MCP: https://motionsites.co/mcp (verify which server you actually connected)

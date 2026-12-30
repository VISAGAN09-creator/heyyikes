# Heyyikes — Docker initialization and configuration guide
Windows 11 / Docker Desktop • Cloud-first MVP • 29 December 2026

## 1. What Docker does for this project

Docker builds images containing code plus runtime dependencies and runs them as isolated
processes (containers). Compose starts the related containers as a group. It is not a
database, cloud provider, virtual machine replacement, or AI runtime by itself.

| Item | Responsibility |
|---|---|
| Dockerfile | Recipe to build one image and its dependencies |
| Image | Reproducible application/runtime package |
| Container | Running instance of an image |
| Compose | Services, networking, health checks, configuration and volumes |
| Volume | Persistent data outside a container's writable layer |
| Bind mount | Host directory visible inside a container; useful for hot reload |
| .dockerignore | Excludes secrets, uploads, models, cache and irrelevant files from build context |

Local setup: one frontend, one backend, one document worker. Backend/worker may share
one image but have different startup commands. Start with a durable local job queue
backed by SQLite for synthetic dev/test (one worker, safe transaction-based claim,
timeouts and retries). No Redis or extra DB container by default. Use a common named
volume for local synthetic state and private PDF fixtures; run DB migrations once
and make schema initialization safe/idempotent before workers become ready. If SQLite
locking or concurrency becomes a real constraint, document and evaluate alternatives.

                 Browser (Windows)
                    /        \
           localhost:3000   localhost:8000
                  |              |
            Next.js UI     FastAPI API
                                  |
                           durable job records
                                  |
                        Python document worker
                        Tesseract + PDF processing
                                  |
                    named volume: synthetic data

In Catalyst mode, the API and worker use authorized Catalyst adapters instead of local
SQLite/blob storage. Browser requests use a browser-reachable API URL; the Compose
service hostname 'backend' only resolves within the Compose network. In cloud mode
the actual storage and job services are remote, not part of Docker Compose.

## 2. Manual initialization — do this now

Open Docker Desktop; ensure Linux-container engine is running. In PowerShell:

    docker --version
    docker compose version
    docker info
    docker run --rm hello-world

You have already tested Docker successfully, so no reinstall is needed. You can skip
the repeated hello-world check if desired. It may need an internet connection to pull
its image the first time. No Kubernetes or separate Linux distribution needs to be
installed just for this guide.

Verify Git, Node/npm (for Catalyst CLI) and Codex:

    git --version
    node --version
    npm --version
    codex --version
    codex mcp list

Node version must satisfy the selected Next.js/tooling versions; Codex will pin supported
Node and Python versions in images. Python, pip, Tesseract, ONNX and application-specific
dependencies do NOT have to be installed directly on Windows for the containerized app.
Commands from the browser CLI/SDK authentication docs may require host Node/npm.

## 3. Create or reuse your repository

If the Heyyikes repo/folder already exists, use it and skip initialization. Otherwise,
choose a location (D:\Heyyikes is an example):

    New-Item -ItemType Directory -Force D:\Heyyikes
    Set-Location D:\Heyyikes
    git init
    git status

Create a PRIVATE GitHub repository via https://github.com/new (optional for local-only
work, recommended for version control). Add the verified remote URL only if a remote
does not already exist:

    git remote -v
    git remote add origin https://github.com/YOUR_USERNAME/Heyyikes.git

Copy the downloaded AGENTS.md and CODEX_MASTER_PROMPT.md into the repo root, and retain
this guide and ENVIRONMENT_CHECKLIST.md there for reference. The master prompt tells
Codex to create the ignore rules and env template before any credentials are added.
If the repository already has AGENTS.md, have Codex merge the instructions without
overwriting useful project-specific guidance.

    Set-Location D:\Heyyikes
    codex

Inside Codex use /mcp to verify connected Catalyst and Motion Sites tools. Paste the
contents of CODEX_MASTER_PROMPT.md (or instruct Codex to read and execute that file).
Start with milestone M0 and M1. Do not upload any account statements or secrets.

## 4. What Codex must generate

These are configuration requirements, NOT files that already exist in your repository.
The Compose file will become runnable when Codex creates the frontend/backend scaffold,
lockfiles, jobs entry point and health route. Do not run Compose against an empty folder.

    Heyyikes/
      AGENTS.md
      .gitignore
      .env.example
      compose.yaml
      frontend/
        Dockerfile
        .dockerignore
        package.json
        package-lock.json
        app/
      backend/
        Dockerfile
        .dockerignore
        app/
        ... locked Python dependencies ...
      docs/

Development Compose service contract:
- frontend: supported pinned Node LTS, lockfile installs, next dev --hostname 0.0.0.0,
  container port 3000; host bind 127.0.0.1:3000:3000. Env includes only non-secret public
  frontend configuration (NEXT_PUBLIC_API_BASE_URL=http://localhost:8000).
- backend: supported pinned Python base, FastAPI/Uvicorn bind 0.0.0.0:8000; host bind
  127.0.0.1:8000:8000; /healthz (no sensitive data) and readiness check for dependencies.
  Local reload only for development.
- worker: same backend image, separate entrypoint, no published ports. Tesseract and
  required language packs installed in image (English initially; other languages only
  as needed). Provide worker heartbeat, bounded work time and graceful shutdown.
- Use init/reaping, non-root users, minimal base, retries/backoff and healthchecks;
  worker must wait until initialization/migrations complete. If using bind mounts for
  live reload, use a separate node_modules volume rather than replacing container deps
  with Windows-installed deps. Compose service network is private, no Docker socket,
  privilege escalation or unnecessary ports.
- Data volume mounted at /app/data (or documented equivalent) in backend and worker;
  original PDFs in private subdirectory only in synthetic mode. Keep model caches
  separate. Dev identity simulation enabled only in explicitly local synthetic mode.
- Set conservative worker concurrency=1 for your 8–16 GB RAM target; measure CPU/memory
  with docker stats before increasing concurrency or adding OCRia. No GPU setup needed
  for baseline OCR.
- .dockerignore and .gitignore must exclude .env*, credentials, private data, PDFs,
  database files, model weights, logs and build caches; allow explicit example files
  and approved fictional fixtures only. Production images must use build/runtime
  stages with no dev tools, secrets or real documents.

Illustrative Compose structure (Codex must adapt paths, health checks and commands to
actual implementation; this is NOT a complete drop-in file):

```yaml
services:
  frontend:
    build: ./frontend
    ports: ["127.0.0.1:3000:3000"]
    environment:
      NEXT_PUBLIC_API_BASE_URL: http://localhost:8000
    depends_on:
      backend:
        condition: service_healthy
  backend:
    build: ./backend
    ports: ["127.0.0.1:8000:8000"]
    env_file: .env
    volumes:
      - synthetic-data:/app/data
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
      interval: 10s
      timeout: 3s
      retries: 6
  worker:
    build: ./backend
    command: ["python", "-m", "app.jobs.worker"]
    env_file: .env
    volumes:
      - synthetic-data:/app/data
    depends_on:
      backend:
        condition: service_healthy
volumes:
  synthetic-data:
```

The actual backend Dockerfile must supply a default start command, worker module and
permissions to write its mounted volume. The frontend Dockerfile must supply a default
start command and install lockfile dependencies. In development, the actual worker
depends on readiness/schema initialization, not merely API liveness. Do not pass
every backend secret to the frontend; use a service-specific minimal environment
and secret mount where practical. Restrict actual worker credentials by need.

## 5. First run after Codex generates the scaffold

From repo root in PowerShell:

    Copy-Item .env.example .env
    git check-ignore .env
    docker compose config --quiet
    docker compose up --build -d
    docker compose ps
    docker compose logs --tail=100 backend worker

Do not overwrite an existing .env; skip Copy-Item when it already exists. Start with
the synthetic local configuration. No cloud model key or Catalyst production data is
needed for this first smoke test. If git check-ignore doesn't identify .env, fix the
ignore rules BEFORE entering any key. Avoid outputting full 'docker compose config'
or 'docker inspect' with populated secrets in screen recordings or Codex output.

Open:
- http://localhost:3000 — frontend
- http://localhost:8000/healthz — backend health check
- http://localhost:8000/docs — FastAPI docs locally, if enabled for development only

Verify tests (actual scripts must be created and documented by Codex):

    docker compose exec backend python -m pytest -q
    docker compose exec frontend npm run lint
    docker compose exec frontend npm run typecheck
    docker compose exec frontend npm run build
    docker compose exec backend tesseract --version

Execute the documented Playwright E2E command for synthetic uploads, corrections and
chat. Do not equate a successful hello-world or container launch with passing app tests.

## 6. Commands you'll use regularly

| Command | When |
|---|---|
| docker compose up -d | Start existing services in background |
| docker compose up --build -d | Rebuild and start after dependency/image changes |
| docker compose ps | See service status |
| docker compose logs -f backend worker | Follow service logs (Ctrl+C stops following) |
| docker compose logs --tail=100 frontend | Inspect recent UI logs |
| docker compose exec backend python -m pytest -q | Backend tests |
| docker compose exec backend tesseract --list-langs | Confirm OCR language data |
| docker stats | Inspect memory/CPU |
| docker compose restart worker | Restart worker; verify retry/idempotence |
| docker compose down | Stop and remove containers/network; retain named volumes |
| docker compose down -v | DESTRUCTIVE to volumes; only when deliberately resetting synthetic data with approval |

Container rebuilds do not automatically migrate data. Use explicit idempotent migrations,
versioned schema updates and backup/restore where meaningful. Never run system-wide
prune or delete volumes as a casual troubleshooting step.

## 7. Common issues

- Docker API pipe missing: Docker Desktop Linux engine is not running or wrong context.
  Open Desktop and wait; run docker context ls and docker info. Don't blindly switch
  context or reset Docker. If WSL-related, use wsl --status and wsl -l -v; restarting
  WSL stops running distributions, so save work first.
- Ports busy: check PowerShell Get-NetTCPConnection -LocalPort 3000,8000 or netstat -ano.
  Change host mapping and UI API base consistently; don't kill unrelated processes.
- Build package error: inspect image logs and locked runtime compatibility; don't disable
  TLS verification, install untrusted scripts or switch dependencies without explanation.
- Out of memory: reduce OCR worker concurrency, image DPI/page limits and browser
  workloads; inspect docker stats and adjust Docker/WSL resource allocation cautiously.
- Browser can't reach backend: localhost is the browser's host, backend is internal
  Compose DNS; confirm host port, loopback bind, allowed CORS origin and API base.
- Container has no auth: dev mode and Catalyst-backed mode are separate. Do not copy
  CLI OAuth tokens into images; follow supported SDK authentication instructions.
- Data disappears: confirm volume and DB path, avoid down -v; distinguish bind mount
  from named volume. Docker is not an encrypted data vault.

## 8. Catalyst deployment is separate

A local Compose stack is NOT a cloud deployment. Catalyst AppSail documents support
for managed runtimes and custom OCI images. Inspect your project's region, plan, registry
options, supported runtimes, memory/disk and request limits before selecting deployment.
Next.js static export can fit Web Client Hosting only if all required routes and auth
work without server-only Next.js functionality. Otherwise use AppSail's supported Node
or OCI runtime for frontend; do not add Vercel.

Production API uses Catalyst-supported service identity, runtime configuration and
platform-assigned port; no dev-only auth, local synthetic adapters or persistent
in-container disk assumption. Use Catalyst Data Store and private Stratus objects.
The documented AppSail request ceiling is 30 seconds; return job ID quickly and process
imports asynchronously. Job functions have their own runtime/dependency/resource limits
(documented max 15 minutes); test whether the intended OCR binary/model can actually
run there. If not, propose a supported worker/job arrangement with the same durable job
state and ask approval, rather than using untracked FastAPI background threads.

Deploy only after user approves exact project/environment, costs, region and architecture.
Test staging with synthetic data, verify authentication redirects/tenant isolation,
review logs and rollback plan. Do not upload real bank PDFs or enable public signup until
security signoff and consent are complete.

## References (official documentation, consulted 29 December 2026)
- Docker Compose up: https://docs.docker.com/reference/cli/docker/compose/up/
- Docker Compose secrets: https://docs.docker.com/compose/how-tos/use-secrets/
- AppSail runtimes: https://docs.catalyst.zoho.com/en/serverless/help/appsail/introduction/
- AppSail limits: https://docs.catalyst.zoho.com/en/faq/serverless/appsail-resource-limits/
- Job functions: https://docs.catalyst.zoho.com/en/serverless/help/functions/job-functions/
- Next.js static export: https://nextjs.org/docs/app/guides/static-exports
- Codex repository instructions: https://developers.openai.com/cookbook/examples/codex/codex_prompting_guide

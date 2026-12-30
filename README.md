# Heyyikes

The local M2 workspace shows the signed-in fixture user's cash movement, source entries and private synthetic statement. Start Docker Desktop with Linux containers, then run from this directory:

```powershell
docker compose config --quiet
docker compose up --build -d --wait
docker compose ps
```

Open [the workspace](http://localhost:3000). Run the following command in your own terminal and paste its output into the page's **Local session token** field. Use `fixture-iris` for the other fictional user. Each token lasts 15 minutes and Sign out revokes it. Keep it out of chat and logs. Refreshing the page clears the browser's copy.

```powershell
docker compose exec backend python -m app.auth fixture-fern
```

Compose supplies the synthetic defaults in [.env.example](.env.example). The browser uses localhost and services use Compose DNS internally. SQLite and original PDFs persist in the private named volume. See [the API contract](http://localhost:8000/docs) for the protected record, export and download routes.

```powershell
docker compose exec backend python -m pytest -q
docker compose exec backend ruff check --no-cache app tests
docker compose exec worker tesseract --list-langs
docker compose exec frontend npm run lint
docker compose exec frontend npm run typecheck
docker compose run --rm --no-deps frontend npm run build
cd frontend
npm ci
npx playwright install chromium --only-shell
npm run smoke
cd ..
docker compose down
```

The browser test issues its own temporary sessions through the Docker CLI. A separate build container keeps the running development server's cache independent. See [milestone evidence](docs/PROGRESS.md), [architecture](docs/ARCHITECTURE.md) and [live M2 prerequisites](docs/M2_CATALYST.md). The earlier standalone prototype is described below.

# Northstar — personal finance dashboard

A local, Monarch-inspired dashboard for exploring account balances, transactions, cash flow, and a monthly spending plan. The “How your money is tracked” section explains the data flow, links evidence, and lets you add transactions to watch the calculations change.

## Open it

Open `index.html` in a browser. No build step or dependencies are needed.

## What it tracks

The dashboard uses fictional sample accounts and transactions stored in `app.js`. Added transactions persist in browser local storage. Cash flow sums income and expenses while excluding transfers and hidden items; net worth sums account assets and liabilities. Adding a transaction does not update an account balance because synced balances are separate provider data. Nothing is uploaded or connected to a bank.

## How Monarch tracks money

Monarch's published help pages say it receives account balances and transaction history through data providers such as Plaid, Mastercard Connect (Finicity), and MX. OAuth-capable institutions send the customer to their bank to authenticate; Monarch says it does not receive bank login credentials. It categorizes transactions, uses them for cash-flow reports and monthly budgets, and combines asset and debt balances for net worth. The dashboard here reproduces the visible concepts with local sample data; it does not reproduce Monarch's private implementation or connect to financial institutions.

## Evidence

- [Understanding Data Providers and Connections](https://help.monarch.com/hc/en-us/articles/33707613533972-Understanding-Data-Providers-and-Connections) — providers, data retrieved, authentication approaches, and sync caveats.
- [Creating Your Budget in Monarch](https://help.monarch.com/hc/en-us/articles/360048883631-Creating-Your-Budget-in-Monarch) — cash-flow budgeting and transaction categorization.
- [Cash Flow](https://help.monarch.com/hc/en-us/articles/20504904768020-Cash-Flow) — income, spending, savings rate, categories, and reports.
- [Privacy and Security](https://help.monarch.com/hc/en-us/articles/360048393572-Privacy-and-Security) — provider partners, data protection, and no money movement.
- [Transfers and Credit Card Payments](https://help.monarch.com/hc/en-us/articles/360048393292-Transfers-and-Credit-Card-Payments) — transfers do not count as spending.
- [Transaction Rules](https://help.monarch.com/hc/en-us/articles/360048393372-Transaction-Rules) — ordered user rules for renaming and recategorization.
- [Editing Transactions](https://help.monarch.com/hc/en-us/articles/360048393532-Editing-Transactions) — matching pending and posted activity.

The exact Monarch categorization model, sync scheduling, matching thresholds, and backend architecture are not publicly established by these sources. No REA server was available in this session, and a public marketing site cannot expose those private server internals.

"use client";
import {useCallback, useEffect, useState, type FormEvent} from "react";
import {
  type AnomalyItem,
  type CategoryBreakdown,
  type Conversation,
  type CurrencySummary,
  type ForecastCurrency,
  type MerchantBreakdown,
  type MonthlyTrend,
  type Opportunity,
  type RecurringItem,
  type TransferCandidate,
} from "../lib/api";
import {isOverview, rupees} from "../lib/overview";
import {AnalyticsPanel, InsightsPanel, SimulatorPanel} from "./analytics";
import Imports, {type Statement} from "./imports";
import {ChatPanel, SettingsPanel, TransactionsPanel} from "./workspace_extras";

const base = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

function api(path: string, token: string, options: RequestInit = {}) {
  return fetch(base + "/api/v1/" + path, {
    ...options,
    headers: {...(options.headers ?? {}), Authorization: "Bearer " + token},
    cache: "no-store",
  });
}

class SessionDenied extends Error {}

async function read(path: string, token: string, signal?: AbortSignal) {
  const response = await api(path, token, {signal});
  if (response.status === 401) throw new SessionDenied();
  if (!response.ok) throw new Error();
  return response;
}

async function loadWorkspace(token: string, signal: AbortSignal) {
  const paths = [
    "me",
    "overview",
    "statements",
    "analytics/overview",
    "analytics/categories",
    "analytics/merchants",
    "analytics/monthly",
    "analytics/recurring",
    "analytics/anomalies",
    "analytics/forecast",
    "insights",
    "agent/conversations",
  ];
  const responses = await Promise.all(paths.map((p) => read(p, token, signal)));
  const [
    profile,
    overview,
    statements,
    cashflow,
    categories,
    merchants,
    monthly,
    recurring,
    anomalies,
    forecast,
    insights,
    conversations,
  ] = await Promise.all(responses.map((r) => r.json()));

  if (
    !Number.isSafeInteger(profile?.expires_at) ||
    !isOverview(overview) ||
    !Array.isArray(statements) ||
    !statements.every((s) => s && typeof s.id === "string" && typeof s.status === "string")
  ) {
    throw new Error();
  }

  return {
    ...overview,
    subject: String(profile.subject ?? ""),
    expires: Number(profile.expires_at),
    statements: statements as Statement[],
    summaries: (cashflow?.currencies ?? {}) as Record<string, CurrencySummary>,
    categories: (categories ?? {}) as Record<string, CategoryBreakdown[]>,
    merchants: (merchants ?? {}) as Record<string, MerchantBreakdown[]>,
    monthly: (monthly ?? {}) as Record<string, MonthlyTrend[]>,
    recurring: (recurring?.recurring ?? []) as RecurringItem[],
    anomalies: (anomalies?.anomalies ?? []) as AnomalyItem[],
    insufficientAnomalies: (anomalies?.insufficient_history ?? []) as {
      currency: string;
      category: string;
      observed_count: number;
      required_count: number;
    }[],
    forecast: (forecast ?? {}) as Record<string, ForecastCurrency>,
    opportunities: (insights?.opportunities ?? []) as Opportunity[],
    transfers: (insights?.transfer_candidates ?? []) as TransferCandidate[],
    conversations: (conversations ?? []) as Conversation[],
  };
}

export default function Page() {
  const [session, setSession] = useState("");
  const [notice, setNotice] = useState("");

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const token = String(new FormData(event.currentTarget).get("session") ?? "").trim();
    setNotice("");
    setSession(token);
  }

  const leave = useCallback((message: string) => {
    setSession("");
    setNotice(message);
  }, []);

  return session ? (
    <Workspace token={session} onLeave={leave} />
  ) : (
    <main>
      <p>Personal Financial Intelligence · Synthetic local demo</p>
      <h1>&ldquo;Really, I spent THAT much?&rdquo;</h1>
      <p className="mb-4">
        Upload synthetic bank statement PDFs, verify extractions against original pages,
        and explore exact-arithmetic analytics, recurring obligations, and what-if scenarios.
      </p>
      <form onSubmit={signIn} className="card max-w-md">
        <label htmlFor="session">Local session token</label>
        <input
          className="block w-full border p-2 my-2"
          id="session"
          name="session"
          type="password"
          required
          autoComplete="off"
        />
        <button type="submit">Open workspace</button>
      </form>
      {notice && <p role="alert" className="mt-3">{notice}</p>}
      <p className="mt-4 text-sm">Get a 15-minute synthetic token from your local Docker console:</p>
      <code className="break-words text-sm">docker compose exec backend python -m app.auth fixture-fern</code>
    </main>
  );
}

type Tab = "overview" | "statements" | "transactions" | "analytics" | "insights" | "simulator" | "chat" | "settings";

function Workspace({token, onLeave}: {token: string; onLeave: (message: string) => void}) {
  const [result, setResult] = useState<Awaited<ReturnType<typeof loadWorkspace>> | "error" | null>(null);
  const [downloadError, setDownloadError] = useState(false);
  const [sources, setSources] = useState<{id: string; rows: {statement_id: string; page: number; line: number}[]} | null>(null);
  const [attempt, retry] = useState(0);
  const [tab, setTab] = useState<Tab>("overview");

  const refresh = useCallback(() => retry((n) => n + 1), []);

  async function call(path: string, options?: RequestInit) {
    const response = await api(path, token, options);
    if (response.status === 401) onLeave("Your session is invalid or expired.");
    return response;
  }

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    loadWorkspace(token, controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        timer = setTimeout(() => onLeave("Your session has expired."), Math.max(0, data.expires * 1000 - Date.now()));
        setResult(data);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (error instanceof SessionDenied) onLeave("Your session is invalid or expired.");
        else setResult("error");
      });
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [attempt, token, onLeave]);

  async function download(id: string) {
    try {
      setDownloadError(false);
      const response = await read("statements/" + encodeURIComponent(id) + "/document", token);
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = "synthetic-statement.pdf";
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      if (error instanceof SessionDenied) onLeave("Your session is invalid or expired.");
      else setDownloadError(true);
    }
  }

  async function signOut() {
    try {
      const response = await api("session", token, {method: "DELETE"});
      if (!response.ok && response.status !== 401) throw new Error();
      onLeave("Signed out.");
    } catch {
      onLeave("Workspace closed. Server sign-out could not be verified.");
    }
  }

  async function showSources(id: string) {
    try {
      const response = await call("transactions/" + encodeURIComponent(id) + "/sources");
      if (!response.ok) throw new Error();
      const rows = await response.json();
      if (
        !Array.isArray(rows) ||
        !rows.every((r) => typeof r.statement_id === "string" && Number.isInteger(r.page) && Number.isInteger(r.line))
      ) {
        throw new Error();
      }
      setSources({id, rows});
    } catch {
      setDownloadError(true);
    }
  }

  const tabs: [Tab, string][] = [
    ["overview", "Overview"],
    ["statements", "Statements"],
    ["transactions", "Transactions"],
    ["analytics", "Analytics"],
    ["insights", "Insights"],
    ["simulator", "Simulator"],
    ["chat", "Chat"],
    ["settings", "Settings"],
  ];

  const showOverview = tab === "overview";
  const showStatements = tab === "overview" || tab === "statements";

  return (
    <main id="overview">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p>Synthetic workspace · December 2026</p>
        <button onClick={signOut}>Sign out</button>
      </div>
      <h1>Cash movement</h1>

      <div role="tablist" aria-label="Workspace sections" className="flex flex-wrap gap-3 mb-4 text-sm">
        {tabs.map(([id, label]) => (
          <button
            key={id}
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={tab === id ? "font-bold" : ""}
          >
            {label}
          </button>
        ))}
      </div>

      {result === null ? (
        <p role="status">Loading fixture records…</p>
      ) : result === "error" ? (
        <p role="alert">
          Fixture records unavailable.{" "}
          <button
            onClick={() => {
              setResult(null);
              retry(attempt + 1);
            }}
          >
            Retry
          </button>
        </p>
      ) : (
        <>
          {showOverview && (
            <>
              <section className="summary" aria-label="Period total">
                <p>Net movement</p>
                <p className="amount">{rupees(result.net_minor)}</p>
                <p>Credits less debits across {result.entries.length} fictional entries.</p>
              </section>
              <section id="evidence">
                <h2>Source entries</h2>
                <ul>
                  {result.entries.map((row) => (
                    <li key={row.id}>
                      <div>
                        {row.label}
                        <small>{row.reference ?? row.id}</small>
                        {row.reference && <button onClick={() => showSources(row.id)}>Show sources</button>}
                        {sources?.id === row.id &&
                          sources.rows.map((s) => (
                            <p key={s.statement_id}>
                              <button onClick={() => download(s.statement_id)}>
                                PDF {s.statement_id.slice(0, 8)} · page {s.page}, line {s.line}
                              </button>
                            </p>
                          ))}
                      </div>
                      <span className="tabular-nums">{rupees(row.minor)}</span>
                    </li>
                  ))}
                </ul>
              </section>
              {result.statements
                .filter((s) => s.status === "fixture")
                .map((s) => (
                  <button key={s.id} className="mt-4" onClick={() => download(s.id)}>
                    Download synthetic statement
                  </button>
                ))}
            </>
          )}

          {showStatements && (
            <Imports statements={result.statements} refresh={refresh} call={call} download={download} />
          )}

          {tab === "analytics" && (
            <AnalyticsPanel
              summaries={result.summaries}
              categories={result.categories}
              merchants={result.merchants}
              monthly={result.monthly}
              recurring={result.recurring}
              anomalies={result.anomalies}
              insufficientAnomalies={result.insufficientAnomalies}
              forecast={result.forecast}
            />
          )}

          {tab === "insights" && (
            <InsightsPanel
              opportunities={result.opportunities}
              transfers={result.transfers}
              call={call}
              refresh={refresh}
            />
          )}

          {tab === "simulator" && <SimulatorPanel call={call} currencies={Object.keys(result.summaries)} />}

          {tab === "transactions" && <TransactionsPanel entries={result.entries} call={call} refresh={refresh} />}

          {tab === "chat" && <ChatPanel conversations={result.conversations} call={call} refresh={refresh} />}

          {tab === "settings" && <SettingsPanel subject={result.subject} expires={result.expires} call={call} />}

          {downloadError && <p role="alert">The original is unavailable. Try the download again.</p>}
        </>
      )}
    </main>
  );
}

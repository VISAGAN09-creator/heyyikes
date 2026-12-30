"use client";
import {useState, type FormEvent} from "react";
import {
  formatMoney,
  type AnomalyItem,
  type CategoryBreakdown,
  type CurrencySummary,
  type ForecastCurrency,
  type MerchantBreakdown,
  type MonthlyTrend,
  type Opportunity,
  type RecurringItem,
  type ScenarioResult,
  type TransferCandidate,
} from "../lib/api";

type CallFn = (path: string, options?: RequestInit) => Promise<Response>;

export function AnalyticsPanel({
  summaries,
  categories,
  merchants,
  monthly,
  recurring,
  anomalies,
  insufficientAnomalies,
  forecast,
}: {
  summaries: Record<string, CurrencySummary>;
  categories: Record<string, CategoryBreakdown[]>;
  merchants: Record<string, MerchantBreakdown[]>;
  monthly: Record<string, MonthlyTrend[]>;
  recurring: RecurringItem[];
  anomalies: AnomalyItem[];
  insufficientAnomalies: {currency: string; category: string; observed_count: number; required_count: number}[];
  forecast: Record<string, ForecastCurrency>;
}) {
  const currencies = Object.keys(summaries);
  if (currencies.length === 0) {
    return <section className="card mt-6" aria-label="Analytics"><h2>Analytics</h2><p>No classified transactions yet.</p></section>;
  }

  return (
    <section className="mt-6 space-y-6" aria-label="Analytics">
      <h2>Cashflow &amp; spending by currency</h2>
      <div className="grid gap-4 md:grid-cols-2">
        {currencies.map((curr) => {
          const s = summaries[curr];
          return (
            <article key={curr} className="card">
              <div className="flex items-baseline justify-between">
                <h3><strong>{curr}</strong></h3>
                <span className="pill">{s.coverage.transaction_count} transactions</span>
              </div>
              <dl className="grid grid-cols-2 gap-2 mt-3 text-sm tabular-nums">
                <div><dt>Income</dt><dd className="font-semibold">{formatMoney(s.income_minor, curr)}</dd></div>
                <div><dt>Expenses</dt><dd className="font-semibold">{formatMoney(s.expense_minor, curr)}</dd></div>
                <div><dt>Gross inflow</dt><dd>{formatMoney(s.gross_inflow_minor, curr)}</dd></div>
                <div><dt>Gross outflow</dt><dd>{formatMoney(s.gross_outflow_minor, curr)}</dd></div>
                <div><dt>Transfers</dt><dd>{formatMoney(s.transfer_volume_minor, curr)}</dd></div>
                <div><dt>Uncertain / cash</dt><dd>{formatMoney(s.uncertain_minor, curr)}</dd></div>
              </dl>
              <small className="mt-2">
                Coverage: {s.coverage.start_date ?? "undated"} to {s.coverage.end_date ?? "undated"} · {s.coverage.undated_count} undated
              </small>
            </article>
          );
        })}
      </div>

      {currencies.map((curr) => {
        const cats = categories[curr] ?? [];
        const maxCat = Math.max(1, ...cats.map((c) => Number(c.expense_minor)));
        const merch = merchants[curr] ?? [];
        const trends = monthly[curr] ?? [];
        return (
          <div key={curr} className="grid gap-4 md:grid-cols-2">
            <article className="card">
              <h3><strong>Category spending ({curr})</strong></h3>
              {cats.length === 0 ? <p className="text-sm mt-2">No classified expenses.</p> : (
                <ul className="mt-2" aria-label={`Category chart ${curr}`}>
                  {cats.map((c) => {
                    const pct = Math.max(4, Math.round((Number(c.expense_minor) / maxCat) * 100));
                    return (
                      <li key={c.category} className="block py-2">
                        <div className="flex justify-between text-sm">
                          <span>{c.category} ({c.transaction_count})</span>
                          <span className="tabular-nums font-medium">{formatMoney(c.expense_minor, curr)}</span>
                        </div>
                        <div className="w-full bg-[#e6ece7] h-2 rounded mt-1" role="img" aria-label={`${c.category} ${formatMoney(c.expense_minor, curr)}`}>
                          <div className="bg-[#183e33] h-2 rounded" style={{width: `${pct}%`}} />
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </article>

            <article className="card">
              <h3><strong>Top merchants ({curr})</strong></h3>
              {merch.length === 0 ? <p className="text-sm mt-2">No merchant expenses.</p> : (
                <ul className="mt-2">
                  {merch.slice(0, 6).map((m) => (
                    <li key={m.merchant}>
                      <span>{m.merchant} <small>{m.transaction_count} txn</small></span>
                      <span className="tabular-nums">{formatMoney(m.expense_minor, curr)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </article>

            <article className="card md:col-span-2">
              <h3><strong>Monthly trends ({curr})</strong></h3>
              {trends.length === 0 ? <p className="text-sm mt-2">No dated monthly rows.</p> : (
                <div className="overflow-x-auto mt-2">
                  <table className="w-full text-sm text-left tabular-nums">
                    <thead><tr className="border-b border-[#c9cdc4]">
                      <th className="py-1">Month</th><th>Income</th><th>Expense</th><th>Net cashflow</th><th>Rows</th>
                    </tr></thead>
                    <tbody>
                      {trends.map((t) => (
                        <tr key={t.month} className="border-b border-[#e6ece7]">
                          <td className="py-1">{t.month}</td>
                          <td>{formatMoney(t.income_minor, curr)}</td>
                          <td>{formatMoney(t.expense_minor, curr)}</td>
                          <td>{formatMoney(t.net_cashflow_minor, curr)}</td>
                          <td>{t.transaction_count}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </article>
          </div>
        );
      })}

      <div className="grid gap-4 md:grid-cols-2">
        <article className="card">
          <h3><strong>Recurring obligations &amp; subscriptions</strong></h3>
          {recurring.length === 0 ? <p className="text-sm mt-2">No recurring patterns detected yet.</p> : (
            <ul className="mt-2">
              {recurring.map((r, i) => (
                <li key={i}>
                  <div>
                    <strong>{r.merchant}</strong>
                    <small>{r.recurrence_type} · {r.cadence} · {r.confidence} confidence · {r.note}</small>
                  </div>
                  <span className="tabular-nums">{formatMoney(r.typical_amount_minor, r.currency)}</span>
                </li>
              ))}
            </ul>
          )}
        </article>

        <article className="card">
          <h3><strong>Anomalies &amp; forecast</strong></h3>
          {anomalies.length > 0 ? (
            <ul className="mt-2">
              {anomalies.map((a) => (
                <li key={a.transaction_id}>
                  <div>
                    <strong>{a.merchant}</strong> ({a.category})
                    <small>{a.basis}. {a.caveat}</small>
                  </div>
                  <span className="tabular-nums">{formatMoney(a.amount_minor, a.currency)}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm mt-2">
              No anomalies flagged{insufficientAnomalies.length > 0 ? ` (${insufficientAnomalies.length} categories have insufficient history)` : ""}.
            </p>
          )}
          <div className="mt-4 pt-3 border-t border-[#c9cdc4]">
            {Object.values(forecast).map((f) => (
              <div key={f.currency} className="text-sm mt-2">
                <strong>{f.currency} Forecast:</strong>{" "}
                {f.status === "insufficient_coverage"
                  ? `${f.caveat} (${f.months_observed}/${f.required_months ?? 2} months observed).`
                  : `Projected net ${formatMoney(f.projected_monthly_net_minor ?? "0", f.currency)}/mo (${f.caveat})`}
              </div>
            ))}
          </div>
        </article>
      </div>
    </section>
  );
}

export function InsightsPanel({
  opportunities,
  transfers,
  call,
  refresh,
}: {
  opportunities: Opportunity[];
  transfers: TransferCandidate[];
  call: CallFn;
  refresh: () => void;
}) {
  const [status, setStatus] = useState("");

  async function decideTransfer(t: TransferCandidate, decision: "confirmed" | "rejected") {
    setStatus("");
    const res = await call("transfers/confirm", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({debit_tx_id: t.debit_tx_id, credit_tx_id: t.credit_tx_id, status: decision}),
    });
    if (!res.ok) {
      setStatus("Could not update transfer decision.");
      return;
    }
    setStatus(`Transfer ${decision}.`);
    refresh();
  }

  return (
    <section className="card mt-6" aria-label="Insights">
      <h2>Insights &amp; transfer matching</h2>
      {status && <p role="status" className="text-sm mt-1">{status}</p>}
      <h3 className="mt-3"><strong>Observed discretionary opportunities</strong></h3>
      {opportunities.length === 0 ? <p className="text-sm mt-1">No discretionary spending opportunities surfaced yet.</p> : (
        <ul>
          {opportunities.map((o, i) => (
            <li key={i}>
              <div>{o.category} <small>{o.description}</small></div>
              <span className="tabular-nums">{formatMoney(o.monthly_average_minor, o.currency)}/mo</span>
            </li>
          ))}
        </ul>
      )}
      <h3 className="mt-4"><strong>Internal transfer candidates</strong></h3>
      {transfers.length === 0 ? <p className="text-sm mt-1">No cross-account transfer candidates detected.</p> : (
        <ul>
          {transfers.map((t) => (
            <li key={`${t.debit_tx_id}-${t.credit_tx_id}`}>
              <div>
                {formatMoney(t.amount_minor, t.currency)} ({t.debit_date} → {t.credit_date})
                <small>{t.status} · {t.reason}</small>
              </div>
              {t.status === "pending_confirmation" && (
                <div className="flex gap-3">
                  <button type="button" onClick={() => void decideTransfer(t, "confirmed")}>Confirm</button>
                  <button type="button" onClick={() => void decideTransfer(t, "rejected")}>Reject</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function SimulatorPanel({call, currencies}: {call: CallFn; currencies: string[]}) {
  const [result, setResult] = useState<ScenarioResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setResult(null);
    const data = new FormData(event.currentTarget);
    const category = String(data.get("category") ?? "").trim() || null;
    const pct = String(data.get("reduction_pct") ?? "").trim();
    const horizon = Number(data.get("horizon_months") ?? 12);
    const currency = String(data.get("currency") ?? "INR");
    try {
      const res = await call("scenarios/simulate", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({currency, category, reduction_pct: pct, horizon_months: horizon}),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        setError(err.detail ?? "Simulation failed for the selected baseline.");
        return;
      }
      setResult(await res.json());
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card mt-6" aria-label="What-if simulator">
      <h2>What-if scenario simulator</h2>
      <form onSubmit={submit} className="grid gap-3 md:grid-cols-4 mt-3">
        <label className="text-sm">Currency
          <select name="currency" className="block w-full border p-1.5 mt-1" defaultValue={currencies[0] ?? "INR"}>
            {(currencies.length > 0 ? currencies : ["INR"]).map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </label>
        <label className="text-sm">Category (optional)
          <input name="category" placeholder="e.g. dining" className="block w-full border p-1.5 mt-1" />
        </label>
        <label className="text-sm">Reduction %
          <input name="reduction_pct" type="number" min="0" max="100" defaultValue="25" required className="block w-full border p-1.5 mt-1" />
        </label>
        <label className="text-sm">Horizon (months)
          <input name="horizon_months" type="number" min="1" max="120" defaultValue="12" required className="block w-full border p-1.5 mt-1" />
        </label>
        <div className="md:col-span-4">
          <button type="submit" disabled={busy}>Run simulation</button>
        </div>
      </form>
      {error && <p role="alert" className="text-sm mt-2">{error}</p>}
      {result && (
        <div className="mt-4 pt-3 border-t border-[#c9cdc4] text-sm space-y-1">
          <p>
            <strong>Monthly savings:</strong>{" "}
            <span className="tabular-nums">{formatMoney(result.monthly_savings_minor, result.currency)}</span> ·{" "}
            <strong>Annualized:</strong>{" "}
            <span className="tabular-nums">{formatMoney(result.annual_savings_minor, result.currency)}</span> ·{" "}
            <strong>{result.horizon_months}-mo total:</strong>{" "}
            <span className="tabular-nums">{formatMoney(result.horizon_savings_minor, result.currency)}</span>
          </p>
          <p>
            Baseline {formatMoney(result.baseline_monthly_minor, result.currency)}/mo → Projected{" "}
            {formatMoney(result.projected_monthly_spend_minor, result.currency)}/mo ({result.evidence_ids.length} evidence rows).
          </p>
          <small>{result.caveat}</small>
        </div>
      )}
    </section>
  );
}

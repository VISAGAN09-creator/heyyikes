export type CurrencySummary = {
  currency: string;
  gross_inflow_minor: string;
  gross_outflow_minor: string;
  net_cashflow_minor: string;
  income_minor: string;
  expense_minor: string;
  net_savings_minor: string;
  transfer_volume_minor: string;
  refund_minor: string;
  uncertain_minor: string;
  coverage: {
    start_date: string | null;
    end_date: string | null;
    transaction_count: number;
    dated_count: number;
    undated_count: number;
    accounts: string[];
  };
  evidence_ids: string[];
};

export type CategoryBreakdown = {
  category: string;
  currency: string;
  expense_minor: string;
  transaction_count: number;
  evidence_ids: string[];
};

export type MerchantBreakdown = {
  merchant: string;
  currency: string;
  expense_minor: string;
  transaction_count: number;
  evidence_ids: string[];
};

export type MonthlyTrend = {
  month: string;
  currency: string;
  gross_inflow_minor: string;
  gross_outflow_minor: string;
  net_cashflow_minor: string;
  income_minor: string;
  expense_minor: string;
  transaction_count: number;
  evidence_ids: string[];
};

export type RecurringItem = {
  merchant: string;
  category: string;
  direction: string;
  recurrence_type: string;
  cadence: string;
  currency: string;
  typical_amount_minor: string;
  occurrences: number;
  confidence: string;
  last_date: string;
  evidence_ids: string[];
  note: string;
};

export type AnomalyItem = {
  transaction_id: string;
  date: string;
  merchant: string;
  category: string;
  currency: string;
  amount_minor: string;
  baseline_median_minor: string;
  threshold_minor: string;
  basis: string;
  caveat: string;
};

export type ForecastCurrency = {
  currency: string;
  status: string;
  months_observed: number;
  required_months?: number;
  horizon_months: number;
  baseline_monthly_income_minor?: string;
  baseline_monthly_expense_minor?: string;
  projected_monthly_net_minor?: string;
  projected_horizon_net_minor?: string;
  range_low_monthly_net_minor?: string;
  range_high_monthly_net_minor?: string;
  assumptions?: string[];
  caveat: string;
};

export type TransferCandidate = {
  debit_tx_id: string;
  credit_tx_id: string;
  debit_account_id: string;
  credit_account_id: string;
  amount_minor: string | number;
  currency: string;
  debit_date: string;
  credit_date: string;
  confidence: string;
  reason: string;
  status: string;
};

export type Opportunity = {
  currency: string;
  category: string;
  type: string;
  observed_total_minor: string;
  monthly_average_minor: string;
  evidence_ids: string[];
  description: string;
};

export type ScenarioResult = {
  currency: string;
  horizon_months: number;
  baseline_months_observed: number;
  baseline_total_minor: string;
  baseline_monthly_minor: string;
  monthly_savings_minor: string;
  annual_savings_minor: string;
  horizon_savings_minor: string;
  projected_monthly_spend_minor: string;
  assumptions: string[];
  evidence_ids: string[];
  caveat: string;
};

export type Conversation = { id: string; title: string };
export type Account = { id: string; currency: string };

export function formatMoney(minorText: string | number, currency = "INR"): string {
  const raw = String(minorText);
  const negative = raw.startsWith("-");
  const digits = (negative ? raw.slice(1) : raw).padStart(3, "0");
  const whole = digits.slice(0, -2);
  const fraction = digits.slice(-2);
  const grouped = currency === "INR"
    ? whole.replace(/\B(?=(\d{2})+(?!\d)(?=\d{3}))|(?<=\d)(?=\d{3}$)/g, ",")
    : whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const symbol = currency === "INR" ? "₹" : currency === "USD" ? "$" : `${currency} `;
  return `${negative ? "-" : ""}${symbol}${grouped}.${fraction}`;
}

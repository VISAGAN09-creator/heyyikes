"""Pure, framework-independent financial intelligence engine."""
from .analytics import (
    compute_balance_history,
    compute_cashflow_summary,
    compute_category_breakdown,
    compute_merchant_breakdown,
    compute_monthly_trends,
)
from .intelligence import (
    detect_anomalies,
    detect_recurring,
    find_savings_opportunities,
    forecast_cashflow,
    simulate_scenario,
)
from .normalize import normalize_transaction, normalize_transactions
from .transfers import detect_refund_candidates, detect_transfer_candidates
from .types import (
    Coverage,
    LedgerRow,
    NormalizedTransaction,
    TransferCandidate,
    UserOverride,
)

__all__ = [
    "Coverage",
    "LedgerRow",
    "NormalizedTransaction",
    "TransferCandidate",
    "UserOverride",
    "compute_balance_history",
    "compute_cashflow_summary",
    "compute_category_breakdown",
    "compute_merchant_breakdown",
    "compute_monthly_trends",
    "detect_anomalies",
    "detect_recurring",
    "detect_refund_candidates",
    "detect_transfer_candidates",
    "find_savings_opportunities",
    "forecast_cashflow",
    "normalize_transaction",
    "normalize_transactions",
    "simulate_scenario",
]

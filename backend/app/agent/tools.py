"""Thirteen read-only Pydantic-validated financial tools with server-injected owner scope."""
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..financial_engine import (
    compute_balance_history,
    compute_cashflow_summary,
    compute_category_breakdown,
    compute_merchant_breakdown,
    detect_anomalies,
    detect_recurring,
    find_savings_opportunities,
    forecast_cashflow,
    simulate_scenario,
)
from ..financial_engine.analytics import filter_rows
from ..memory_repo import load_normalized_for_owner


class WindowArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    account_id: str | None = Field(default=None, min_length=1, max_length=64)
    currency: str = Field(default="INR", min_length=3, max_length=3)


class TransactionsArgs(WindowArgs):
    limit: int = Field(default=10, ge=1, le=25)


class ComparePeriodsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    period_a_start: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    period_a_end: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    period_b_start: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    period_b_end: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    currency: str = Field(default="INR", min_length=3, max_length=3)


class BalanceArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    account_id: str | None = Field(default=None, min_length=1, max_length=64)
    currency: str = Field(default="INR", min_length=3, max_length=3)


class EmptyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ForecastArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    horizon_months: int = Field(default=3, ge=1, le=24)


class SimulateArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: str = Field(default="INR", min_length=3, max_length=3)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    merchant: str | None = Field(default=None, min_length=1, max_length=120)
    reduction_pct: Decimal | None = Field(default=None, ge=0, le=100)
    reduction_minor: int | None = Field(default=None, ge=0)
    horizon_months: int = Field(default=12, ge=1, le=120)


TOOL_MODELS: dict[str, type[BaseModel]] = {
    "get_income": WindowArgs,
    "get_expenses": WindowArgs,
    "get_cashflow": WindowArgs,
    "get_category_spending": WindowArgs,
    "get_merchant_spending": WindowArgs,
    "get_transactions": TransactionsArgs,
    "compare_periods": ComparePeriodsArgs,
    "get_account_balances": BalanceArgs,
    "get_recurring_payments": EmptyArgs,
    "detect_anomalies": EmptyArgs,
    "find_savings_opportunities": EmptyArgs,
    "forecast_cashflow": ForecastArgs,
    "simulate_scenario": SimulateArgs,
}

TOOL_SCHEMAS = [
    {"type": "function", "function": {"name": name, "parameters": model.model_json_schema()}}
    for name, model in TOOL_MODELS.items()
]


def execute_tool(owner: str, name: str, raw_args: dict) -> dict:
    """Validate arguments and execute a single read-only tool scoped strictly to owner."""
    model = TOOL_MODELS.get(name)
    if model is None:
        return {"tool": name, "error": "Unauthorized or unknown tool", "evidence_ids": []}
    try:
        args = model.model_validate(raw_args)
    except ValidationError:
        return {"tool": name, "error": "Invalid or out-of-range tool arguments", "evidence_ids": []}

    rows, _, _ = load_normalized_for_owner(owner)

    if name in ("get_income", "get_expenses", "get_cashflow"):
        assert isinstance(args, WindowArgs)
        summary = compute_cashflow_summary(
            rows, start_date=args.start_date, end_date=args.end_date,
            account_id=args.account_id, currency=args.currency,
        ).get(args.currency)
        if summary is None:
            return {
                "tool": name,
                "currency": args.currency,
                "window": {"start_date": args.start_date, "end_date": args.end_date},
                "coverage": {"transaction_count": 0},
                "calculation": {},
                "evidence_ids": [],
                "warnings": [f"No {args.currency} records found for the requested scope."],
            }
        calc = (
            {"income_minor": summary["income_minor"]} if name == "get_income"
            else {"expense_minor": summary["expense_minor"]} if name == "get_expenses"
            else {
                "gross_inflow_minor": summary["gross_inflow_minor"],
                "gross_outflow_minor": summary["gross_outflow_minor"],
                "net_cashflow_minor": summary["net_cashflow_minor"],
                "income_minor": summary["income_minor"],
                "expense_minor": summary["expense_minor"],
            }
        )
        warnings = []
        if summary["coverage"]["undated_count"] > 0:
            warnings.append(f"{summary['coverage']['undated_count']} record(s) have no transaction date.")
        return {
            "tool": name,
            "currency": args.currency,
            "window": {"start_date": args.start_date, "end_date": args.end_date},
            "coverage": summary["coverage"],
            "calculation": calc,
            "evidence_ids": summary["evidence_ids"][:25],
            "warnings": warnings,
        }

    if name == "get_category_spending":
        assert isinstance(args, WindowArgs)
        cats = compute_category_breakdown(
            rows, start_date=args.start_date, end_date=args.end_date,
            account_id=args.account_id, currency=args.currency,
        ).get(args.currency, [])
        ev = [eid for c in cats for eid in c["evidence_ids"]][:25]
        return {
            "tool": name,
            "currency": args.currency,
            "window": {"start_date": args.start_date, "end_date": args.end_date},
            "coverage": {"category_count": len(cats)},
            "calculation": {"categories": cats[:10]},
            "evidence_ids": ev,
            "warnings": [],
        }

    if name == "get_merchant_spending":
        assert isinstance(args, WindowArgs)
        merch = compute_merchant_breakdown(
            rows, start_date=args.start_date, end_date=args.end_date,
            account_id=args.account_id, currency=args.currency,
        ).get(args.currency, [])
        ev = [eid for m in merch for eid in m["evidence_ids"]][:25]
        return {
            "tool": name,
            "currency": args.currency,
            "window": {"start_date": args.start_date, "end_date": args.end_date},
            "coverage": {"merchant_count": len(merch)},
            "calculation": {"merchants": merch[:10]},
            "evidence_ids": ev,
            "warnings": [],
        }

    if name == "get_transactions":
        assert isinstance(args, TransactionsArgs)
        scoped = filter_rows(
            rows, start_date=args.start_date, end_date=args.end_date,
            account_id=args.account_id, currency=args.currency,
        )[:args.limit]
        return {
            "tool": name,
            "currency": args.currency,
            "window": {"start_date": args.start_date, "end_date": args.end_date},
            "coverage": {"returned": len(scoped)},
            "calculation": {
                "transactions": [
                    {"id": r.id, "date": r.date, "merchant": r.merchant, "category": r.category, "minor": str(r.minor)}
                    for r in scoped
                ]
            },
            "evidence_ids": [r.id for r in scoped],
            "warnings": [],
        }

    if name == "compare_periods":
        assert isinstance(args, ComparePeriodsArgs)
        a = compute_cashflow_summary(rows, start_date=args.period_a_start, end_date=args.period_a_end, currency=args.currency).get(args.currency, {})
        b = compute_cashflow_summary(rows, start_date=args.period_b_start, end_date=args.period_b_end, currency=args.currency).get(args.currency, {})
        return {
            "tool": name,
            "currency": args.currency,
            "window": {"period_a": [args.period_a_start, args.period_a_end], "period_b": [args.period_b_start, args.period_b_end]},
            "coverage": {"period_a_count": a.get("coverage", {}).get("transaction_count", 0), "period_b_count": b.get("coverage", {}).get("transaction_count", 0)},
            "calculation": {"period_a": a, "period_b": b},
            "evidence_ids": (a.get("evidence_ids", []) + b.get("evidence_ids", []))[:25],
            "warnings": [],
        }

    if name == "get_account_balances":
        assert isinstance(args, BalanceArgs)
        pts = compute_balance_history(rows, account_id=args.account_id, currency=args.currency)
        return {
            "tool": name,
            "currency": args.currency,
            "window": {},
            "coverage": {"points": len(pts)},
            "calculation": {"balances": pts[-10:]},
            "evidence_ids": [p["transaction_id"] for p in pts[-10:]],
            "warnings": [],
        }

    if name == "get_recurring_payments":
        rec = detect_recurring(rows)
        return {
            "tool": name,
            "currency": "MULTI",
            "window": {},
            "coverage": {"recurring_count": len(rec)},
            "calculation": {"recurring": rec},
            "evidence_ids": [eid for r in rec for eid in r["evidence_ids"]][:25],
            "warnings": ["Usage or non-use cannot be inferred from statements alone."],
        }

    if name == "detect_anomalies":
        res = detect_anomalies(rows)
        return {
            "tool": name,
            "currency": "MULTI",
            "window": {},
            "coverage": {"anomaly_count": len(res["anomalies"])},
            "calculation": res,
            "evidence_ids": [a["transaction_id"] for a in res["anomalies"]][:25],
            "warnings": ["Unusual spending is not proof of fraud."],
        }

    if name == "find_savings_opportunities":
        opps = find_savings_opportunities(rows, recurring=detect_recurring(rows))
        return {
            "tool": name,
            "currency": "MULTI",
            "window": {},
            "coverage": {"opportunity_count": len(opps)},
            "calculation": {"opportunities": opps},
            "evidence_ids": [eid for o in opps for eid in o["evidence_ids"]][:25],
            "warnings": [],
        }

    if name == "forecast_cashflow":
        assert isinstance(args, ForecastArgs)
        fc = forecast_cashflow(rows, horizon_months=args.horizon_months)
        return {
            "tool": name,
            "currency": "MULTI",
            "window": {"horizon_months": args.horizon_months},
            "coverage": {"currencies": list(fc.keys())},
            "calculation": fc,
            "evidence_ids": [],
            "warnings": ["Forecasts are uncertain projections, not guaranteed balances."],
        }

    if name == "simulate_scenario":
        assert isinstance(args, SimulateArgs)
        try:
            sim = simulate_scenario(
                rows,
                currency=args.currency,
                category=args.category,
                merchant=args.merchant,
                reduction_pct=args.reduction_pct,
                reduction_minor=args.reduction_minor,
                horizon_months=args.horizon_months,
            )
            return {
                "tool": name,
                "currency": args.currency,
                "window": {"horizon_months": args.horizon_months},
                "coverage": {"baseline_months": sim["baseline_months_observed"]},
                "calculation": sim,
                "evidence_ids": sim["evidence_ids"][:25],
                "warnings": [sim["caveat"]],
            }
        except ValueError as exc:
            return {"tool": name, "error": str(exc), "evidence_ids": []}

    return {"tool": name, "error": "Unsupported tool", "evidence_ids": []}

"""Deterministic recurrence, anomaly, forecast, savings, and scenario algorithms."""
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .analytics import compute_monthly_trends, filter_rows
from .types import NormalizedTransaction

OBLIGATION_CATEGORIES = frozenset({"rent", "emi", "utilities", "healthcare", "education"})
SUBSCRIPTION_CATEGORIES = frozenset({"subscriptions"})
DISCRETIONARY_CATEGORIES = frozenset({"dining", "shopping", "entertainment", "subscriptions"})
ESSENTIAL_CATEGORIES = frozenset({"rent", "emi", "utilities", "groceries", "healthcare", "education"})


def _decimal_median(sorted_vals: list[Decimal]) -> Decimal:
    n = len(sorted_vals)
    mid = n // 2
    if n % 2 == 1:
        return sorted_vals[mid]
    return (sorted_vals[mid - 1] + sorted_vals[mid]) / Decimal(2)


def _round_minor(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def _classify_cadence(intervals: list[int]) -> tuple[str, str] | None:
    if not intervals:
        return None
    med = _decimal_median(sorted(Decimal(i) for i in intervals))
    if Decimal(5) <= med <= Decimal(9) and all(5 <= i <= 9 for i in intervals):
        return "weekly", "high" if len(intervals) >= 2 else "medium"
    if Decimal(12) <= med <= Decimal(16) and all(11 <= i <= 17 for i in intervals):
        return "biweekly", "high" if len(intervals) >= 2 else "medium"
    if Decimal(26) <= med <= Decimal(34) and all(25 <= i <= 35 for i in intervals):
        return "monthly", "high" if len(intervals) >= 2 else "medium"
    if Decimal(83) <= med <= Decimal(97) and all(80 <= i <= 100 for i in intervals):
        return "quarterly", "high" if len(intervals) >= 2 else "medium"
    return None


def detect_recurring(rows: list[NormalizedTransaction]) -> list[dict]:
    """Detect recurring obligations and subscriptions with cadence, tolerance, and evidence."""
    groups: dict[tuple[str, str, str], list[NormalizedTransaction]] = defaultdict(list)
    for r in rows:
        if r.date is not None and r.kind in ("expense", "income"):
            groups[(r.currency, r.merchant.lower(), "inflow" if r.minor > 0 else "outflow")].append(r)

    detected = []
    for (curr, _, direction), items in sorted(groups.items()):
        if len(items) < 2:
            continue
        ordered = sorted(items, key=lambda x: x.date or "")
        amounts = [abs(x.minor) for x in ordered]
        med_amt = _decimal_median(sorted(Decimal(a) for a in amounts))
        if med_amt <= 0:
            continue
        # Require all amounts within 10% of median.
        if any(abs(Decimal(a) - med_amt) > med_amt * Decimal("0.10") for a in amounts):
            continue
        dates = [date.fromisoformat(x.date or "") for x in ordered]
        intervals = [(dates[i] - dates[i - 1]).days for i in range(1, len(dates))]
        if any(i <= 0 for i in intervals):
            continue
        cadence_info = _classify_cadence(intervals)
        if cadence_info is None:
            continue
        cadence, base_conf = cadence_info
        # Require >= 3 observations for biweekly/weekly or non-exact amounts to reduce false positives.
        if len(ordered) == 2 and (cadence in ("weekly", "biweekly") or len(set(amounts)) > 1):
            continue
        confidence = "high" if len(ordered) >= 3 and base_conf == "high" else "medium"
        cat = ordered[-1].category
        if cat in OBLIGATION_CATEGORIES:
            recurrence_type = "obligation"
        elif cat in SUBSCRIPTION_CATEGORIES:
            recurrence_type = "subscription"
        else:
            recurrence_type = "other_recurring"
        detected.append({
            "merchant": ordered[-1].merchant,
            "category": cat,
            "direction": direction,
            "recurrence_type": recurrence_type,
            "cadence": cadence,
            "currency": curr,
            "typical_amount_minor": str(_round_minor(med_amt)),
            "occurrences": len(ordered),
            "confidence": confidence,
            "last_date": ordered[-1].date,
            "evidence_ids": [x.id for x in ordered],
            "note": "Usage or non-use cannot be inferred from bank statements alone."
            if recurrence_type == "subscription" else "Observed regular cadence and amount.",
        })
    return detected


def detect_anomalies(rows: list[NormalizedTransaction], min_history: int = 4) -> dict:
    """Detect unusually large expenses per currency/category using median + IQR baseline."""
    expenses = [r for r in rows if r.kind == "expense" and r.minor < 0 and r.date is not None]
    by_curr: dict[str, list[NormalizedTransaction]] = defaultdict(list)
    for r in expenses:
        by_curr[r.currency].append(r)

    findings = []
    insufficient = []
    for curr, items in sorted(by_curr.items()):
        by_cat: dict[str, list[NormalizedTransaction]] = defaultdict(list)
        for item in items:
            by_cat[item.category].append(item)
        for category, cat_items in sorted(by_cat.items()):
            if len(cat_items) < min_history:
                insufficient.append({
                    "currency": curr,
                    "category": category,
                    "observed_count": len(cat_items),
                    "required_count": min_history,
                })
                continue
            vals = sorted(Decimal(-x.minor) for x in cat_items)
            n = len(vals)
            med = _decimal_median(vals)
            q1 = _decimal_median(vals[: n // 2])
            q3 = _decimal_median(vals[(n + 1) // 2:])
            iqr = q3 - q1
            threshold = med + (iqr * Decimal("1.5") if iqr > 0 else med * Decimal("0.5"))
            for item in cat_items:
                amt = Decimal(-item.minor)
                if amt > threshold:
                    findings.append({
                        "transaction_id": item.id,
                        "date": item.date,
                        "merchant": item.merchant,
                        "category": category,
                        "currency": curr,
                        "amount_minor": str(-item.minor),
                        "baseline_median_minor": str(_round_minor(med)),
                        "threshold_minor": str(_round_minor(threshold)),
                        "basis": f"Exceeds {category} median + 1.5*IQR ({len(cat_items)} observations)"
                        if iqr > 0 else f"Exceeds 1.5x {category} median ({len(cat_items)} observations)",
                        "caveat": "Unusual relative to historical baseline; not proof of fraud.",
                    })
    return {"anomalies": findings, "insufficient_history": insufficient}


def forecast_cashflow(rows: list[NormalizedTransaction], horizon_months: int = 3) -> dict[str, dict]:
    """Forecast monthly income/expense ranges per currency when >= 2 months of history exist."""
    if not 1 <= horizon_months <= 24:
        raise ValueError("horizon_months must be between 1 and 24")
    trends = compute_monthly_trends(rows)
    forecasts: dict[str, dict] = {}
    for curr, months in trends.items():
        if len(months) < 2:
            forecasts[curr] = {
                "currency": curr,
                "status": "insufficient_coverage",
                "months_observed": len(months),
                "required_months": 2,
                "horizon_months": horizon_months,
                "caveat": "Insufficient monthly history for a cashflow forecast.",
            }
            continue
        incomes = [Decimal(m["income_minor"]) for m in months]
        expenses = [Decimal(m["expense_minor"]) for m in months]
        avg_in = sum(incomes, Decimal(0)) / Decimal(len(incomes))
        avg_out = sum(expenses, Decimal(0)) / Decimal(len(expenses))
        base_net = avg_in - avg_out
        forecasts[curr] = {
            "currency": curr,
            "status": "uncertain_projection",
            "months_observed": len(months),
            "horizon_months": horizon_months,
            "baseline_monthly_income_minor": str(_round_minor(avg_in)),
            "baseline_monthly_expense_minor": str(_round_minor(avg_out)),
            "projected_monthly_net_minor": str(_round_minor(base_net)),
            "projected_horizon_net_minor": str(_round_minor(base_net * Decimal(horizon_months))),
            "range_low_monthly_net_minor": str(_round_minor(avg_in * Decimal("0.90") - avg_out * Decimal("1.10"))),
            "range_high_monthly_net_minor": str(_round_minor(avg_in * Decimal("1.10") - avg_out * Decimal("0.90"))),
            "assumptions": [
                f"Equal-weight moving average over {len(months)} observed months",
                "Low/high band reflects +/-10% variance around income and expenses",
            ],
            "caveat": "Uncertain projection based on historical averages; not a guaranteed balance.",
        }
    return forecasts


def find_savings_opportunities(
    rows: list[NormalizedTransaction],
    recurring: list[dict] | None = None,
) -> list[dict]:
    """Surface discretionary spending and month-over-month increases without judging essentials."""
    opportunities = []
    trends = compute_monthly_trends(rows)
    by_curr_cat: dict[tuple[str, str], list[NormalizedTransaction]] = defaultdict(list)
    for r in rows:
        if r.kind == "expense" and r.minor < 0 and r.category in DISCRETIONARY_CATEGORIES:
            by_curr_cat[(r.currency, r.category)].append(r)

    for (curr, category), items in sorted(by_curr_cat.items()):
        total = sum(-x.minor for x in items)
        month_count = max(1, len({x.date[:7] for x in items if x.date}) or len(trends.get(curr, [])) or 1)
        monthly_avg = _round_minor(Decimal(total) / Decimal(month_count))
        opportunities.append({
            "currency": curr,
            "category": category,
            "type": "discretionary_category",
            "observed_total_minor": str(total),
            "monthly_average_minor": str(monthly_avg),
            "evidence_ids": [x.id for x in items],
            "description": f"Observed {category} spending across {len(items)} transaction(s); reviewable in simulator.",
        })

    if recurring:
        for rec in recurring:
            if rec["recurrence_type"] == "subscription" and rec["direction"] == "outflow":
                opportunities.append({
                    "currency": rec["currency"],
                    "category": rec["category"],
                    "type": "recurring_subscription",
                    "observed_total_minor": rec["typical_amount_minor"],
                    "monthly_average_minor": rec["typical_amount_minor"],
                    "evidence_ids": rec["evidence_ids"],
                    "description": (
                        f"Recurring {rec['cadence']} charge for {rec['merchant']}; "
                        "confirm whether still needed."
                    ),
                })
    return opportunities


def simulate_scenario(
    rows: list[NormalizedTransaction],
    currency: str,
    category: str | None = None,
    merchant: str | None = None,
    reduction_pct: Decimal | None = None,
    reduction_minor: int | None = None,
    horizon_months: int = 12,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict:
    """Compute exact arithmetic savings for a user-selected category/merchant reduction."""
    if not currency:
        raise ValueError("Currency is required")
    if not 1 <= horizon_months <= 120:
        raise ValueError("Horizon must be between 1 and 120 months")
    if (reduction_pct is None) == (reduction_minor is None):
        raise ValueError("Provide exactly one of reduction_pct or reduction_minor")
    if reduction_pct is not None and not (Decimal(0) <= reduction_pct <= Decimal(100)):
        raise ValueError("reduction_pct must be between 0 and 100")
    if reduction_minor is not None and reduction_minor < 0:
        raise ValueError("reduction_minor must be non-negative")

    scoped = [
        r for r in filter_rows(rows, start_date=start_date, end_date=end_date, currency=currency)
        if r.kind == "expense" and r.minor < 0
        and (category is None or r.category == category)
        and (merchant is None or r.merchant.lower() == merchant.lower())
    ]
    if not scoped:
        raise ValueError("No matching expense baseline found for the selected scope")

    total_spend = sum(-r.minor for r in scoped)
    distinct_months = sorted({r.date[:7] for r in scoped if r.date is not None})
    baseline_months = max(1, len(distinct_months))
    monthly_baseline = Decimal(total_spend) / Decimal(baseline_months)

    if reduction_pct is not None:
        monthly_savings_dec = monthly_baseline * (reduction_pct / Decimal(100))
    else:
        monthly_savings_dec = min(monthly_baseline, Decimal(reduction_minor or 0))

    monthly_savings = _round_minor(monthly_savings_dec)
    monthly_baseline_int = _round_minor(monthly_baseline)
    projected_monthly = max(0, monthly_baseline_int - monthly_savings)

    return {
        "currency": currency,
        "scope": {"category": category, "merchant": merchant, "start_date": start_date, "end_date": end_date},
        "horizon_months": horizon_months,
        "baseline_months_observed": baseline_months,
        "baseline_total_minor": str(total_spend),
        "baseline_monthly_minor": str(monthly_baseline_int),
        "monthly_savings_minor": str(monthly_savings),
        "annual_savings_minor": str(_round_minor(monthly_savings_dec * Decimal(12))),
        "horizon_savings_minor": str(_round_minor(monthly_savings_dec * Decimal(horizon_months))),
        "projected_monthly_spend_minor": str(projected_monthly),
        "assumptions": [
            f"Baseline derived from {len(scoped)} expense transaction(s) across {baseline_months} month(s)",
            "Assumes historical spending pattern persists; non-negative spend floor enforced",
        ],
        "evidence_ids": [r.id for r in scoped],
        "caveat": "Exact arithmetic on historical baseline; not an actual prediction or financial advice.",
    }

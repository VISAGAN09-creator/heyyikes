"""Exact integer minor-unit aggregations grouped by currency."""
from collections import defaultdict

from .types import Coverage, NormalizedTransaction


def filter_rows(
    rows: list[NormalizedTransaction],
    start_date: str | None = None,
    end_date: str | None = None,
    account_id: str | None = None,
    currency: str | None = None,
) -> list[NormalizedTransaction]:
    """Filter normalized transactions by inclusive date window, account, and currency."""
    result = []
    for row in rows:
        if account_id is not None and row.account_id != account_id:
            continue
        if currency is not None and row.currency != currency:
            continue
        if start_date is not None and (row.date is None or row.date < start_date):
            continue
        if end_date is not None and (row.date is None or row.date > end_date):
            continue
        result.append(row)
    return result


def build_coverage(rows: list[NormalizedTransaction]) -> Coverage:
    """Compute date span, account list, currency list, and dated/undated counts."""
    dates = sorted(r.date for r in rows if r.date is not None)
    accounts = tuple(sorted({r.account_id for r in rows if r.account_id is not None}))
    currencies = tuple(sorted({r.currency for r in rows}))
    return Coverage(
        start_date=dates[0] if dates else None,
        end_date=dates[-1] if dates else None,
        transaction_count=len(rows),
        dated_count=len(dates),
        undated_count=len(rows) - len(dates),
        accounts=accounts,
        currencies=currencies,
    )


def _group_by_currency(rows: list[NormalizedTransaction]) -> dict[str, list[NormalizedTransaction]]:
    grouped: dict[str, list[NormalizedTransaction]] = defaultdict(list)
    for row in rows:
        grouped[row.currency].append(row)
    return dict(sorted(grouped.items()))


def compute_cashflow_summary(
    rows: list[NormalizedTransaction],
    start_date: str | None = None,
    end_date: str | None = None,
    account_id: str | None = None,
    currency: str | None = None,
) -> dict[str, dict]:
    """Aggregate gross cashflow vs classified income/expense per currency (never summing across currencies)."""
    scoped = filter_rows(rows, start_date=start_date, end_date=end_date, account_id=account_id, currency=currency)
    summaries: dict[str, dict] = {}
    for curr, items in _group_by_currency(scoped).items():
        gross_inflow = sum(r.minor for r in items if r.minor > 0)
        gross_outflow = sum(-r.minor for r in items if r.minor < 0)
        income = sum(r.minor for r in items if r.kind == "income" and r.minor > 0)
        expense = sum(-r.minor for r in items if r.kind == "expense" and r.minor < 0)
        transfer = sum(abs(r.minor) for r in items if r.kind == "transfer")
        refund = sum(r.minor for r in items if r.kind == "refund" and r.minor > 0)
        uncertain = sum(abs(r.minor) for r in items if r.kind in ("cash_withdrawal", "unknown"))
        cov = build_coverage(items)
        summaries[curr] = {
            "currency": curr,
            "gross_inflow_minor": str(gross_inflow),
            "gross_outflow_minor": str(gross_outflow),
            "net_cashflow_minor": str(gross_inflow - gross_outflow),
            "income_minor": str(income),
            "expense_minor": str(expense),
            "net_savings_minor": str(income - expense),
            "transfer_volume_minor": str(transfer),
            "refund_minor": str(refund),
            "uncertain_minor": str(uncertain),
            "coverage": {
                "start_date": cov.start_date,
                "end_date": cov.end_date,
                "transaction_count": cov.transaction_count,
                "dated_count": cov.dated_count,
                "undated_count": cov.undated_count,
                "accounts": list(cov.accounts),
            },
            "evidence_ids": [r.id for r in items],
        }
    return summaries


def compute_category_breakdown(
    rows: list[NormalizedTransaction],
    start_date: str | None = None,
    end_date: str | None = None,
    account_id: str | None = None,
    currency: str | None = None,
) -> dict[str, list[dict]]:
    """Aggregate classified expenses by category per currency."""
    scoped = filter_rows(rows, start_date=start_date, end_date=end_date, account_id=account_id, currency=currency)
    result: dict[str, list[dict]] = {}
    for curr, items in _group_by_currency(scoped).items():
        buckets: dict[str, list[NormalizedTransaction]] = defaultdict(list)
        for item in items:
            if item.kind == "expense" and item.minor < 0:
                buckets[item.category].append(item)
        entries = []
        for category, cat_items in buckets.items():
            total = sum(-r.minor for r in cat_items)
            entries.append({
                "category": category,
                "currency": curr,
                "expense_minor": str(total),
                "transaction_count": len(cat_items),
                "evidence_ids": [r.id for r in cat_items],
            })
        entries.sort(key=lambda e: (-int(e["expense_minor"]), e["category"]))
        result[curr] = entries
    return result


def compute_merchant_breakdown(
    rows: list[NormalizedTransaction],
    start_date: str | None = None,
    end_date: str | None = None,
    account_id: str | None = None,
    currency: str | None = None,
) -> dict[str, list[dict]]:
    """Aggregate classified expenses by normalized merchant per currency."""
    scoped = filter_rows(rows, start_date=start_date, end_date=end_date, account_id=account_id, currency=currency)
    result: dict[str, list[dict]] = {}
    for curr, items in _group_by_currency(scoped).items():
        buckets: dict[str, list[NormalizedTransaction]] = defaultdict(list)
        for item in items:
            if item.kind == "expense" and item.minor < 0:
                buckets[item.merchant].append(item)
        entries = []
        for merchant, m_items in buckets.items():
            total = sum(-r.minor for r in m_items)
            entries.append({
                "merchant": merchant,
                "currency": curr,
                "expense_minor": str(total),
                "transaction_count": len(m_items),
                "evidence_ids": [r.id for r in m_items],
            })
        entries.sort(key=lambda e: (-int(e["expense_minor"]), e["merchant"]))
        result[curr] = entries
    return result


def compute_monthly_trends(
    rows: list[NormalizedTransaction],
    start_date: str | None = None,
    end_date: str | None = None,
    account_id: str | None = None,
    currency: str | None = None,
) -> dict[str, list[dict]]:
    """Aggregate monthly income, expense, and gross cashflow per currency."""
    scoped = filter_rows(rows, start_date=start_date, end_date=end_date, account_id=account_id, currency=currency)
    result: dict[str, list[dict]] = {}
    for curr, items in _group_by_currency(scoped).items():
        months: dict[str, list[NormalizedTransaction]] = defaultdict(list)
        for item in items:
            if item.date is not None:
                months[item.date[:7]].append(item)
        entries = []
        for month in sorted(months):
            m_items = months[month]
            gross_in = sum(r.minor for r in m_items if r.minor > 0)
            gross_out = sum(-r.minor for r in m_items if r.minor < 0)
            income = sum(r.minor for r in m_items if r.kind == "income" and r.minor > 0)
            expense = sum(-r.minor for r in m_items if r.kind == "expense" and r.minor < 0)
            entries.append({
                "month": month,
                "currency": curr,
                "gross_inflow_minor": str(gross_in),
                "gross_outflow_minor": str(gross_out),
                "net_cashflow_minor": str(gross_in - gross_out),
                "income_minor": str(income),
                "expense_minor": str(expense),
                "transaction_count": len(m_items),
                "evidence_ids": [r.id for r in m_items],
            })
        result[curr] = entries
    return result


def compute_balance_history(
    rows: list[NormalizedTransaction],
    account_id: str | None = None,
    currency: str | None = None,
) -> list[dict]:
    """Return chronological running-balance points where explicit balance evidence exists."""
    scoped = filter_rows(rows, account_id=account_id, currency=currency)
    points = [
        r for r in scoped
        if r.account_id is not None and r.date is not None and r.balance is not None
    ]
    points.sort(key=lambda r: (r.account_id or "", r.date or "", r.id))
    return [
        {
            "account_id": r.account_id,
            "date": r.date,
            "currency": r.currency,
            "balance_minor": str(r.balance),
            "transaction_id": r.id,
        }
        for r in points
    ]

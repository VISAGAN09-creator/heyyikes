"""Owner-scoped M4 analytics, insights, correction, and scenario routes."""
from dataclasses import asdict
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from .access import Owner
from .financial_engine import (
    compute_balance_history,
    compute_cashflow_summary,
    compute_category_breakdown,
    compute_merchant_breakdown,
    compute_monthly_trends,
    detect_anomalies,
    detect_recurring,
    detect_refund_candidates,
    detect_transfer_candidates,
    find_savings_opportunities,
    forecast_cashflow,
    simulate_scenario,
)
from .financial_engine.types import Channel, TxKind
from .memory_repo import (
    get_correction_audit,
    load_normalized_for_owner,
    load_owner_ledger,
    save_transaction_correction,
    save_transfer_decision,
)

router = APIRouter(prefix="/api/v1")


class TransactionCorrection(BaseModel):
    merchant: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    kind: TxKind | None = None
    channel: Channel | None = None
    note: str | None = Field(default=None, max_length=240)
    save_merchant_rule: bool = False


class TransferDecision(BaseModel):
    debit_tx_id: str = Field(min_length=1, max_length=64)
    credit_tx_id: str = Field(min_length=1, max_length=64)
    status: Literal["confirmed", "rejected"]


class ScenarioRequest(BaseModel):
    currency: str = Field(default="INR", min_length=3, max_length=3)
    category: str | None = Field(default=None, min_length=1, max_length=60)
    merchant: str | None = Field(default=None, min_length=1, max_length=120)
    reduction_pct: Decimal | None = Field(default=None, ge=0, le=100)
    reduction_minor: int | None = Field(default=None, ge=0)
    horizon_months: int = Field(default=12, ge=1, le=120)
    start_date: str | None = None
    end_date: str | None = None


@router.patch("/transactions/{item}")
def patch_transaction(item: str, body: TransactionCorrection, owner: Owner):
    if not any(v is not None for v in (body.merchant, body.category, body.kind, body.channel, body.note)):
        raise HTTPException(422, "Provide at least one correction field")
    result = save_transaction_correction(
        owner,
        item,
        merchant=body.merchant,
        category=body.category,
        kind=body.kind,
        channel=body.channel,
        note=body.note,
        save_merchant_rule=body.save_merchant_rule,
    )
    if result is None:
        raise HTTPException(404, "Record unavailable")
    return result


@router.get("/transactions/{item}/audit")
def transaction_audit(item: str, owner: Owner):
    ledger = load_owner_ledger(owner)
    if not any(r.id == item for r in ledger):
        raise HTTPException(404, "Record unavailable")
    return get_correction_audit(owner, item)


@router.get("/analytics/overview")
@router.get("/analytics/cashflow")
def analytics_cashflow(
    owner: Owner,
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    account_id: str | None = Query(default=None),
    currency: str | None = Query(default=None),
):
    rows, _, _ = load_normalized_for_owner(owner)
    return {
        "currencies": compute_cashflow_summary(
            rows, start_date=start, end_date=end, account_id=account_id, currency=currency
        ),
        "balances": compute_balance_history(rows, account_id=account_id, currency=currency),
    }


@router.get("/analytics/categories")
def analytics_categories(
    owner: Owner,
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    account_id: str | None = Query(default=None),
    currency: str | None = Query(default=None),
):
    rows, _, _ = load_normalized_for_owner(owner)
    return compute_category_breakdown(
        rows, start_date=start, end_date=end, account_id=account_id, currency=currency
    )


@router.get("/analytics/merchants")
def analytics_merchants(
    owner: Owner,
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    account_id: str | None = Query(default=None),
    currency: str | None = Query(default=None),
):
    rows, _, _ = load_normalized_for_owner(owner)
    return compute_merchant_breakdown(
        rows, start_date=start, end_date=end, account_id=account_id, currency=currency
    )


@router.get("/analytics/monthly")
def analytics_monthly(
    owner: Owner,
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    account_id: str | None = Query(default=None),
    currency: str | None = Query(default=None),
):
    rows, _, _ = load_normalized_for_owner(owner)
    return compute_monthly_trends(
        rows, start_date=start, end_date=end, account_id=account_id, currency=currency
    )


@router.get("/analytics/recurring")
def analytics_recurring(owner: Owner):
    rows, _, _ = load_normalized_for_owner(owner)
    return {"recurring": detect_recurring(rows)}


@router.get("/analytics/anomalies")
def analytics_anomalies(owner: Owner):
    rows, _, _ = load_normalized_for_owner(owner)
    return detect_anomalies(rows)


@router.get("/analytics/forecast")
def analytics_forecast(owner: Owner, horizon_months: int = Query(default=3, ge=1, le=24)):
    rows, _, _ = load_normalized_for_owner(owner)
    return forecast_cashflow(rows, horizon_months=horizon_months)


@router.get("/insights")
def insights(owner: Owner):
    rows, confirmed, rejected = load_normalized_for_owner(owner)
    recurring = detect_recurring(rows)
    return {
        "opportunities": find_savings_opportunities(rows, recurring=recurring),
        "transfer_candidates": [
            asdict(c) for c in detect_transfer_candidates(rows, confirmed_pairs=confirmed, rejected_pairs=rejected)
        ],
        "refund_candidates": detect_refund_candidates(rows),
        "anomalies": detect_anomalies(rows),
    }


@router.post("/transfers/confirm")
def confirm_transfer(body: TransferDecision, owner: Owner):
    if not save_transfer_decision(owner, body.debit_tx_id, body.credit_tx_id, body.status):
        raise HTTPException(404, "Matching owned transfer pair unavailable")
    return {"status": body.status, "debit_tx_id": body.debit_tx_id, "credit_tx_id": body.credit_tx_id}


@router.post("/scenarios/simulate")
def scenarios_simulate(body: ScenarioRequest, owner: Owner):
    rows, _, _ = load_normalized_for_owner(owner)
    try:
        return simulate_scenario(
            rows,
            currency=body.currency,
            category=body.category,
            merchant=body.merchant,
            reduction_pct=body.reduction_pct,
            reduction_minor=body.reduction_minor,
            horizon_months=body.horizon_months,
            start_date=body.start_date,
            end_date=body.end_date,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None

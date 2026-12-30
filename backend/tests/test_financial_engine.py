"""Deterministic unit tests for the pure financial intelligence engine."""
from decimal import Decimal

import pytest

from app.financial_engine import (
    LedgerRow,
    UserOverride,
    compute_balance_history,
    compute_cashflow_summary,
    compute_category_breakdown,
    compute_monthly_trends,
    detect_anomalies,
    detect_recurring,
    detect_refund_candidates,
    detect_transfer_candidates,
    find_savings_opportunities,
    forecast_cashflow,
    normalize_transactions,
    simulate_scenario,
)
from app.financial_engine.transfers import apply_confirmed_transfers


def test_precision_multi_currency_and_zero_negative_balances():
    rows = [
        LedgerRow("t1", "acc-inr", "2026-10-01", None, "Salary credit", 9007199254740993, "INR", "R1", -4000),
        LedgerRow("t2", "acc-inr", "2026-10-02", None, "ATM cash withdrawal", -10000, "INR", "R2", 0),
        LedgerRow("t3", "acc-inr", "2026-10-03", None, "Refund Corner cafe", 5000, "INR", "R3", None),
        LedgerRow("t4", "acc-usd", "2026-10-04", None, "Consulting fee", 20000, "USD", "R4", 20000),
    ]
    norm = normalize_transactions(rows)
    summary = compute_cashflow_summary(norm)
    assert set(summary) == {"INR", "USD"}
    assert summary["INR"]["income_minor"] == "9007199254740993"
    assert summary["INR"]["refund_minor"] == "5000"
    assert summary["INR"]["uncertain_minor"] == "10000"
    assert summary["INR"]["expense_minor"] == "0"
    assert summary["USD"]["income_minor"] == "20000"

    balances = compute_balance_history(norm)
    assert [(b["transaction_id"], b["balance_minor"]) for b in balances] == [
        ("t1", "-4000"),
        ("t2", "0"),
        ("t4", "20000"),
    ]


def test_transfer_matching_confirmation_and_refunds():
    rows = [
        LedgerRow("d1", "acc-1", "2026-11-01", None, "NEFT self transfer", -50000, "INR", "TX99"),
        LedgerRow("c1", "acc-2", "2026-11-01", None, "NEFT self transfer", 50000, "INR", "TX99"),
        LedgerRow("c2", "acc-2", "2026-11-02", None, "Other credit", 50000, "INR", "TX88"),
        LedgerRow("e1", "acc-1", "2026-11-05", None, "Corner cafe", -2500, "INR", "C1"),
        LedgerRow("r1", "acc-1", "2026-11-06", None, "Corner cafe", 2500, "INR", "C1"),
    ]
    norm = normalize_transactions(rows)
    candidates = detect_transfer_candidates(norm)
    assert len(candidates) == 1
    assert candidates[0].debit_tx_id == "d1" and candidates[0].credit_tx_id == "c1"
    assert candidates[0].status == "pending_confirmation"

    confirmed = apply_confirmed_transfers(norm, {("d1", "c1")})
    summary = compute_cashflow_summary(confirmed)
    assert summary["INR"]["transfer_volume_minor"] == "100000"
    assert summary["INR"]["income_minor"] == "50000"
    assert summary["INR"]["uncertain_minor"] == "2500"
    assert summary["INR"]["gross_inflow_minor"] == "102500"
    assert summary["INR"]["gross_outflow_minor"] == "52500"

    refunds = detect_refund_candidates(confirmed)
    assert any(r["transaction_id"] == "r1" and r["matched_debit_id"] == "e1" for r in refunds)


def test_recurrence_false_positive_and_obligation_vs_subscription():
    rows = [
        LedgerRow("s1", "a1", "2026-09-05", None, "Streamflix subscription", -49900, "INR"),
        LedgerRow("s2", "a1", "2026-10-05", None, "Streamflix subscription", -49900, "INR"),
        LedgerRow("s3", "a1", "2026-11-05", None, "Streamflix subscription", -49900, "INR"),
        LedgerRow("r1", "a1", "2026-09-01", None, "Monthly rent", -1500000, "INR"),
        LedgerRow("r2", "a1", "2026-10-01", None, "Monthly rent", -1500000, "INR"),
        LedgerRow("r3", "a1", "2026-11-01", None, "Monthly rent", -1500000, "INR"),
        # Irregular 2-item weekly purchase should NOT trigger recurrence.
        LedgerRow("w1", "a1", "2026-11-01", None, "Corner cafe", -1500, "INR"),
        LedgerRow("w2", "a1", "2026-11-08", None, "Corner cafe", -1800, "INR"),
    ]
    norm = normalize_transactions(rows)
    rec = detect_recurring(norm)
    assert len(rec) == 2
    by_cat = {r["category"]: r for r in rec}
    assert by_cat["subscriptions"]["recurrence_type"] == "subscription"
    assert by_cat["subscriptions"]["confidence"] == "high"
    assert by_cat["rent"]["recurrence_type"] == "obligation"


def test_anomalies_insufficient_history_and_iqr_outlier():
    sparse = normalize_transactions([
        LedgerRow("a1", "acc", "2026-11-01", None, "Corner cafe", -1000, "INR"),
        LedgerRow("a2", "acc", "2026-11-02", None, "Corner cafe", -9000, "INR"),
    ])
    sparse_res = detect_anomalies(sparse)
    assert sparse_res["anomalies"] == []
    assert sparse_res["insufficient_history"][0]["observed_count"] == 2

    full = normalize_transactions([
        LedgerRow("b1", "acc", "2026-10-01", None, "Corner cafe", -1000, "INR"),
        LedgerRow("b2", "acc", "2026-10-05", None, "Corner cafe", -1100, "INR"),
        LedgerRow("b3", "acc", "2026-10-10", None, "Corner cafe", -1200, "INR"),
        LedgerRow("b4", "acc", "2026-10-15", None, "Corner cafe", -1050, "INR"),
        LedgerRow("b5", "acc", "2026-10-20", None, "Corner cafe", -8500, "INR"),
    ])
    res = detect_anomalies(full)
    assert len(res["anomalies"]) == 1
    assert res["anomalies"][0]["transaction_id"] == "b5"
    assert "not proof of fraud" in res["anomalies"][0]["caveat"].lower()


def test_forecast_savings_and_scenario_math():
    one_month = normalize_transactions([
        LedgerRow("m1", "acc", "2026-12-01", None, "Salary", 1000000, "INR"),
        LedgerRow("m2", "acc", "2026-12-05", None, "Corner cafe", -500000, "INR"),
        LedgerRow("m3", "acc", "2026-12-06", None, "Supermarket groceries", -300000, "INR"),
    ])
    assert forecast_cashflow(one_month)["INR"]["status"] == "insufficient_coverage"

    two_months = normalize_transactions([
        LedgerRow("m1", "acc", "2026-11-01", None, "Salary", 1000000, "INR"),
        LedgerRow("m2", "acc", "2026-11-05", None, "Corner cafe", -500000, "INR"),
        LedgerRow("m3", "acc", "2026-12-01", None, "Salary", 1000000, "INR"),
        LedgerRow("m4", "acc", "2026-12-05", None, "Corner cafe", -500000, "INR"),
        LedgerRow("m5", "acc", "2026-12-06", None, "Supermarket groceries", -300000, "INR"),
    ])
    fc = forecast_cashflow(two_months, horizon_months=3)["INR"]
    assert fc["status"] == "uncertain_projection"
    assert fc["baseline_monthly_income_minor"] == "1000000"
    assert fc["baseline_monthly_expense_minor"] == "650000"

    opps = find_savings_opportunities(two_months)
    assert [o["category"] for o in opps] == ["dining"]  # groceries is essential, not flagged

    sim = simulate_scenario(two_months, currency="INR", category="dining", reduction_pct=Decimal(30), horizon_months=12)
    assert sim["baseline_monthly_minor"] == "500000"
    assert sim["monthly_savings_minor"] == "150000"
    assert sim["annual_savings_minor"] == "1800000"
    assert sim["projected_monthly_spend_minor"] == "350000"

    with pytest.raises(ValueError):
        simulate_scenario(two_months, currency="INR", category="dining", reduction_pct=Decimal(101))


def test_user_override_precedence():
    rows = [LedgerRow("x1", "acc", "2026-12-01", None, "Corner cafe", -1000, "INR")]
    norm = normalize_transactions(rows, tx_overrides={"x1": UserOverride(merchant="Work Lunch", category="business")})
    assert norm[0].merchant == "Work Lunch"
    assert norm[0].category == "business"
    assert norm[0].confidence == "user_confirmed"
    assert norm[0].override_applied is True
    assert compute_monthly_trends(norm)["INR"][0]["expense_minor"] == "1000"
    assert compute_category_breakdown(norm)["INR"][0]["category"] == "business"

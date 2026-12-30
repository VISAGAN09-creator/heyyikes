"""API integration tests for M4 analytics, audited corrections, transfers, and tenant isolation."""
import pytest
from fastapi.testclient import TestClient

from app.auth import LocalSessions
from app.db import migrate, run_fixture_job
from app.imports import process_one
from app.main import app
from app.synthetic import HDFC, SBI, make_pdf

API = "/api/v1"
FERN = "fixture-fern"
IRIS = "fixture-iris"


@pytest.fixture
def client():
    migrate()
    while run_fixture_job():
        pass
    with TestClient(app) as api:
        yield api


def auth_headers(subject):
    return {"Authorization": "Bearer " + LocalSessions().issue(subject)}


def test_m4_analytics_corrections_transfers_and_isolation(client):
    fern = auth_headers(FERN)
    iris = auth_headers(IRIS)

    # Upload SBI + HDFC statements for Fern so Fern has two accounts and dated rows.
    resp = client.post(
        f"{API}/statements/batch",
        headers=fern,
        files=[
            ("files", ("sbi.pdf", make_pdf(SBI), "application/pdf")),
            ("files", ("hdfc.pdf", make_pdf(HDFC), "application/pdf")),
        ],
    )
    assert resp.status_code == 202
    while process_one():
        pass

    cashflow = client.get(f"{API}/analytics/cashflow", headers=fern)
    assert cashflow.status_code == 200
    inr = cashflow.json()["currencies"]["INR"]
    assert int(inr["income_minor"]) > 0
    assert int(inr["expense_minor"]) > 0

    cats = client.get(f"{API}/analytics/categories", headers=fern)
    assert cats.status_code == 200 and "INR" in cats.json()

    merchants = client.get(f"{API}/analytics/merchants", headers=fern)
    assert merchants.status_code == 200 and "INR" in merchants.json()

    monthly = client.get(f"{API}/analytics/monthly", headers=fern)
    assert monthly.status_code == 200 and len(monthly.json()["INR"]) == 1

    insights = client.get(f"{API}/insights", headers=fern)
    assert insights.status_code == 200 and "opportunities" in insights.json()

    sim = client.post(
        f"{API}/scenarios/simulate",
        headers=fern,
        json={"currency": "INR", "category": "dining", "reduction_pct": "50", "horizon_months": 6},
    )
    assert sim.status_code == 200
    assert sim.json()["monthly_savings_minor"] == "1000"
    assert sim.json()["horizon_savings_minor"] == "6000"

    # Audited transaction correction + merchant rule persistence.
    tx_id = next(t["id"] for t in client.get(f"{API}/transactions", headers=fern).json() if t["label"] == "Market")
    patch = client.patch(
        f"{API}/transactions/{tx_id}",
        headers=fern,
        json={"category": "organic_groceries", "save_merchant_rule": True, "note": "Synthetic test override"},
    )
    assert patch.status_code == 200
    assert patch.json()["transaction"]["category"] == "organic_groceries"
    assert patch.json()["audit"][0]["new_value"] == "organic_groceries"
    assert client.get(f"{API}/transactions/{tx_id}/audit", headers=fern).status_code == 200

    # Iris cannot read or patch Fern's transaction or audit trail.
    assert client.get(f"{API}/transactions/{tx_id}/audit", headers=iris).status_code == 404
    assert client.patch(f"{API}/transactions/{tx_id}", headers=iris, json={"category": "hacked"}).status_code == 404
    assert client.post(
        f"{API}/transfers/confirm",
        headers=iris,
        json={"debit_tx_id": tx_id, "credit_tx_id": "fixture-iris-1", "status": "confirmed"},
    ).status_code == 404

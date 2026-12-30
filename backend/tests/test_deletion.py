"""Tests for owner-scoped statement deletion, shared-source semantics, and full data erasure."""
import copy
import os
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import LocalSessions
from app.db import connection, migrate, run_fixture_job
from app.deletion import OWNER_SCOPED_TABLES
from app.deletion import router as deletion_router
from app.imports import process_one
from app.main import app
from app.storage import LocalFiles
from app.synthetic import HDFC, OVERLAP, SBI, make_pdf

API = "/api/v1"
FERN = "fixture-fern"
IRIS = "fixture-iris"


@pytest.fixture
def client():
    migrate()
    while run_fixture_job():
        pass
    original_routes = list(app.routes)
    if not any(getattr(route, "path", None) == f"{API}/me/data" for route in app.routes):
        app.include_router(deletion_router)
        app.openapi_schema = None
    try:
        with TestClient(app) as api:
            yield api
    finally:
        app.routes[:] = original_routes
        app.openapi_schema = None


def auth(owner: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + LocalSessions().issue(owner)}


def upload(client: TestClient, headers: dict[str, str], *docs: bytes) -> dict:
    response = client.post(
        f"{API}/statements/batch",
        headers=headers,
        files=[("files", ("fictional.pdf", doc, "application/pdf")) for doc in docs],
    )
    assert response.status_code == 202, response.text
    return response.json()


def test_single_statement_deletion_confirm_and_cross_tenant(client):
    fern, iris = auth(FERN), auth(IRIS)

    # Create an import requiring a review step so import_audit is also populated.
    broken = copy.deepcopy(HDFC)
    broken[0][-2] = broken[0][-2].replace("20.25", "23.25")
    batch = upload(client, fern, make_pdf(broken))
    stmt_id = batch["files"][0]["statement_id"]
    assert process_one()
    review = client.get(f"{API}/statements/{stmt_id}/review", headers=fern).json()
    approved = client.post(
        f"{API}/statements/{stmt_id}/review",
        headers=fern,
        json={
            "revision": review["revision"],
            "action": "approve",
            "edits": [{"page": 1, "line": 7, "text": HDFC[0][-2]}],
        },
    )
    assert approved.status_code == 200 and approved.json()["status"] == "ready"

    with connection() as db:
        object_key = db.execute("SELECT object_key FROM imports WHERE owner=? AND id=?", (FERN, stmt_id)).fetchone()[0]
    blob_path = LocalFiles().path(FERN, object_key)
    assert blob_path.exists()

    # Missing or false confirmation must return 422 and leave data intact.
    assert client.request("DELETE", f"{API}/statements/{stmt_id}", headers=fern).status_code == 422
    assert client.request("DELETE", f"{API}/statements/{stmt_id}", headers=fern, json={}).status_code == 422
    assert client.request("DELETE", f"{API}/statements/{stmt_id}", headers=fern, json={"confirm": False}).status_code == 422
    assert client.get(f"{API}/statements/{stmt_id}/document", headers=fern).status_code == 200

    # Cross-tenant and unknown statement deletion must return 404 without modifying Fern's records.
    assert client.request("DELETE", f"{API}/statements/{stmt_id}", headers=iris, json={"confirm": True}).status_code == 404
    assert client.request("DELETE", f"{API}/statements/nonexistent", headers=fern, json={"confirm": True}).status_code == 404
    assert blob_path.exists()

    # Delete Fern's imported statement with confirm=true.
    res = client.request("DELETE", f"{API}/statements/{stmt_id}", headers=fern, json={"confirm": True})
    assert res.status_code == 204
    assert "no-store" in res.headers["cache-control"]
    assert not blob_path.exists()

    assert client.get(f"{API}/statements/{stmt_id}/review", headers=fern).status_code == 404
    assert client.get(f"{API}/statements/{stmt_id}/document", headers=fern).status_code == 404
    assert client.get(f"{API}/statements/batches/{batch['batch_id']}", headers=fern).status_code == 404

    with connection() as db:
        assert db.execute("SELECT count(*) FROM imports WHERE owner=? AND id=?", (FERN, stmt_id)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM source_rows WHERE owner=? AND statement_id=?", (FERN, stmt_id)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM import_audit WHERE owner=? AND statement_id=?", (FERN, stmt_id)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM batch_items WHERE owner=? AND statement_id=?", (FERN, stmt_id)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM movements WHERE owner=?", (FERN,)).fetchone() == (0,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("SELECT count(*) FROM statements WHERE owner=?", (IRIS,)).fetchone() == (1,)

    # Replaying migration must not resurrect deleted imports or movements.
    migrate()
    assert client.get(f"{API}/statements/{stmt_id}/review", headers=fern).status_code == 404

    # Deleting a seeded fixture statement from `statements` also deletes its row and blob.
    fixture_stmt_id = client.get(f"{API}/statements", headers=fern).json()[0]["id"]
    with connection() as db:
        fixture_key = db.execute(
            "SELECT object_key FROM statements WHERE owner=? AND id=?", (FERN, fixture_stmt_id)
        ).fetchone()[0]
    fixture_blob = LocalFiles().path(FERN, fixture_key)
    assert fixture_blob.exists()
    assert client.request("DELETE", f"{API}/statements/{fixture_stmt_id}", headers=fern, json={"confirm": True}).status_code == 204
    assert not fixture_blob.exists()
    assert client.get(f"{API}/statements/{fixture_stmt_id}", headers=fern).status_code == 404


def test_overlapping_statements_preserve_shared_movements_until_all_sources_deleted(client):
    fern = auth(FERN)
    batch = upload(client, fern, make_pdf(SBI), make_pdf(OVERLAP))
    stmt_a = batch["files"][0]["statement_id"]
    stmt_b = batch["files"][1]["statement_id"]
    while process_one():
        pass

    txs = [row for row in client.get(f"{API}/transactions", headers=fern).json() if row["reference"]]
    by_ref = {row["reference"]: row["id"] for row in txs}
    assert set(by_ref) == {"REF100", "REF101", "REF102", "REF103"}
    shared_id = by_ref["REF102"]

    # Attach an override to the shared movement to confirm it survives until the last source is deleted.
    patch = client.patch(
        f"{API}/transactions/{shared_id}",
        headers=fern,
        json={"category": "coffee", "note": "Shared across SBI and OVERLAP"},
    )
    assert patch.status_code == 200

    # Delete Statement A: REF100 and REF101 vanish, while shared REF102 and B-only REF103 remain.
    assert client.request("DELETE", f"{API}/statements/{stmt_a}", headers=fern, json={"confirm": True}).status_code == 204

    remaining_refs = {
        row["reference"] for row in client.get(f"{API}/transactions", headers=fern).json() if row["reference"]
    }
    assert remaining_refs == {"REF102", "REF103"}
    sources = client.get(f"{API}/transactions/{shared_id}/sources", headers=fern)
    assert sources.status_code == 200
    assert sources.json() == [{"statement_id": stmt_b, "page": 1, "line": 6}]

    with connection() as db:
        assert db.execute(
            "SELECT count(*) FROM transaction_overrides WHERE owner=? AND transaction_id=?", (FERN, shared_id)
        ).fetchone() == (1,)

    # Delete Statement B: shared REF102 and REF103 now have zero source_rows and are removed.
    assert client.request("DELETE", f"{API}/statements/{stmt_b}", headers=fern, json={"confirm": True}).status_code == 204

    after_b = [row for row in client.get(f"{API}/transactions", headers=fern).json() if row["reference"]]
    assert after_b == []
    with connection() as db:
        assert db.execute("SELECT count(*) FROM movements WHERE owner=?", (FERN,)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM source_rows WHERE owner=?", (FERN,)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM transaction_overrides WHERE owner=?", (FERN,)).fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM correction_audit WHERE owner=?", (FERN,)).fetchone() == (0,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_statement_delete_transaction_rolls_back_on_error(client):
    fern = auth(FERN)
    stmt_id = upload(client, fern, make_pdf(HDFC))["files"][0]["statement_id"]
    assert process_one()
    with connection() as db:
        object_key = db.execute("SELECT object_key FROM imports WHERE owner=? AND id=?", (FERN, stmt_id)).fetchone()[0]
        db.execute(
            """CREATE TRIGGER abort_import_delete BEFORE DELETE ON imports
               BEGIN SELECT RAISE(ABORT, 'simulated failure'); END"""
        )
    blob_path = LocalFiles().path(FERN, object_key)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            client.request("DELETE", f"{API}/statements/{stmt_id}", headers=fern, json={"confirm": True})
    finally:
        with connection() as db:
            db.execute("DROP TRIGGER IF EXISTS abort_import_delete")

    assert blob_path.exists()
    with connection() as db:
        assert db.execute("SELECT count(*) FROM imports WHERE owner=? AND id=?", (FERN, stmt_id)).fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM source_rows WHERE owner=? AND statement_id=?", (FERN, stmt_id)).fetchone() == (2,)
        assert db.execute("SELECT count(*) FROM movements WHERE owner=?", (FERN,)).fetchone() == (2,)


def test_delete_me_data_wipes_all_owner_tables_and_originals_preserving_other_owner(client):
    fern, iris = auth(FERN), auth(IRIS)

    # Populate imports, accounts, import_accounts, movements, source_rows, batch_items, and import_audit for both.
    for headers, pages in ((fern, SBI), (fern, HDFC), (iris, SBI), (iris, HDFC)):
        broken = copy.deepcopy(pages)
        if pages is HDFC:
            broken[0][-2] = broken[0][-2].replace("20.25", "23.25")
        stmt_id = upload(client, headers, make_pdf(broken))["files"][0]["statement_id"]
        assert process_one()
        if pages is HDFC:
            review = client.get(f"{API}/statements/{stmt_id}/review", headers=headers).json()
            res = client.post(
                f"{API}/statements/{stmt_id}/review",
                headers=headers,
                json={
                    "revision": review["revision"],
                    "action": "approve",
                    "edits": [{"page": 1, "line": 7, "text": HDFC[0][-2]}],
                },
            )
            assert res.status_code == 200

    # Populate overrides, merchant_rules, correction_audit, confirmed_transfers, conversations, and agent_messages.
    for headers in (fern, iris):
        txs = [row for row in client.get(f"{API}/transactions", headers=headers).json() if row["reference"]]
        debit_tx = next(row["id"] for row in txs if int(row["minor"]) < 0 and row["reference"] == "REF101")
        credit_tx = next(row["id"] for row in txs if int(row["minor"]) > 0 and row["reference"] == "PAY900")
        assert client.patch(
            f"{API}/transactions/{debit_tx}",
            headers=headers,
            json={"category": "dining", "save_merchant_rule": True, "note": "Keep isolated"},
        ).status_code == 200
        assert client.post(
            f"{API}/transfers/confirm",
            headers=headers,
            json={"debit_tx_id": debit_tx, "credit_tx_id": credit_tx, "status": "confirmed"},
        ).status_code == 200
        assert client.post(
            f"{API}/agent/chat",
            headers=headers,
            json={"message": "What were my expenses in INR?"},
        ).status_code == 200

    originals_root = Path(os.environ["LOCAL_DB_PATH"]).parent / "originals"
    assert (originals_root / FERN).is_dir() and list((originals_root / FERN).iterdir())
    assert (originals_root / IRIS).is_dir() and list((originals_root / IRIS).iterdir())

    # Record Iris counts across all 17 owner-scoped tables before Fern deletes data.
    with connection() as db:
        iris_before = {
            table: db.execute(f"SELECT count(*) FROM {table} WHERE owner=?", (IRIS,)).fetchone()[0]
            for table in OWNER_SCOPED_TABLES
        }
        for table in OWNER_SCOPED_TABLES:
            assert iris_before[table] > 0, f"Expected populated rows in {table} for {IRIS}"
            fern_count = db.execute(f"SELECT count(*) FROM {table} WHERE owner=?", (FERN,)).fetchone()[0]
            assert fern_count > 0, f"Expected populated rows in {table} for {FERN}"

    # Unconfirmed or unauthenticated requests must fail without touching data.
    assert client.request("DELETE", f"{API}/me/data", json={"confirm": True}).status_code == 401
    assert client.request("DELETE", f"{API}/me/data", headers=fern).status_code == 422
    assert client.request("DELETE", f"{API}/me/data", headers=fern, json={"confirm": False}).status_code == 422

    # Execute full erasure for Fern.
    res = client.request("DELETE", f"{API}/me/data", headers=fern, json={"confirm": True})
    assert res.status_code == 204
    assert "no-store" in res.headers["cache-control"]

    # Fern's session was deleted, so the previous token is immediately rejected.
    assert client.get(f"{API}/me", headers=fern).status_code == 401

    # Fern's directory under originals/ is removed, while Iris's directory and files remain intact.
    assert not (originals_root / FERN).exists()
    assert (originals_root / IRIS).is_dir() and len(list((originals_root / IRIS).iterdir())) == 3

    with connection() as db:
        for table in OWNER_SCOPED_TABLES:
            assert db.execute(f"SELECT count(*) FROM {table} WHERE owner=?", (FERN,)).fetchone() == (0,), table
            assert db.execute(f"SELECT count(*) FROM {table} WHERE owner=?", (IRIS,)).fetchone() == (
                iris_before[table],
            ), table
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []

    # Iris's API surface continues working normally.
    assert client.get(f"{API}/me", headers=iris).status_code == 200
    iris_export = client.get(f"{API}/export", headers=iris)
    assert iris_export.status_code == 200 and len(iris_export.json()["statements"]) == 3
    iris_stmt = iris_export.json()["statements"][0]["id"]
    assert client.get(f"{API}/statements/{iris_stmt}/document", headers=iris).status_code == 200

"""Tests for v6 entitlements schema, API route, atomic quotas, and concurrency races."""
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.auth import LocalSessions
from app.db import connection, migrate, run_fixture_job
from app.entitlements import (
    DEFAULT_MAX_CHAT_DAILY,
    DEFAULT_MAX_OCR_PAGES_DAILY,
    DEFAULT_MAX_STATEMENTS,
    DEFAULT_PLAN,
    check_statement_cap,
    consume_quota,
)
from app.entitlements import router as entitlements_router
from app.entitlements_schema import schema_v6
from app.main import app as main_app

API = "/api/v1"
FERN = "fixture-fern"
IRIS = "fixture-iris"


def apply_v6_schema():
    migrate()
    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        schema_v6(db)


@pytest.fixture
def entitlements_client():
    apply_v6_schema()
    while run_fixture_job():
        pass
    test_app = FastAPI()
    test_app.include_router(entitlements_router)
    with TestClient(test_app) as client:
        yield client


def auth(subject: str) -> dict[str, str]:
    return {"Authorization": "Bearer " + LocalSessions().issue(subject)}


def set_limits(
    owner: str,
    *,
    plan: str = DEFAULT_PLAN,
    max_statements: int = DEFAULT_MAX_STATEMENTS,
    max_ocr_pages_daily: int = DEFAULT_MAX_OCR_PAGES_DAILY,
    max_chat_daily: int = DEFAULT_MAX_CHAT_DAILY,
):
    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            """INSERT INTO entitlements(
                   owner, plan, max_statements, max_ocr_pages_daily, max_chat_daily
               ) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(owner) DO UPDATE SET
                   plan = excluded.plan,
                   max_statements = excluded.max_statements,
                   max_ocr_pages_daily = excluded.max_ocr_pages_daily,
                   max_chat_daily = excluded.max_chat_daily""",
            (owner, plan, max_statements, max_ocr_pages_daily, max_chat_daily),
        )


def test_schema_v6_idempotent_and_foreign_keys():
    apply_v6_schema()
    apply_v6_schema()
    with connection() as db:
        tables = {
            row[0]
            for row in db.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        assert {"entitlements", "usage_counters"}.issubset(tables)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO entitlements VALUES ('unknown-owner', 'free_mvp', 10, 10, 10)"
            )
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO usage_counters VALUES ('unknown-owner', '2026-12-30', 'chat', 1)"
            )


def test_get_entitlements_auth_defaults_and_owner_isolation(entitlements_client):
    assert entitlements_client.get(f"{API}/entitlements").status_code == 401
    assert (
        entitlements_client.get(
            f"{API}/entitlements", headers={"Authorization": "Bearer bad"}
        ).status_code
        == 401
    )

    fern_headers = auth(FERN)
    iris_headers = auth(IRIS)
    today = datetime.now(UTC).date().isoformat()

    res = entitlements_client.get(f"{API}/entitlements", headers=fern_headers)
    assert res.status_code == 200
    body = res.json()
    assert body == {
        "plan": DEFAULT_PLAN,
        "limits": {
            "max_statements": DEFAULT_MAX_STATEMENTS,
            "max_ocr_pages_daily": DEFAULT_MAX_OCR_PAGES_DAILY,
            "max_chat_daily": DEFAULT_MAX_CHAT_DAILY,
        },
        "usage": {
            "day": today,
            "statements": 1,
            "ocr_pages": 0,
            "chat": 0,
        },
    }

    assert consume_quota(FERN, "chat", 2) == 2
    assert consume_quota(FERN, "ocr_pages", 3) == 3

    fern_after = entitlements_client.get(f"{API}/entitlements", headers=fern_headers).json()
    assert fern_after["usage"]["chat"] == 2
    assert fern_after["usage"]["ocr_pages"] == 3

    # Iris remains completely isolated from Fern's consumption.
    iris_body = entitlements_client.get(f"{API}/entitlements", headers=iris_headers).json()
    assert iris_body["usage"]["chat"] == 0
    assert iris_body["usage"]["ocr_pages"] == 0


def test_quota_limits_and_429_enforcement(entitlements_client):
    set_limits(FERN, max_statements=2, max_ocr_pages_daily=4, max_chat_daily=2)

    assert consume_quota(FERN, "chat", 1) == 1
    assert consume_quota(FERN, "chat", 1) == 2
    with pytest.raises(HTTPException) as exc_info:
        consume_quota(FERN, "chat", 1)
    assert exc_info.value.status_code == 429

    # Multi-unit OCR check must be atomic: failing request leaves existing count intact.
    assert consume_quota(FERN, "ocr_pages", 2) == 2
    with pytest.raises(HTTPException) as ocr_exc:
        consume_quota(FERN, "ocr_pages", 3)
    assert ocr_exc.value.status_code == 429
    assert consume_quota(FERN, "ocr_pages", 2) == 4

    # Statement cap accounts for existing fixture statement (1) and rejects overflow.
    cap_info = check_statement_cap(FERN, 1)
    assert cap_info == {"used": 1, "limit": 2, "remaining": 1}
    with pytest.raises(HTTPException) as stmt_exc:
        check_statement_cap(FERN, 2)
    assert stmt_exc.value.status_code == 429

    with pytest.raises(ValueError):
        consume_quota(FERN, "unknown_metric", 1)
    with pytest.raises(ValueError):
        consume_quota(FERN, "chat", -1)
    with pytest.raises(ValueError):
        check_statement_cap(FERN, -1)


def test_concurrent_quota_races_never_exceed_cap(entitlements_client):
    cap = 5
    workers = 20
    set_limits(FERN, max_chat_daily=cap, max_ocr_pages_daily=7)
    barrier = Barrier(workers)

    def race_chat(_idx: int) -> tuple[str, int]:
        barrier.wait(timeout=5)
        try:
            count = consume_quota(FERN, "chat", 1)
            return ("ok", count)
        except HTTPException as exc:
            return ("err", exc.status_code)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        results = list(pool.map(race_chat, range(workers)))

    ok_counts = sorted(val for kind, val in results if kind == "ok")
    err_codes = [val for kind, val in results if kind == "err"]
    assert ok_counts == [1, 2, 3, 4, 5]
    assert err_codes == [429] * (workers - cap)

    # Multi-page OCR race: 12 concurrent requests of 2 pages with cap 7 -> at most 3 succeed (6 pages).
    ocr_workers = 12
    ocr_barrier = Barrier(ocr_workers)

    def race_ocr(_idx: int) -> tuple[str, int]:
        ocr_barrier.wait(timeout=5)
        try:
            count = consume_quota(FERN, "ocr_pages", 2)
            return ("ok", count)
        except HTTPException as exc:
            return ("err", exc.status_code)

    with ThreadPoolExecutor(max_workers=ocr_workers) as pool:
        ocr_results = list(pool.map(race_ocr, range(ocr_workers)))

    ocr_ok = sorted(val for kind, val in ocr_results if kind == "ok")
    ocr_err = [val for kind, val in ocr_results if kind == "err"]
    assert ocr_ok == [2, 4, 6]
    assert ocr_err == [429] * (ocr_workers - 3)

    today = datetime.now(UTC).date().isoformat()
    with connection() as db:
        rows = dict(
            db.execute(
                "SELECT metric, count FROM usage_counters WHERE owner=? AND day=?",
                (FERN, today),
            ).fetchall()
        )
    assert rows == {"chat": 5, "ocr_pages": 6}


def test_export_and_deletion_never_blocked_or_metered(entitlements_client):
    set_limits(FERN, max_statements=0, max_ocr_pages_daily=0, max_chat_daily=0)
    fern_headers = auth(FERN)

    with TestClient(main_app) as api:
        exported = api.get(f"{API}/export", headers=fern_headers)
        assert exported.status_code == 200
        convs = exported.json()["conversations"]
        assert len(convs) == 1

        deleted = api.request(
            "DELETE",
            f"{API}/agent/conversations/{convs[0]['id']}",
            headers=fern_headers,
            json={"confirm": True},
        )
        assert deleted.status_code == 204

    with connection() as db:
        assert (
            db.execute("SELECT count(*) FROM usage_counters WHERE owner=?", (FERN,)).fetchone()[0]
            == 0
        )


def test_wired_endpoints_enforce_caps_and_exempt_deletions(entitlements_client):
    from app.fixture_pdf import statement_pdf

    set_limits(FERN, max_statements=1, max_ocr_pages_daily=0, max_chat_daily=1)
    fern_headers = auth(FERN)

    with TestClient(main_app) as api:
        # Fern already has 1 seeded statement, so uploading another hits the cap (429).
        pdf = statement_pdf(FERN, [("Extra", -100)])
        capped_upload = api.post(
            f"{API}/statements/batch",
            headers=fern_headers,
            files=[("files", ("extra.pdf", pdf, "application/pdf"))],
        )
        assert capped_upload.status_code == 429

        # First chat turn succeeds; second exceeds daily chat quota (429).
        first_chat = api.post(
            f"{API}/agent/chat",
            headers=fern_headers,
            json={"message": "What were my expenses in INR?"},
        )
        assert first_chat.status_code == 200
        capped_chat = api.post(
            f"{API}/agent/chat",
            headers=fern_headers,
            json={"message": "What were my expenses in INR?"},
        )
        assert capped_chat.status_code == 429

        # Statement and full-account deletions remain exempt even with zero caps.
        set_limits(FERN, max_statements=0, max_ocr_pages_daily=0, max_chat_daily=0)
        stmt_id = api.get(f"{API}/statements", headers=fern_headers).json()[0]["id"]
        assert (
            api.request(
                "DELETE",
                f"{API}/statements/{stmt_id}",
                headers=fern_headers,
                json={"confirm": True},
            ).status_code
            == 204
        )
        assert (
            api.request(
                "DELETE",
                f"{API}/me/data",
                headers=fern_headers,
                json={"confirm": True},
            ).status_code
            == 204
        )

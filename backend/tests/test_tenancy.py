import os
from hashlib import sha256
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.auth import LocalSessions, digest
from app.db import connection, create_v1, migrate, run_fixture_job
from app.main import app
from app.storage import LocalFiles

BASE = "/api/v1"
COLLECTIONS = ("accounts", "statements", "transactions", "jobs", "agent/conversations")


@pytest.fixture
def client():
    migrate()
    while run_fixture_job():
        pass
    with TestClient(app) as client:
        yield client


def bearer(owner):
    return {"Authorization": "Bearer " + LocalSessions().issue(owner)}


def test_two_sessions_and_private_downloads(client):
    headers = [bearer(name) for name in ("fixture-fern", "fixture-iris")]
    for auth, other in (headers, headers[::-1]):
        owner = client.get(BASE + "/me", headers=auth).json()["subject"]
        foreign_owner = client.get(BASE + "/me", headers=other).json()["subject"]
        exported = client.get(BASE + "/export", headers=auth)
        assert exported.status_code == 200
        assert foreign_owner not in exported.text and "object_key" not in exported.text
        for collection in COLLECTIONS:
            path = BASE + "/" + collection
            rows = client.get(path, headers=auth).json()
            assert rows and rows == exported.json()[collection.split("/")[-1]]
            assert {row["id"] for row in rows}.isdisjoint(
                row["id"] for row in client.get(path, headers=other).json())
            for row in rows:
                detail = path + "/" + row["id"]
                assert client.get(detail, headers=auth).json() == row
                assert client.get(detail, headers=other).status_code == 404
        statement = exported.json()["statements"][0]
        path = BASE + "/statements/" + statement["id"] + "/document"
        pdf = client.get(path, headers=auth)
        assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
        assert "no-store" in pdf.headers["cache-control"] and "attachment" in pdf.headers["content-disposition"]
        assert pdf.content.startswith(b"%PDF") and owner.encode() in pdf.content
        assert sha256(pdf.content).hexdigest() == statement["checksum"]
        assert client.get(path, headers=other).status_code == 404
        assert client.get(path).status_code == 401


def test_all_private_routes_require_live_session(client):
    token = LocalSessions().issue("fixture-fern")
    with connection() as db, db:
        assert db.execute("SELECT digest FROM sessions").fetchone() == (digest(token),)
        db.execute("UPDATE sessions SET expires_at=unixepoch()")
    protected = [(p, method) for p, operations in client.get("/openapi.json").json()["paths"].items()
                 if p.startswith(BASE) for method in operations if method in ("get", "delete", "post")]
    for path, method in protected:
        for raw in ("", "Basic demo", "Bearer malformed", "Bearer " + "x"*43, "Bearer " + token):
            headers = {"X-Owner-Id": "fixture-fern"}
            if raw:
                headers["Authorization"] = raw
            response = client.request(method, path.replace("{item}", "missing") + "?owner_id=fixture-fern",
                                      headers=headers, json={"confirm": True})
            assert response.status_code == 401, (method, path)
            assert response.headers["www-authenticate"] == "Bearer"
    fern = bearer("fixture-fern")
    iris = bearer("fixture-iris")
    assert client.delete(BASE + "/session", headers=fern).status_code == 204
    assert client.get(BASE + "/me", headers=fern).status_code == 401
    assert client.get(BASE + "/me", headers=iris).status_code == 200


def test_confirmed_delete_is_owner_scoped(client):
    fern, iris = bearer("fixture-fern"), bearer("fixture-iris")
    path = BASE + "/agent/conversations"
    item = client.get(path, headers=fern).json()[0]["id"]
    detail = path + "/" + item
    assert client.request("DELETE", detail, headers=iris, json={"confirm": True}).status_code == 404
    assert client.request("DELETE", detail, headers=fern, json={"confirm": False}).status_code == 422
    assert client.get(detail, headers=fern).status_code == 200
    assert client.request("DELETE", detail, headers=fern, json={"confirm": True}).status_code == 204
    assert client.get(BASE + "/export", headers=fern).json()["conversations"] == []
    migrate()
    assert client.get(detail, headers=fern).status_code == 404
    assert len(client.get(path, headers=iris).json()) == 1


def test_private_files_fail_closed(client):
    auth = bearer("fixture-fern")
    with connection() as db:
        item, key = db.execute("SELECT id,object_key FROM statements WHERE owner='fixture-fern'").fetchone()
    path = LocalFiles().path("fixture-fern", key)
    assert path.stat().st_mode & 0o077 == 0
    assert path.parent.stat().st_mode & 0o077 == 0
    assert client.get(BASE + "/statements/" + key + "/document", headers=auth).status_code == 404
    assert client.get("/originals/fixture-fern/" + key).status_code == 404
    with pytest.raises(ValueError):
        LocalFiles().path("fixture-fern", "../other")
    path.write_bytes(b"damaged")
    url = BASE + "/statements/" + item + "/document"
    assert client.get(url, headers=auth).status_code == 503
    path.unlink()
    assert client.get(url, headers=auth).status_code == 503
    migrate()
    assert client.get(url, headers=auth).status_code == 200


def test_preserves_populated_v1_and_replays_migration():
    with connection() as db, db:
        create_v1(db)
        db.execute("PRAGMA user_version=1")
    assert run_fixture_job()
    with connection() as db, db:
        db.execute("UPDATE ledger SET label='Retained fixture row' WHERE id='fixture-fern-1'")
    migrate()
    token = LocalSessions().issue("fixture-fern")
    with connection() as db:
        original_keys = db.execute("SELECT object_key FROM statements ORDER BY owner").fetchall()
    migrate()
    with connection() as db:
        assert db.execute("PRAGMA user_version").fetchone() == (6,)
        assert db.execute("SELECT label FROM ledger WHERE id='fixture-fern-1'").fetchone() == ("Retained fixture row",)
        assert db.execute("SELECT object_key FROM statements ORDER BY owner").fetchall() == original_keys
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    assert LocalSessions().resolve(token).subject == "fixture-fern"
    assert len(list((Path(os.environ["LOCAL_DB_PATH"]).parent / "originals").glob("*/*"))) == 2

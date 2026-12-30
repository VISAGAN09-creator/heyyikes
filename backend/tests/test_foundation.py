import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from app.auth import LocalSessions
from app.db import connection, migrate, run_fixture_job
from app.main import app


@pytest.mark.parametrize("key,value", [("APP_ENV","production"), ("AUTH_MODE","catalyst"),
                                       ("DATA_MODE","real"), ("LLM_PROVIDER","openai")])
def test_refuses_unsafe_modes(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(RuntimeError), TestClient(app):
        pass


def test_seeding_and_scoping():
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/readyz").status_code == 503
        migrate()
        assert client.get("/readyz").status_code == 200
        client.headers["Authorization"] = "Bearer " + LocalSessions().issue("fixture-fern")
        assert client.get("/api/v1/overview").status_code == 503
        with ThreadPoolExecutor(2) as pool:
            assert list(pool.map(lambda _: run_fixture_job(), range(2))) == [True, True]
        migrate()
        assert not run_fixture_job()
        for subject, expected, count in [("fixture-fern","2358510",3), ("fixture-iris","3685000",2)]:
            client.headers["Authorization"] = "Bearer " + LocalSessions().issue(subject)
            data = client.get("/api/v1/overview?owner_id=someone", headers={"X-Owner-Id":"someone"}).json()
            assert data["net_minor"] == expected and len(data["entries"]) == count
            assert all(r["id"].startswith(subject + "-") for r in data["entries"])
        with connection() as db, db:
            db.execute("UPDATE ledger SET minor=9007199254740993 WHERE id='fixture-iris-1'")
        assert client.get("/api/v1/overview").json()["net_minor"] == str(9007199254740993 - 15000)


def test_rollback_on_interruption():
    migrate()
    with connection() as db:
        db.execute("""CREATE TRIGGER interrupt BEFORE UPDATE ON jobs
            BEGIN SELECT RAISE(ABORT, 'simulated interruption'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        run_fixture_job()
    with connection() as db:
        assert db.execute("SELECT count(*) FROM ledger").fetchone() == (0,)
        db.execute("DROP TRIGGER interrupt")
    assert run_fixture_job()

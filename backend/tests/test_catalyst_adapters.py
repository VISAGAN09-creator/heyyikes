"""Tests for fail-closed Catalyst adapters, owner-scoped queries, and schema.json validity."""
from __future__ import annotations

import json
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.catalyst_adapters import (
    ZCQL_MAX_LIMIT,
    CatalystAuthVerifier,
    CatalystConfig,
    CatalystDataStoreRepository,
    CatalystJobPool,
    CatalystStratusFiles,
    validate_production_config,
)
from app.repository import Collection

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "infrastructure" / "catalyst" / "schema.json"

EXPECTED_TABLES = {
    "Profiles",
    "Accounts",
    "Statements",
    "Imports",
    "Movements",
    "SourceRows",
    "ImportAudit",
    "Overrides",
    "MerchantRules",
    "ConfirmedTransfers",
    "Conversations",
    "AgentMessages",
    "Entitlements",
    "UsageCounters",
}


def _cloud_env(monkeypatch, **overrides):
    base = {
        "APP_ENV": "development",
        "DATA_MODE": "synthetic",
        "AUTH_MODE": "catalyst",
        "STORAGE_PROVIDER": "catalyst",
        "REPOSITORY_PROVIDER": "catalyst",
        "JOB_PROVIDER": "catalyst",
        "LLM_PROVIDER": "mock",
        "ALLOWED_ORIGINS": "https://heyyikes-dev.catalystserverless.in",
        "CATALYST_PROJECT_ID": "113264000000025001",
        "CATALYST_ENVIRONMENT": "Development",
        "CATALYST_REGION": "IN",
        "CATALYST_STRATUS_BUCKET": "heyyikes-dev-originals-113264000000025001",
        "CATALYST_JOB_POOL_ID": "pool-dev-ocr-1",
    }
    base.update(overrides)
    for key, value in base.items():
        monkeypatch.setenv(key, value)


class _FakeBucket:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def put_object(self, path: str, data: bytes, **_kwargs):
        self.objects[path] = data

    def get_object(self, path: str) -> bytes:
        if path not in self.objects:
            raise FileNotFoundError(path)
        return self.objects[path]

    def delete_object(self, path: str) -> bool:
        return self.objects.pop(path, None) is not None


class _FakeJobScheduling:
    def __init__(self):
        self.jobs: dict[str, dict] = {}
        self._seq = 0

    def submit_job(self, payload: dict) -> dict:
        self._seq += 1
        job_id = f"job-{self._seq}"
        self.jobs[job_id] = {"job_id": job_id, "status": "queued", "params": dict(payload["params"])}
        return {"job_id": job_id, "status": "queued"}

    def get_job(self, _pool_id: str, job_id: str) -> dict | None:
        return self.jobs.get(job_id)


class _FakeZCQL:
    def __init__(self, handler):
        self.handler = handler
        self.queries: list[str] = []

    def execute_zcql_query(self, query: str) -> list[dict]:
        self.queries.append(query)
        return self.handler(query)


class _FakeAuth:
    def __init__(self, user_payload: dict | None = None, *, support_revoke: bool = True):
        self.user_payload = user_payload
        self.revoked: list[str] = []
        if support_revoke:
            self.revoke_token = self._revoke_token

    def get_current_user(self):
        return self.user_payload

    def _revoke_token(self, token: str):
        self.revoked.append(token)


def _fake_sdk(*, auth=None, zcql=None, bucket=None, job_scheduling=None):
    stratus_ns = SimpleNamespace(bucket=lambda _name: bucket)
    app = SimpleNamespace(
        authentication=lambda: auth,
        zcql=lambda: zcql,
        stratus=lambda: stratus_ns,
        job_scheduling=lambda: job_scheduling,
    )
    return SimpleNamespace(initialize=lambda **_kwargs: app)


def test_fail_closed_when_config_or_sdk_absent(monkeypatch):
    # Default conftest sets APP_ENV=local, which must fail closed for Catalyst adapters.
    with pytest.raises(RuntimeError, match="APP_ENV=local"):
        CatalystAuthVerifier()

    # Missing required Catalyst env vars must fail closed.
    _cloud_env(monkeypatch, CATALYST_PROJECT_ID="", CATALYST_STRATUS_BUCKET="", CATALYST_JOB_POOL_ID="")
    with pytest.raises(RuntimeError, match="CATALYST_PROJECT_ID"):
        CatalystAuthVerifier()

    _cloud_env(monkeypatch, CATALYST_STRATUS_BUCKET="", CATALYST_JOB_POOL_ID="")
    cfg = CatalystConfig.from_env()
    assert cfg.project_id == "113264000000025001"
    # Even with base Catalyst env vars set, missing zcatalyst_sdk must fail closed (no SQLite/disk fallback).
    with pytest.raises(RuntimeError, match="zcatalyst_sdk"):
        CatalystAuthVerifier()
    with pytest.raises(RuntimeError, match="zcatalyst_sdk"):
        CatalystDataStoreRepository("user_fern")

    # Missing bucket/job pool fail closed even before SDK lookup.
    with pytest.raises(RuntimeError, match="CATALYST_STRATUS_BUCKET"):
        CatalystStratusFiles()
    with pytest.raises(RuntimeError, match="CATALYST_JOB_POOL_ID"):
        CatalystJobPool()


def test_production_config_fail_closed(monkeypatch):
    _cloud_env(
        monkeypatch,
        APP_ENV="production",
        DATA_MODE="cloud",
        LLM_PROVIDER="openai",
        ALLOWED_ORIGINS="https://app.heyyikes.in",
    )
    cfg = validate_production_config()
    assert cfg.project_id == "113264000000025001"

    for bad_key, bad_val in (
        ("DATA_MODE", "synthetic"),
        ("AUTH_MODE", "local_test"),
        ("STORAGE_PROVIDER", "local"),
        ("REPOSITORY_PROVIDER", "sqlite"),
        ("JOB_PROVIDER", "local"),
        ("LLM_PROVIDER", "mock"),
        ("ALLOWED_ORIGINS", "*"),
        ("ALLOWED_ORIGINS", "http://localhost:3000"),
        ("CATALYST_PROJECT_ID", ""),
    ):
        params = {
            "APP_ENV": "production",
            "DATA_MODE": "cloud",
            "LLM_PROVIDER": "openai",
            "ALLOWED_ORIGINS": "https://app.heyyikes.in",
            bad_key: bad_val,
        }
        _cloud_env(monkeypatch, **params)
        with pytest.raises(RuntimeError):
            validate_production_config()


def test_auth_verifier_owner_isolation_and_fail_closed(monkeypatch):
    _cloud_env(monkeypatch)
    future = 4_102_444_800  # 2100-01-01
    token = "valid_bearer_token_0123456789abcdef"

    # Active verified user resolves to immutable user_id.
    auth = _FakeAuth({"user_id": "cat-user-101", "status": "ACTIVE", "email_verified": True, "expires_at": future})
    verifier = CatalystAuthVerifier(sdk=_fake_sdk(auth=auth))
    session = verifier.resolve(token)
    assert session is not None and session.subject == "cat-user-101" and session.expires_at == future

    # Malformed / guest / unverified / expired sessions fail closed to None.
    assert verifier.resolve("short") is None
    assert verifier.resolve("bad token with spaces 123456") is None
    for bad_user in (
        None,
        {"user_id": "cat-user-101", "status": "DISABLED", "expires_at": future},
        {"user_id": "cat-user-101", "is_guest": True, "expires_at": future},
        {"user_id": "cat-user-101", "email_verified": False, "expires_at": future},
        {"user_id": "cat-user-101", "status": "ACTIVE", "expires_at": 1000},
        {"status": "ACTIVE", "expires_at": future},
    ):
        bad_verifier = CatalystAuthVerifier(sdk=_fake_sdk(auth=_FakeAuth(bad_user)))
        assert bad_verifier.resolve(token) is None

    verifier.revoke(token)
    assert auth.revoked == [token]

    # Missing SDK revocation support must fail closed rather than silently succeeding.
    no_revoke_verifier = CatalystAuthVerifier(sdk=_fake_sdk(auth=_FakeAuth(support_revoke=False)))
    with pytest.raises(RuntimeError, match="revocation"):
        no_revoke_verifier.revoke(token)


def test_datastore_repository_owner_scoped_queries_and_pagination(monkeypatch):
    _cloud_env(monkeypatch)
    zcql = _FakeZCQL(lambda _q: [])
    repo = CatalystDataStoreRepository("user_fern", sdk=_fake_sdk(zcql=zcql))

    # Rejects unsafe owner or item IDs (prevents ZCQL injection).
    with pytest.raises(ValueError):
        CatalystDataStoreRepository("user' OR '1'='1", sdk=_fake_sdk(zcql=zcql))
    with pytest.raises(ValueError):
        repo.build_select_query("Accounts", ("owner_id", "public_id"), item="id' OR 1=1--")
    with pytest.raises(ValueError):
        repo.build_select_query("UnknownTable", ("owner_id",))
    with pytest.raises(ValueError):
        repo.build_select_query("Accounts", ("owner_id",), limit=ZCQL_MAX_LIMIT + 1)

    q_all = repo.build_select_query("Movements", ("owner_id", "public_id", "minor"))
    assert "WHERE owner_id = 'user_fern'" in q_all
    assert f"LIMIT 0, {ZCQL_MAX_LIMIT}" in q_all

    q_one = repo.build_select_query("Accounts", ("owner_id", "public_id", "currency"), item="acc_1")
    assert "WHERE owner_id = 'user_fern' AND public_id = 'acc_1'" in q_one

    # Pagination across >300 rows and exact stringification of BigInt minor/balance.
    page1 = [
        {
            "Movements": {
                "owner_id": "user_fern",
                "public_id": f"tx-{i:03d}",
                "label": "Coffee",
                "minor": -1500,
                "date": "2026-12-01",
                "account_id": "acc-1",
                "reference": f"REF{i}",
                "value_date": None,
                "balance": 9007199254740993,
            }
        }
        for i in range(ZCQL_MAX_LIMIT)
    ]
    page2 = [
        {
            "Movements": {
                "owner_id": "user_fern",
                "public_id": "tx-300",
                "label": "Salary",
                "minor": 500000,
                "date": "2026-12-02",
                "account_id": "acc-1",
                "reference": "REF300",
                "value_date": None,
                "balance": 9007199255240993,
            }
        }
    ]
    paged_zcql = _FakeZCQL(lambda q: page1 if "LIMIT 0, 300" in q else page2)
    paged_repo = CatalystDataStoreRepository("user_fern", sdk=_fake_sdk(zcql=paged_zcql))
    txs = paged_repo.records(Collection.TRANSACTIONS)
    assert len(txs) == ZCQL_MAX_LIMIT + 1
    assert txs[0]["balance"] == "9007199254740993"
    assert "owner_id" not in txs[0]
    assert all("owner_id = 'user_fern'" in q for q in paged_zcql.queries)

    # Cross-tenant row returned by a buggy SDK must fail closed.
    leaked_zcql = _FakeZCQL(lambda _q: [{"Accounts": {"owner_id": "user_iris", "public_id": "acc-x", "currency": "INR"}}])
    leaked_repo = CatalystDataStoreRepository("user_fern", sdk=_fake_sdk(zcql=leaked_zcql))
    with pytest.raises(RuntimeError, match="Cross-tenant"):
        leaked_repo.records(Collection.ACCOUNTS)

    # Conversation deletion scopes both AgentMessages and Conversations to self.owner.
    conv_zcql = _FakeZCQL(
        lambda q: [{"Conversations": {"owner_id": "user_fern", "public_id": "c-1", "title": "Notes"}}]
        if q.startswith("SELECT")
        else []
    )
    conv_repo = CatalystDataStoreRepository("user_fern", sdk=_fake_sdk(zcql=conv_zcql))
    assert conv_repo.delete_conversation("c-1") is True
    assert "DELETE FROM AgentMessages WHERE owner_id = 'user_fern' AND conversation_id = 'c-1'" in conv_zcql.queries
    assert "DELETE FROM Conversations WHERE owner_id = 'user_fern' AND public_id = 'c-1'" in conv_zcql.queries


def test_stratus_files_and_job_pool_owner_scoping(monkeypatch):
    _cloud_env(monkeypatch)
    bucket = _FakeBucket()
    jobs = _FakeJobScheduling()
    sdk = _fake_sdk(bucket=bucket, job_scheduling=jobs)

    files = CatalystStratusFiles(sdk=sdk)
    key = "a" * 32
    payload = b"%PDF-1.4 synthetic"
    checksum = sha256(payload).hexdigest()

    files.put("user_fern", key, payload)
    assert f"originals/user_fern/{key}" in bucket.objects
    assert files.read("user_fern", key, checksum) == payload

    with pytest.raises(ValueError):
        files.object_path("../other", key)
    with pytest.raises(ValueError):
        files.object_path("user_fern", "not-hex")
    with pytest.raises(OSError, match="checksum"):
        files.read("user_fern", key, "0" * 64)
    assert files.delete("user_fern", key) is True

    pool = CatalystJobPool(sdk=sdk)
    submitted = pool.enqueue_import("user_fern", "stmt-1", key)
    assert submitted["status"] == "queued"
    assert pool.get_job_status("user_fern", submitted["job_id"])["statement_id"] == "stmt-1"
    # Cross-tenant job lookup must return None.
    assert pool.get_job_status("user_iris", submitted["job_id"]) is None


def test_catalyst_schema_json_structural_validity():
    assert SCHEMA_PATH.exists(), "infrastructure/catalyst/schema.json must exist"
    spec = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    assert spec["project_id"] == "113264000000025001"
    assert spec["environment"] == "Development"
    assert spec["region"] == "IN"
    assert spec["idempotent"] is True

    tables = spec["tables"]
    assert {t["table_name"] for t in tables} == EXPECTED_TABLES

    allowed_types = {"Var Char", "Text", "Int", "BigInt", "Boolean", "Date", "DateTime"}
    for table in tables:
        name = table["table_name"]
        assert table["idempotent_key"] == "table_name"
        scope = table["scope"]
        assert scope["mode"] == "owner_scoped", name
        assert scope["owner_column"] == "owner_id", name
        assert scope["direct_client_access"] == "deny", name

        cols = {c["name"]: c for c in table["columns"]}
        assert "owner_id" in cols, name
        assert cols["owner_id"]["is_mandatory"] is True, name
        assert cols["owner_id"]["is_search_indexed"] is True, name
        assert table["indexes"], name

        for col in table["columns"]:
            assert col["data_type"] in allowed_types, (name, col["name"])
            if col["data_type"] == "Var Char":
                assert 1 <= col["max_length"] <= 255, (name, col["name"])

    movements_cols = {c["name"]: c for c in next(t for t in tables if t["table_name"] == "Movements")["columns"]}
    assert movements_cols["minor"]["data_type"] == "BigInt"
    assert movements_cols["balance"]["data_type"] == "BigInt"

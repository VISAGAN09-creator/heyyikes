"""Typed Catalyst cloud adapters matching local auth, repository, storage, and job interfaces.

All adapters fail closed with RuntimeError when required Catalyst configuration or the
official ``zcatalyst_sdk`` package is absent, enforce strict owner scoping on every
operation, and never fall back silently to local SQLite or local disk storage.
"""
from __future__ import annotations

import importlib
import os
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Protocol

from .auth import Session
from .repository import Collection

_OWNER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_TOKEN_RE = re.compile(r"^[A-Za-z0-9._~+/-]{16,4096}={0,2}$")

ZCQL_MAX_LIMIT = 300

_PROHIBITED_PROD_SETTINGS: dict[str, frozenset[str]] = {
    "DATA_MODE": frozenset({"synthetic"}),
    "AUTH_MODE": frozenset({"local_test"}),
    "STORAGE_PROVIDER": frozenset({"local"}),
    "REPOSITORY_PROVIDER": frozenset({"sqlite"}),
    "JOB_PROVIDER": frozenset({"local"}),
    "LLM_PROVIDER": frozenset({"mock"}),
}

_TABLE_COLUMNS: dict[str, tuple[str, ...]] = {
    "Accounts": ("owner_id", "public_id", "currency"),
    "Statements": ("owner_id", "public_id", "account_id", "object_key", "checksum", "status"),
    "Imports": ("owner_id", "public_id", "account_id", "object_key", "checksum", "status"),
    "Movements": (
        "owner_id",
        "public_id",
        "label",
        "minor",
        "date",
        "account_id",
        "reference",
        "value_date",
        "balance",
    ),
    "Conversations": ("owner_id", "public_id", "title"),
    "AgentMessages": ("owner_id", "conversation_id", "sequence_no", "role", "content", "created_at"),
}


def _validate_owner(owner: str) -> str:
    if not isinstance(owner, str) or not _OWNER_RE.fullmatch(owner):
        raise ValueError("Invalid owner identifier")
    return owner


def _validate_id(value: str, label: str = "record identifier") -> str:
    if not isinstance(value, str) or not _SAFE_ID_RE.fullmatch(value):
        raise ValueError(f"Invalid {label}")
    return value


def _load_catalyst_sdk(sdk: Any | None = None) -> Any:
    if sdk is not None:
        return sdk
    try:
        return importlib.import_module("zcatalyst_sdk")
    except ImportError as exc:
        raise RuntimeError(
            "Official zcatalyst_sdk is unavailable; refusing silent local fallback"
        ) from exc


@dataclass(frozen=True)
class CatalystConfig:
    """Validated Catalyst runtime configuration (never falls back to local mode)."""

    app_env: str
    project_id: str
    environment: str
    region: str
    stratus_bucket: str = ""
    job_pool_id: str = ""
    project_domain: str = ""

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        require_bucket: bool = False,
        require_job_pool: bool = False,
    ) -> CatalystConfig:
        source = os.environ if env is None else env
        app_env = (source.get("APP_ENV") or "").strip()
        if app_env == "local":
            raise RuntimeError("Catalyst adapters cannot initialize when APP_ENV=local")

        if app_env == "production":
            for key, forbidden in _PROHIBITED_PROD_SETTINGS.items():
                val = (source.get(key) or "").strip()
                if not val or val in forbidden:
                    raise RuntimeError(
                        f"Production configuration failed closed: {key}={val!r} is prohibited"
                    )
            origins = (source.get("ALLOWED_ORIGINS") or "").strip()
            if not origins or "*" in origins or "localhost" in origins or "127.0.0.1" in origins:
                raise RuntimeError(
                    "Production configuration failed closed: invalid ALLOWED_ORIGINS"
                )

        required = ["CATALYST_PROJECT_ID", "CATALYST_ENVIRONMENT", "CATALYST_REGION"]
        if require_bucket:
            required.append("CATALYST_STRATUS_BUCKET")
        if require_job_pool:
            required.append("CATALYST_JOB_POOL_ID")

        missing = [name for name in required if not (source.get(name) or "").strip()]
        if missing:
            raise RuntimeError(
                f"Missing required Catalyst configuration: {', '.join(missing)}"
            )

        environment = source["CATALYST_ENVIRONMENT"].strip()
        if environment.lower() == "local":
            raise RuntimeError("CATALYST_ENVIRONMENT must not be 'local'")

        return cls(
            app_env=app_env or environment.lower(),
            project_id=source["CATALYST_PROJECT_ID"].strip(),
            environment=environment,
            region=source["CATALYST_REGION"].strip(),
            stratus_bucket=(source.get("CATALYST_STRATUS_BUCKET") or "").strip(),
            job_pool_id=(source.get("CATALYST_JOB_POOL_ID") or "").strip(),
            project_domain=(source.get("CATALYST_PROJECT_DOMAIN") or "").strip(),
        )


def validate_production_config(env: Mapping[str, str] | None = None) -> CatalystConfig:
    """Fail-closed validator for production deployments."""
    source = os.environ if env is None else env
    if (source.get("APP_ENV") or "").strip() != "production":
        raise RuntimeError("validate_production_config requires APP_ENV=production")
    return CatalystConfig.from_env(source, require_bucket=True, require_job_pool=True)


class JobPool(Protocol):
    def enqueue_import(self, owner: str, statement_id: str, object_key: str) -> dict[str, Any]: ...
    def get_job_status(self, owner: str, job_id: str) -> dict[str, Any] | None: ...


class CatalystAuthVerifier:
    """Request/token verifier backed by the official Catalyst Authentication SDK."""

    def __init__(self, config: CatalystConfig | None = None, sdk: Any | None = None):
        self.config = config or CatalystConfig.from_env()
        self._sdk = _load_catalyst_sdk(sdk)

    def resolve(self, token: str) -> Session | None:
        if not isinstance(token, str) or not _TOKEN_RE.fullmatch(token):
            return None
        try:
            app = self._sdk.initialize(
                headers={"Authorization": f"Bearer {token}"},
                project_id=self.config.project_id,
                environment=self.config.environment,
            )
            auth = app.authentication()
            user = auth.get_current_user()
        except Exception:  # noqa: BLE001 - fail closed on Catalyst SDK verification errors
            return None

        if not isinstance(user, Mapping):
            return None
        status = str(user.get("status", "")).upper()
        if status and status != "ACTIVE":
            return None
        if user.get("is_guest") is True:
            return None
        if user.get("email_verified") is False:
            return None

        subject = user.get("user_id")
        if not subject or not _OWNER_RE.fullmatch(str(subject)):
            return None

        try:
            expires_at = int(user["expires_at"])
        except (KeyError, TypeError, ValueError):
            return None

        if expires_at <= int(time.time()):
            return None
        return Session(subject=str(subject), expires_at=expires_at)

    def revoke(self, token: str) -> None:
        if not isinstance(token, str) or not _TOKEN_RE.fullmatch(token):
            return
        app = self._sdk.initialize(
            headers={"Authorization": f"Bearer {token}"},
            project_id=self.config.project_id,
            environment=self.config.environment,
        )
        auth = app.authentication()
        revoke_fn = getattr(auth, "revoke_token", None) or getattr(auth, "sign_out", None)
        if revoke_fn is None:
            raise RuntimeError("Catalyst authentication SDK does not expose session revocation")
        revoke_fn(token)


class CatalystDataStoreRepository:
    """Owner-scoped Catalyst Data Store repository matching Repository protocol."""

    def __init__(self, owner: str, config: CatalystConfig | None = None, sdk: Any | None = None):
        self.owner = _validate_owner(owner)
        self.config = config or CatalystConfig.from_env()
        self._sdk = _load_catalyst_sdk(sdk)

    def _app(self) -> Any:
        return self._sdk.initialize(
            project_id=self.config.project_id,
            environment=self.config.environment,
        )

    def build_select_query(
        self,
        table: str,
        columns: tuple[str, ...],
        item: str | None = None,
        *,
        limit: int = ZCQL_MAX_LIMIT,
        offset: int = 0,
        id_column: str = "public_id",
        order_by: str = "ROWID",
    ) -> str:
        """Build a strict allowlisted ZCQL SELECT query scoped to ``self.owner``."""
        if table not in _TABLE_COLUMNS:
            raise ValueError(f"Unsupported Data Store table: {table}")
        allowed = set(_TABLE_COLUMNS[table]) | {"ROWID"}
        if not columns or not all(col in allowed for col in columns):
            raise ValueError(f"Unsupported column selection for table {table}")
        if id_column not in allowed:
            raise ValueError(f"Unsupported identifier column for table {table}")
        if order_by not in allowed:
            raise ValueError(f"Unsupported order column for table {table}")
        if not 1 <= limit <= ZCQL_MAX_LIMIT:
            raise ValueError(f"ZCQL limit must be between 1 and {ZCQL_MAX_LIMIT}")
        if offset < 0:
            raise ValueError("ZCQL offset must be non-negative")

        where = f"owner_id = '{self.owner}'"
        if item is not None:
            safe_item = _validate_id(item)
            where += f" AND {id_column} = '{safe_item}'"
        col_sql = ", ".join(columns)
        return (
            f"SELECT {col_sql} FROM {table} WHERE {where} "
            f"ORDER BY {order_by} LIMIT {offset}, {limit}"
        )

    def build_delete_query(self, table: str, item: str, *, id_column: str = "public_id") -> str:
        """Build a strict owner-scoped ZCQL DELETE statement."""
        if table not in _TABLE_COLUMNS:
            raise ValueError(f"Unsupported Data Store table: {table}")
        allowed = set(_TABLE_COLUMNS[table]) | {"ROWID"}
        if id_column not in allowed:
            raise ValueError(f"Unsupported identifier column for table {table}")
        safe_item = _validate_id(item)
        return f"DELETE FROM {table} WHERE owner_id = '{self.owner}' AND {id_column} = '{safe_item}'"

    def _run_zcql(self, query: str) -> list[dict[str, Any]]:
        zcql = self._app().zcql()
        raw_rows = zcql.execute_zcql_query(query)
        normalized: list[dict[str, Any]] = []
        for entry in raw_rows or []:
            if not isinstance(entry, Mapping):
                continue
            # Catalyst ZCQL wraps fields by table name ({Table: {col: val}}) or returns flat dicts.
            if len(entry) == 1 and isinstance(next(iter(entry.values())), Mapping):
                row = dict(next(iter(entry.values())))
            else:
                row = dict(entry)
            if row.get("owner_id") != self.owner:
                raise RuntimeError("Cross-tenant Data Store row rejected")
            normalized.append(row)
        return normalized

    def _fetch_all(
        self,
        table: str,
        columns: tuple[str, ...],
        item: str | None = None,
        *,
        id_column: str = "public_id",
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        offset = 0
        while True:
            query = self.build_select_query(
                table,
                columns,
                item=item,
                limit=ZCQL_MAX_LIMIT,
                offset=offset,
                id_column=id_column,
            )
            page = self._run_zcql(query)
            rows.extend(page)
            if item is not None or len(page) < ZCQL_MAX_LIMIT:
                break
            offset += ZCQL_MAX_LIMIT
        return rows

    def records(self, kind: Collection, item: str | None = None) -> list[dict]:
        if kind == Collection.ACCOUNTS:
            rows = self._fetch_all("Accounts", _TABLE_COLUMNS["Accounts"], item=item)
            return [{"id": r["public_id"], "currency": r["currency"]} for r in rows]

        if kind == Collection.STATEMENTS:
            stmt_rows = self._fetch_all("Statements", _TABLE_COLUMNS["Statements"], item=item)
            imp_rows = self._fetch_all("Imports", _TABLE_COLUMNS["Imports"], item=item)
            combined = [
                {
                    "id": r["public_id"],
                    "account_id": r.get("account_id"),
                    "checksum": r["checksum"],
                    "status": r.get("status") or "fixture",
                }
                for r in (*stmt_rows, *imp_rows)
            ]
            return sorted(combined, key=lambda row: str(row["id"]))

        if kind == Collection.TRANSACTIONS:
            rows = self._fetch_all("Movements", _TABLE_COLUMNS["Movements"], item=item)
            return [
                {
                    "id": r["public_id"],
                    "label": r["label"],
                    "minor": str(r["minor"]),
                    "date": r.get("date"),
                    "account_id": r.get("account_id"),
                    "reference": r.get("reference"),
                    "value_date": r.get("value_date"),
                    "balance": str(r["balance"]) if r.get("balance") is not None else None,
                }
                for r in rows
            ]

        if kind == Collection.JOBS:
            rows = self._fetch_all("Imports", _TABLE_COLUMNS["Imports"], item=item)
            return [
                {
                    "id": r["public_id"],
                    "done": r.get("status") in ("ready", "rejected", "failed"),
                    "status": r.get("status") or "queued",
                }
                for r in rows
            ]

        if kind == Collection.CONVERSATIONS:
            rows = self._fetch_all("Conversations", _TABLE_COLUMNS["Conversations"], item=item)
            return [{"id": r["public_id"], "title": r["title"]} for r in rows]

        raise ValueError(f"Unsupported collection: {kind}")

    def export(self) -> dict:
        return {kind.value: self.records(kind) for kind in Collection}

    def document(self, item: str) -> tuple[str, str, bytes | None] | None:
        safe_item = _validate_id(item)
        for table in ("Statements", "Imports"):
            rows = self._fetch_all(table, _TABLE_COLUMNS[table], item=safe_item)
            if rows:
                row = rows[0]
                return (str(row["object_key"]), str(row["checksum"]), None)
        return None

    def delete_conversation(self, item: str) -> bool:
        safe_item = _validate_id(item)
        existing = self._fetch_all("Conversations", _TABLE_COLUMNS["Conversations"], item=safe_item)
        if not existing:
            return False
        zcql = self._app().zcql()
        zcql.execute_zcql_query(
            self.build_delete_query("AgentMessages", safe_item, id_column="conversation_id")
        )
        zcql.execute_zcql_query(self.build_delete_query("Conversations", safe_item))
        return True


class CatalystStratusFiles:
    """Private owner-scoped PDF object storage adapter using Catalyst Stratus."""

    def __init__(self, config: CatalystConfig | None = None, sdk: Any | None = None):
        self.config = config or CatalystConfig.from_env(require_bucket=True)
        if not self.config.stratus_bucket:
            raise RuntimeError("Missing required Catalyst configuration: CATALYST_STRATUS_BUCKET")
        self._sdk = _load_catalyst_sdk(sdk)

    def object_path(self, owner: str, key: str) -> str:
        safe_owner = _validate_owner(owner)
        if not isinstance(key, str) or not _HEX32_RE.fullmatch(key):
            raise ValueError("Invalid private object identifier")
        return f"originals/{safe_owner}/{key}"

    def _bucket(self) -> Any:
        app = self._sdk.initialize(
            project_id=self.config.project_id,
            environment=self.config.environment,
        )
        return app.stratus().bucket(self.config.stratus_bucket)

    def put(self, owner: str, key: str, data: bytes) -> None:
        if not isinstance(data, (bytes, bytearray)) or not data:
            raise ValueError("Private object payload must be non-empty bytes")
        path = self.object_path(owner, key)
        self._bucket().put_object(path, bytes(data), content_type="application/pdf")

    def read(self, owner: str, key: str, checksum: str) -> bytes:
        if not isinstance(checksum, str) or not _HEX64_RE.fullmatch(checksum):
            raise ValueError("Invalid SHA-256 checksum")
        path = self.object_path(owner, key)
        raw = self._bucket().get_object(path)
        data = raw.read() if hasattr(raw, "read") else bytes(raw)
        if sha256(data).hexdigest() != checksum:
            raise OSError("Private object checksum mismatch")
        return data

    def delete(self, owner: str, key: str) -> bool:
        path = self.object_path(owner, key)
        result = self._bucket().delete_object(path)
        return bool(result is None or result)


class CatalystJobPool:
    """Owner-scoped asynchronous Catalyst Job Pool adapter for ingestion/OCR jobs."""

    def __init__(self, config: CatalystConfig | None = None, sdk: Any | None = None):
        self.config = config or CatalystConfig.from_env(require_job_pool=True)
        if not self.config.job_pool_id:
            raise RuntimeError("Missing required Catalyst configuration: CATALYST_JOB_POOL_ID")
        self._sdk = _load_catalyst_sdk(sdk)

    def _job_scheduling(self) -> Any:
        app = self._sdk.initialize(
            project_id=self.config.project_id,
            environment=self.config.environment,
        )
        return app.job_scheduling()

    def enqueue_import(self, owner: str, statement_id: str, object_key: str) -> dict[str, Any]:
        safe_owner = _validate_owner(owner)
        safe_statement = _validate_id(statement_id, "statement identifier")
        if not isinstance(object_key, str) or not _HEX32_RE.fullmatch(object_key):
            raise ValueError("Invalid private object identifier")

        payload = {
            "pool_id": self.config.job_pool_id,
            "target_name": "heyyikes_ocr_worker",
            "params": {
                "owner_id": safe_owner,
                "statement_id": safe_statement,
                "object_key": object_key,
            },
        }
        submitted = self._job_scheduling().submit_job(payload)
        job_id = str(submitted["job_id"])
        return {
            "job_id": job_id,
            "pool_id": self.config.job_pool_id,
            "owner_id": safe_owner,
            "statement_id": safe_statement,
            "status": str(submitted.get("status", "queued")),
        }

    def get_job_status(self, owner: str, job_id: str) -> dict[str, Any] | None:
        safe_owner = _validate_owner(owner)
        safe_job = _validate_id(job_id, "job identifier")
        record = self._job_scheduling().get_job(self.config.job_pool_id, safe_job)
        if not isinstance(record, Mapping):
            return None
        params = record.get("params") or {}
        if params.get("owner_id") != safe_owner:
            return None
        return {
            "job_id": safe_job,
            "pool_id": self.config.job_pool_id,
            "statement_id": params.get("statement_id"),
            "status": str(record.get("status", "unknown")),
        }

"""Owner-scoped plan entitlements, daily usage tracking, and atomic quota helpers."""
import sqlite3
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TypeVar

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .access import Owner
from .db import connection

router = APIRouter(prefix="/api/v1")

DEFAULT_PLAN = "free_mvp"
DEFAULT_MAX_STATEMENTS = 50
DEFAULT_MAX_OCR_PAGES_DAILY = 25
DEFAULT_MAX_CHAT_DAILY = 50

METRIC_LIMIT_COLUMN = {
    "ocr_pages": "max_ocr_pages_daily",
    "chat": "max_chat_daily",
}

# Export and user-initiated deletion remain available regardless of plan limits.
QUOTA_EXEMPT_OPERATIONS = frozenset(
    {"export", "delete_statement", "delete_conversation", "delete_account_data"}
)

_T = TypeVar("_T")


class EntitlementLimits(BaseModel):
    max_statements: int
    max_ocr_pages_daily: int
    max_chat_daily: int


class DailyUsage(BaseModel):
    day: str
    statements: int
    ocr_pages: int
    chat: int


class EntitlementsResponse(BaseModel):
    plan: str
    limits: EntitlementLimits
    usage: DailyUsage


def _today_utc() -> str:
    return datetime.now(UTC).date().isoformat()


def _table_exists(db: sqlite3.Connection, table: str) -> bool:
    row = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row is not None


def _run_immediate(fn: Callable[[sqlite3.Connection], _T]) -> _T:
    """Execute a SQLite write transaction under BEGIN IMMEDIATE with bounded busy retry."""
    for attempt in range(6):
        try:
            with connection() as db, db:
                db.execute("BEGIN IMMEDIATE")
                return fn(db)
        except sqlite3.OperationalError as exc:
            busy = exc.sqlite_errorcode in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
            if not busy or attempt == 5:
                raise
            time.sleep(0.02 * (attempt + 1))
    raise RuntimeError("Unreachable SQLite transaction retry state")


def _ensure_entitlements(db: sqlite3.Connection, owner: str) -> tuple[str, int, int, int]:
    """Ensure the owner has an entitlements row and return (plan, statements, ocr, chat)."""
    db.execute(
        """INSERT OR IGNORE INTO entitlements(
               owner, plan, max_statements, max_ocr_pages_daily, max_chat_daily
           ) VALUES (?, ?, ?, ?, ?)""",
        (
            owner,
            DEFAULT_PLAN,
            DEFAULT_MAX_STATEMENTS,
            DEFAULT_MAX_OCR_PAGES_DAILY,
            DEFAULT_MAX_CHAT_DAILY,
        ),
    )
    row = db.execute(
        """SELECT plan, max_statements, max_ocr_pages_daily, max_chat_daily
           FROM entitlements WHERE owner=?""",
        (owner,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Owner unavailable")
    return str(row[0]), int(row[1]), int(row[2]), int(row[3])


def _statement_count(db: sqlite3.Connection, owner: str) -> int:
    total = 0
    if _table_exists(db, "statements"):
        total += int(
            db.execute("SELECT count(*) FROM statements WHERE owner=?", (owner,)).fetchone()[0]
        )
    if _table_exists(db, "imports"):
        total += int(
            db.execute(
                "SELECT count(*) FROM imports WHERE owner=? AND status != 'rejected'",
                (owner,),
            ).fetchone()[0]
        )
    return total


def _usage_for_day(db: sqlite3.Connection, owner: str, day: str) -> dict[str, int]:
    rows = db.execute(
        "SELECT metric, count FROM usage_counters WHERE owner=? AND day=?",
        (owner, day),
    ).fetchall()
    counts = {metric: 0 for metric in METRIC_LIMIT_COLUMN}
    for metric, count in rows:
        counts[str(metric)] = int(count)
    return counts


def consume_quota(
    owner: str,
    metric: str,
    amount: int = 1,
    *,
    day: str | None = None,
    db: sqlite3.Connection | None = None,
) -> int:
    """Atomically verify and increment daily quota for an owner using BEGIN IMMEDIATE."""
    if metric not in METRIC_LIMIT_COLUMN:
        raise ValueError(f"Unsupported quota metric: {metric}")
    if amount < 0:
        raise ValueError("Quota amount must be non-negative")
    target_day = day or _today_utc()
    limit_col = METRIC_LIMIT_COLUMN[metric]

    def _consume(conn: sqlite3.Connection) -> int:
        _ensure_entitlements(conn, owner)
        limit_row = conn.execute(
            f"SELECT {limit_col} FROM entitlements WHERE owner=?",
            (owner,),
        ).fetchone()
        limit = int(limit_row[0])
        row = conn.execute(
            "SELECT count FROM usage_counters WHERE owner=? AND day=? AND metric=?",
            (owner, target_day, metric),
        ).fetchone()
        used = int(row[0]) if row else 0
        if amount == 0:
            return used
        if used + amount > limit:
            raise HTTPException(
                429,
                f"Daily {metric} quota exceeded ({used}/{limit})",
            )
        conn.execute(
            """INSERT INTO usage_counters(owner, day, metric, count) VALUES (?, ?, ?, ?)
               ON CONFLICT(owner, day, metric) DO UPDATE SET count = count + excluded.count""",
            (owner, target_day, metric, amount),
        )
        return used + amount

    if db is not None:
        return _consume(db)
    return _run_immediate(_consume)


def check_statement_cap(
    owner: str,
    count: int = 1,
    *,
    db: sqlite3.Connection | None = None,
) -> dict[str, int]:
    """Verify owner has remaining statement capacity for `count` new statements."""
    if count < 0:
        raise ValueError("Statement count must be non-negative")

    def _check(conn: sqlite3.Connection) -> dict[str, int]:
        _, max_statements, _, _ = _ensure_entitlements(conn, owner)
        used = _statement_count(conn, owner)
        if count > 0 and used + count > max_statements:
            raise HTTPException(
                429,
                f"Statement cap exceeded ({used}/{max_statements})",
            )
        return {
            "used": used,
            "limit": max_statements,
            "remaining": max(0, max_statements - used),
        }

    if db is not None:
        return _check(db)
    return _run_immediate(_check)


@router.get("/entitlements", response_model=EntitlementsResponse)
def get_entitlements(owner: Owner) -> EntitlementsResponse:
    """Return the authenticated owner's plan, configured limits, and today's usage."""
    today = _today_utc()

    def _read(conn: sqlite3.Connection) -> EntitlementsResponse:
        plan, max_statements, max_ocr_pages_daily, max_chat_daily = _ensure_entitlements(
            conn, owner
        )
        statements_used = _statement_count(conn, owner)
        daily = _usage_for_day(conn, owner, today)
        return EntitlementsResponse(
            plan=plan,
            limits=EntitlementLimits(
                max_statements=max_statements,
                max_ocr_pages_daily=max_ocr_pages_daily,
                max_chat_daily=max_chat_daily,
            ),
            usage=DailyUsage(
                day=today,
                statements=statements_used,
                ocr_pages=daily["ocr_pages"],
                chat=daily["chat"],
            ),
        )

    return _run_immediate(_read)

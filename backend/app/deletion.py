"""Owner-scoped statement deletion and full user data erasure routes."""
import os
import re
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from .access import Owner
from .db import connection
from .storage import LocalFiles

router = APIRouter(prefix="/api/v1")

OWNER_SCOPED_TABLES = (
    "agent_messages",
    "conversations",
    "confirmed_transfers",
    "correction_audit",
    "merchant_rules",
    "transaction_overrides",
    "source_rows",
    "movements",
    "import_audit",
    "batch_items",
    "imports",
    "import_accounts",
    "statements",
    "ledger",
    "sessions",
    "accounts",
    "jobs",
)


class DeleteConfirmation(BaseModel):
    confirm: Literal[True]


def _delete_unreferenced_movements(db, owner: str, candidate_tx_ids: list[str]) -> None:
    """Delete movements linked only to the removed statement and clean up dependent memory rows."""
    for tx_id in candidate_tx_ids:
        deleted = db.execute(
            """DELETE FROM movements
               WHERE owner=? AND id=?
                 AND NOT EXISTS (
                     SELECT 1 FROM source_rows
                     WHERE owner=movements.owner AND transaction_id=movements.id
                 )""",
            (owner, tx_id),
        ).rowcount
        if deleted:
            for table in ("transaction_overrides", "correction_audit"):
                db.execute(f"DELETE FROM {table} WHERE owner=? AND transaction_id=?", (owner, tx_id))
            db.execute(
                "DELETE FROM confirmed_transfers WHERE owner=? AND (debit_tx_id=? OR credit_tx_id=?)",
                (owner, tx_id, tx_id),
            )


def _remove_owner_originals(owner: str) -> None:
    """Remove the owner's private originals directory without following symlinks."""
    if not re.fullmatch(r"fixture-(fern|iris)", owner):
        raise ValueError("Invalid private object identifier")
    root = Path(os.environ["LOCAL_DB_PATH"]).parent / "originals"
    owner_dir = root / owner
    if root.is_symlink() or owner_dir.is_symlink():
        raise OSError("Invalid private object path")
    if not owner_dir.exists():
        return
    if not owner_dir.is_dir():
        raise OSError("Invalid private object path")
    for child in owner_dir.iterdir():
        if child.is_symlink() or child.is_dir():
            raise OSError("Invalid private object path")
        child.unlink(missing_ok=True)
    owner_dir.rmdir()


@router.delete("/statements/{item}", status_code=204)
def delete_statement(item: str, confirmation: DeleteConfirmation, owner: Owner) -> Response:
    """Delete an owned statement, unshared movements, audit/batch links, and its private PDF blob."""
    del confirmation
    object_key: str | None = None
    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT object_key FROM imports WHERE owner=? AND id=?",
            (owner, item),
        ).fetchone()
        if row is not None:
            object_key = row[0]
            candidate_tx_ids = [
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT transaction_id FROM source_rows WHERE owner=? AND statement_id=?",
                    (owner, item),
                ).fetchall()
            ]
            db.execute("DELETE FROM source_rows WHERE owner=? AND statement_id=?", (owner, item))
            _delete_unreferenced_movements(db, owner, candidate_tx_ids)
            db.execute("DELETE FROM import_audit WHERE owner=? AND statement_id=?", (owner, item))
            db.execute("DELETE FROM batch_items WHERE owner=? AND statement_id=?", (owner, item))
            db.execute("DELETE FROM imports WHERE owner=? AND id=?", (owner, item))
        else:
            stmt_row = db.execute(
                "SELECT object_key FROM statements WHERE owner=? AND id=?",
                (owner, item),
            ).fetchone()
            if stmt_row is None:
                raise HTTPException(404, "Record unavailable")
            object_key = stmt_row[0]
            db.execute("DELETE FROM statements WHERE owner=? AND id=?", (owner, item))
    if object_key is not None:
        LocalFiles().path(owner, object_key).unlink(missing_ok=True)
    return Response(status_code=204)


@router.delete("/me/data", status_code=204)
def delete_my_data(confirmation: DeleteConfirmation, owner: Owner) -> Response:
    """Wipe all owner-scoped records and private files while leaving other owners intact."""
    del confirmation
    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        for table in OWNER_SCOPED_TABLES:
            db.execute(f"DELETE FROM {table} WHERE owner=?", (owner,))
    _remove_owner_originals(owner)
    return Response(status_code=204)

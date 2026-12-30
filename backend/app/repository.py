"""SQLite projections for the bounded M2 fixture collections."""
from enum import StrEnum
from typing import Protocol

from .db import connection


class Collection(StrEnum):
    ACCOUNTS = "accounts"
    STATEMENTS = "statements"
    TRANSACTIONS = "transactions"
    JOBS = "jobs"
    CONVERSATIONS = "conversations"


PROJECTIONS = {
    Collection.ACCOUNTS: "SELECT owner,id,currency FROM accounts",
    Collection.STATEMENTS: """SELECT owner,id,account_id,checksum,'fixture' AS status FROM statements
        UNION ALL SELECT owner,id,account_id,checksum,status FROM imports""",
    Collection.TRANSACTIONS: """SELECT owner,id,label,CAST(minor AS TEXT) AS minor,NULL AS date,
        NULL AS account_id,NULL AS reference,NULL AS value_date,NULL AS balance FROM ledger
        UNION ALL SELECT owner,id,label,CAST(minor AS TEXT),date,account_id,reference,value_date,
        CAST(balance AS TEXT) FROM movements""",
    Collection.JOBS: """SELECT owner,'seed-' || owner AS id,done,'seed' AS status FROM jobs
        UNION ALL SELECT owner,id,status IN ('ready','rejected','failed'),status FROM imports""",
    Collection.CONVERSATIONS: "SELECT owner,id,title FROM conversations",
}


class Repository(Protocol):
    def records(self, kind: Collection, item: str | None = None) -> list[dict]: ...
    def export(self) -> dict: ...
    def document(self, item: str) -> tuple[str, str, bytes | None] | None: ...
    def delete_conversation(self, item: str) -> bool: ...


class LocalRepository:
    def __init__(self, owner: str):
        self.owner = owner

    def _records(self, db, kind, item=None):
        query = f"SELECT * FROM ({PROJECTIONS[kind]}) WHERE owner=?"
        params = [self.owner]
        if item is not None:
            query += " AND id=?"
            params.append(item)
        cursor = db.execute(query + " ORDER BY id", params)
        fields = [field[0] for field in cursor.description[1:]]
        return [dict(zip(fields, row[1:], strict=True)) for row in cursor]

    def records(self, kind, item=None):
        with connection() as db:
            return self._records(db, kind, item)

    def export(self):
        with connection() as db:
            db.execute("BEGIN")
            return {kind.value: self._records(db, kind) for kind in Collection}

    def document(self, item):
        with connection() as db:
            return db.execute("""SELECT object_key,checksum,NULL FROM statements WHERE owner=? AND id=?
                UNION ALL SELECT object_key,checksum,pending FROM imports WHERE owner=? AND id=?""",
                              (self.owner,item,self.owner,item)).fetchone()

    def delete_conversation(self, item):
        with connection() as db, db:
            return db.execute("DELETE FROM conversations WHERE owner=? AND id=?", (self.owner, item)).rowcount == 1

import os
import sqlite3
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from .agent_schema import schema_v5
from .entitlements_schema import schema_v6
from .fixture_pdf import statement_pdf
from .import_schema import schema
from .memory_schema import schema_v4
from .settings import validate
from .storage import LocalFiles, PrivateFiles

FIXTURES = {
    "fixture-fern": [("Studio stipend", 2450000), ("Bookshop", -18650), ("Groceries", -72840)],
    "fixture-iris": [("Design stipend", 3700000), ("Rail ticket", -15000)],
}


def connection():
    db = sqlite3.connect(os.environ["LOCAL_DB_PATH"], timeout=4)
    db.execute("PRAGMA foreign_keys=ON")
    return closing(db)


def create_v1(db):
    db.execute("CREATE TABLE users (id TEXT PRIMARY KEY)")
    db.execute("CREATE TABLE jobs (owner TEXT PRIMARY KEY REFERENCES users, done INTEGER NOT NULL DEFAULT 0)")
    db.execute("""CREATE TABLE ledger (
        id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users,
        label TEXT NOT NULL, minor INTEGER NOT NULL)""")
    for owner in FIXTURES:
        db.execute("INSERT INTO users VALUES (?)", (owner,))
        db.execute("INSERT INTO jobs (owner) VALUES (?)", (owner,))


def create_v2(db):
    db.execute("""CREATE TABLE sessions (digest TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users,
               expires_at INTEGER NOT NULL)""")
    db.execute("""CREATE TABLE accounts (owner TEXT NOT NULL REFERENCES users, id TEXT NOT NULL,
               currency TEXT NOT NULL, PRIMARY KEY(owner,id))""")
    db.execute("""CREATE TABLE statements (owner TEXT NOT NULL, id TEXT NOT NULL, account_id TEXT NOT NULL,
               object_key TEXT NOT NULL, checksum TEXT NOT NULL, PRIMARY KEY(owner,id),
               UNIQUE(owner,object_key), FOREIGN KEY(owner,account_id) REFERENCES accounts(owner,id))""")
    db.execute("""CREATE TABLE conversations (owner TEXT NOT NULL REFERENCES users, id TEXT NOT NULL,
               title TEXT NOT NULL, PRIMARY KEY(owner,id))""")
    db.execute("CREATE INDEX ledger_owner_id ON ledger(owner,id)")
    for owner, entries in FIXTURES.items():
        account = uuid4().hex
        db.execute("INSERT INTO accounts VALUES (?,?,?)", (owner, account, "INR"))
        checksum = sha256(statement_pdf(owner, entries)).hexdigest()
        db.execute("INSERT INTO statements VALUES (?,?,?,?,?)",
                   (owner, uuid4().hex, account, uuid4().hex, checksum))
        db.execute("INSERT INTO conversations VALUES (?,?,?)", (owner, uuid4().hex, "Fixture notes"))


def migrate():
    validate()
    path = Path(os.environ["LOCAL_DB_PATH"])
    path.parent.mkdir(parents=True, exist_ok=True)
    (path.parent / "originals").mkdir(mode=0o700, exist_ok=True)
    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in (0, 1, 2, 3, 4, 5, 6):
            raise RuntimeError("Unknown schema version")
        if version == 0:
            create_v1(db)
        if version < 2:
            create_v2(db)
        if version < 3:
            schema(db)
        if version < 4:
            schema_v4(db)
        if version < 5:
            schema_v5(db)
        if version < 6:
            schema_v6(db)
            db.execute("PRAGMA user_version=6")
        originals = db.execute("SELECT owner,object_key FROM statements").fetchall()
    files: PrivateFiles = LocalFiles()
    for owner, key in originals:
        files.put(owner, key, statement_pdf(owner, FIXTURES[owner]))


def ready():
    with connection() as db:
        return db.execute("PRAGMA user_version").fetchone() == (6,)


def run_fixture_job():
    # The claim, bounded fixture writes and acknowledgement share a crash-safe transaction.
    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT owner FROM jobs WHERE done=0 ORDER BY owner LIMIT 1").fetchone()
        if row is None:
            return False
        owner = row[0]
        for index, (label, minor) in enumerate(FIXTURES[owner], 1):
            db.execute("INSERT INTO ledger VALUES (?, ?, ?, ?)", (f"{owner}-{index}", owner, label, minor))
        db.execute("UPDATE jobs SET done=1 WHERE owner=?", (owner,))
        return True


if __name__ == "__main__":
    migrate()

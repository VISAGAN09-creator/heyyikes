def schema(db):
    for sql in (
        """CREATE TABLE imports (
            id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users, checksum TEXT NOT NULL,
            object_key TEXT NOT NULL, pending BLOB, status TEXT NOT NULL, reason TEXT NOT NULL DEFAULT '',
            lease TEXT, deadline INTEGER, attempts INTEGER NOT NULL DEFAULT 0, evidence TEXT,
            edits TEXT NOT NULL DEFAULT '[]', parsed TEXT, account_id TEXT, revision INTEGER NOT NULL DEFAULT 0,
            UNIQUE(owner,checksum), UNIQUE(owner,id), FOREIGN KEY(owner,account_id) REFERENCES accounts(owner,id))""",
        "CREATE INDEX imports_work ON imports(status,deadline)",
        """CREATE TABLE import_accounts (owner TEXT NOT NULL, family TEXT NOT NULL, token TEXT NOT NULL,
            account_id TEXT NOT NULL, PRIMARY KEY(owner,family,token),
            FOREIGN KEY(owner,account_id) REFERENCES accounts(owner,id))""",
        """CREATE TABLE movements (owner TEXT NOT NULL, id TEXT NOT NULL, account_id TEXT NOT NULL,
            reference TEXT NOT NULL, date TEXT NOT NULL, value_date TEXT, label TEXT NOT NULL, minor INTEGER NOT NULL,
            balance INTEGER NOT NULL, PRIMARY KEY(owner,id), UNIQUE(owner,account_id,reference),
            FOREIGN KEY(owner,account_id) REFERENCES accounts(owner,id))""",
        """CREATE TABLE source_rows (owner TEXT NOT NULL, statement_id TEXT NOT NULL, page INTEGER NOT NULL,
            line INTEGER NOT NULL, transaction_id TEXT NOT NULL, PRIMARY KEY(owner,statement_id,page,line),
            FOREIGN KEY(owner,statement_id) REFERENCES imports(owner,id),
            FOREIGN KEY(owner,transaction_id) REFERENCES movements(owner,id))""",
        """CREATE TABLE import_audit (owner TEXT NOT NULL, statement_id TEXT NOT NULL, revision INTEGER NOT NULL,
            decision TEXT NOT NULL, edits TEXT NOT NULL, created INTEGER NOT NULL DEFAULT (unixepoch()),
            PRIMARY KEY(owner,statement_id,revision), FOREIGN KEY(owner,statement_id) REFERENCES imports(owner,id))""",
        """CREATE TABLE batch_items (owner TEXT NOT NULL REFERENCES users, batch TEXT NOT NULL, position INTEGER NOT NULL,
            statement_id TEXT, error TEXT, PRIMARY KEY(owner,batch,position))""",
    ):
        db.execute(sql)

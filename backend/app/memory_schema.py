"""Schema v4: owner-scoped persistent financial memory and correction audit."""


def schema_v4(db):
    for sql in (
        """CREATE TABLE transaction_overrides (
            owner TEXT NOT NULL REFERENCES users,
            transaction_id TEXT NOT NULL,
            merchant TEXT,
            category TEXT,
            kind TEXT,
            channel TEXT,
            note TEXT,
            updated_at INTEGER NOT NULL DEFAULT (unixepoch()),
            PRIMARY KEY(owner, transaction_id)
        )""",
        """CREATE TABLE merchant_rules (
            owner TEXT NOT NULL REFERENCES users,
            pattern TEXT NOT NULL,
            merchant TEXT,
            category TEXT,
            kind TEXT,
            updated_at INTEGER NOT NULL DEFAULT (unixepoch()),
            PRIMARY KEY(owner, pattern)
        )""",
        """CREATE TABLE correction_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner TEXT NOT NULL REFERENCES users,
            transaction_id TEXT NOT NULL,
            field TEXT NOT NULL,
            old_value TEXT,
            new_value TEXT,
            created_at INTEGER NOT NULL DEFAULT (unixepoch())
        )""",
        "CREATE INDEX correction_audit_owner_tx ON correction_audit(owner, transaction_id)",
        """CREATE TABLE confirmed_transfers (
            owner TEXT NOT NULL REFERENCES users,
            debit_tx_id TEXT NOT NULL,
            credit_tx_id TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('confirmed', 'rejected')),
            updated_at INTEGER NOT NULL DEFAULT (unixepoch()),
            PRIMARY KEY(owner, debit_tx_id, credit_tx_id)
        )""",
    ):
        db.execute(sql)

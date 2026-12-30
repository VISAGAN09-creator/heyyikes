"""Schema v6: owner-scoped plan entitlements and daily usage counters."""


def schema_v6(db):
    """Create owner-scoped entitlements and usage_counters tables."""
    for sql in (
        """CREATE TABLE IF NOT EXISTS entitlements (
            owner TEXT PRIMARY KEY REFERENCES users,
            plan TEXT NOT NULL DEFAULT 'free_mvp',
            max_statements INTEGER NOT NULL,
            max_ocr_pages_daily INTEGER NOT NULL,
            max_chat_daily INTEGER NOT NULL
        )""",
        """CREATE TABLE IF NOT EXISTS usage_counters (
            owner TEXT NOT NULL REFERENCES users,
            day TEXT NOT NULL,
            metric TEXT NOT NULL,
            count INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY(owner, day, metric)
        )""",
    ):
        db.execute(sql)

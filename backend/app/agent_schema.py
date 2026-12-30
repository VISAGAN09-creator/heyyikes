"""Schema v5: owner-scoped agent conversation messages."""


def schema_v5(db):
    db.execute(
        """CREATE TABLE agent_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner TEXT NOT NULL REFERENCES users,
            conversation_id TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            citations TEXT NOT NULL DEFAULT '[]',
            caveats TEXT NOT NULL DEFAULT '[]',
            created_at INTEGER NOT NULL DEFAULT (unixepoch()),
            FOREIGN KEY(owner, conversation_id) REFERENCES conversations(owner, id) ON DELETE CASCADE
        )"""
    )
    db.execute("CREATE INDEX agent_messages_conv ON agent_messages(owner, conversation_id, id)")

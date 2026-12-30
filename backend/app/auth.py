"""Local console-issued sessions. Only the verifier is used by HTTP handlers."""
import argparse
import hashlib
import re
import secrets
import time
from typing import NamedTuple, Protocol

from .db import FIXTURES, connection
from .settings import validate


class Session(NamedTuple):
    subject: str
    expires_at: int


class SessionVerifier(Protocol):
    def resolve(self, token: str) -> Session | None: ...
    def revoke(self, token: str) -> None: ...


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class LocalSessions:
    def issue(self, owner: str) -> str:
        validate()
        if owner not in FIXTURES:
            raise ValueError("Unknown fixture")
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        with connection() as db, db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            db.execute("INSERT INTO sessions VALUES (?,?,?)", (digest(token), owner, now + 900))
        return token

    def resolve(self, token: str) -> Session | None:
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            return None
        with connection() as db:
            row = db.execute("SELECT owner,expires_at FROM sessions WHERE digest=? AND expires_at>?",
                             (digest(token), int(time.time()))).fetchone()
        return Session(*row) if row else None

    def revoke(self, token: str) -> None:
        with connection() as db, db:
            db.execute("DELETE FROM sessions WHERE digest=?", (digest(token),))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Issue a 15-minute synthetic workspace session")
    parser.add_argument("subject", choices=FIXTURES)
    print(LocalSessions().issue(parser.parse_args().subject))

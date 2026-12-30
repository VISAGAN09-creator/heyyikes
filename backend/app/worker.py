import json
import os
import signal
import socket
import sqlite3
import sys
import time
from pathlib import Path
from threading import Event

from .db import ready, run_fixture_job
from .imports import process_one
from .settings import validate

HEARTBEAT = Path("/tmp/heyyikes-worker-heartbeat")


def main():
    validate()
    if not ready():
        raise RuntimeError("Migration required")
    stop = Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    address = Path(os.environ["LOCAL_DB_PATH"]).parent / "worker.sock"
    address.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
        sock.bind(str(address))
        address.chmod(0o600)
        sock.setblocking(False)
        work(sock, stop)


def work(sock, stop):
    while not stop.is_set():
        try:
            unlock = json.loads(sock.recv(4096))
        except BlockingIOError:
            unlock = None
        try:
            worked = run_fixture_job() or process_one(unlock)
        except sqlite3.OperationalError as error:
            if error.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise
            stop.wait(2)
            continue
        HEARTBEAT.touch()
        if not worked:
            stop.wait(2)


if __name__ == "__main__":
    if sys.argv[1:] == ["health"]:
        sys.exit(0 if HEARTBEAT.exists() and time.time() - HEARTBEAT.stat().st_mtime < 70 else 1)
    main()

"""Durable local intake, leased extraction and atomic commit of reconciled rows."""
import copy
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from hashlib import sha256
from pathlib import Path
from uuid import uuid4

from .db import connection
from .statement_parser import parse
from .storage import LocalFiles


def accept(owner, batch, position, data, error):
    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        item = None
        status = "rejected"
        duplicate = False
        if not error:
            checksum = sha256(data).hexdigest()
            existing = db.execute("""SELECT id,status FROM imports WHERE owner=? AND checksum=?
                UNION ALL SELECT id,'ready' FROM statements WHERE owner=? AND checksum=?""",
                                  (owner, checksum, owner, checksum)).fetchone()
            if existing:
                item, status = existing
                duplicate = True
            elif db.execute("SELECT count(*) FROM imports WHERE owner=?", (owner,)).fetchone()[0] >= 100:
                error = "local_statement_limit"
            else:
                item, status = uuid4().hex, "queued"
                db.execute("""INSERT INTO imports(id,owner,checksum,object_key,pending,status)
                           VALUES (?,?,?,?,?,?)""", (item, owner, checksum, uuid4().hex, data, status))
        db.execute("INSERT INTO batch_items VALUES (?,?,?,?,?)", (owner,batch,position,item,error))
        return {"statement_id": item, "job_id": item, "status": status, "error": error, "duplicate": duplicate}


def extract_child(path: Path, password: str):
    proc = subprocess.Popen([sys.executable, "-m", "app.extract", str(path)], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        output, _ = proc.communicate(password.encode(), timeout=45)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        return {"error": "extraction_timeout"}
    if proc.returncode:
        return {"error": "extraction_limit"}
    return json.loads(output)


def normalize(pages, edits):
    updated = copy.deepcopy(pages)
    for edit in edits:
        line = updated[edit["page"]-1]["lines"]
        if line[edit["line"]-1] != edit["original"]:
            raise ValueError("Source changed; review the original")
        line[edit["line"]-1] = edit["text"]
    return parse(updated)


def commit_rows(db, owner, item, parsed):
    meta = parsed["metadata"]
    account = db.execute("SELECT account_id FROM import_accounts WHERE owner=? AND family=? AND token=?",
                         (owner, meta["family"], meta["account"])).fetchone()
    account_id = account[0] if account else uuid4().hex
    if not account:
        db.execute("INSERT INTO accounts VALUES (?,?,?)", (owner, account_id, "INR"))
        db.execute("INSERT INTO import_accounts VALUES (?,?,?,?)", (owner, meta["family"], meta["account"], account_id))
    for row in parsed["rows"]:
        match = db.execute("""SELECT id,date,value_date,label,minor,balance FROM movements
            WHERE owner=? AND account_id=? AND reference=?""", (owner,account_id,row["reference"])).fetchone()
        fields = (row["date"], row["value_date"], row["label"], int(row["minor"]), int(row["balance"]))
        if match and match[1:] != fields:
            raise ValueError("Account/reference overlaps a different transaction; inspect the sources")
        transaction = match[0] if match else uuid4().hex
        if not match:
            db.execute("INSERT INTO movements VALUES (?,?,?,?,?,?,?,?,?)",
                       (owner,transaction,account_id,row["reference"],*fields))
        db.execute("INSERT INTO source_rows VALUES (?,?,?,?,?)", (owner,item,row["page"],row["line"],transaction))
    db.execute("UPDATE imports SET account_id=? WHERE owner=? AND id=?", (account_id,owner,item))


def finalize(db, owner, item, parsed, require_review):
    if not parsed["issues"] and not require_review:
        db.execute("SAVEPOINT publish")
        try:
            commit_rows(db, owner, item, parsed)
        except ValueError as exc:
            db.execute("ROLLBACK TO publish")
            parsed["issues"].append(str(exc))
        finally:
            db.execute("RELEASE publish")
    if parsed["issues"]:
        return "needs_review", parsed["issues"][0]
    if require_review:
        return "needs_review", "Confirm OCR against the original"
    return "ready", ""


def process_one(unlock=None):
    now = int(time.time())
    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""UPDATE imports SET status='failed',reason='worker_retry_limit',lease=NULL
                   WHERE status='extracting' AND deadline<=? AND attempts>=3""", (now,))
        if unlock:
            owner, item, password = unlock
            row = db.execute("""SELECT owner,id,object_key,checksum,pending,edits FROM imports
                                WHERE owner=? AND id=? AND status='password_required'""", (owner,item)).fetchone()
        else:
            password = ""
            row = db.execute("""SELECT owner,id,object_key,checksum,pending,edits FROM imports WHERE status='queued'
                             OR (status='extracting' AND deadline<=?) ORDER BY rowid LIMIT 1""", (now,)).fetchone()
        if not row:
            return False
        owner, item, key, checksum, data, edits = row
        lease = uuid4().hex
        db.execute("""UPDATE imports SET status='extracting',lease=?,deadline=?,attempts=attempts+1
                   WHERE id=?""", (lease, now+75, item))
    files = LocalFiles()
    try:
        if data is not None:
            files.put(owner, key, data)
            with connection() as db, db:
                db.execute("UPDATE imports SET pending=NULL WHERE id=? AND lease=?", (item,lease))
        files.read(owner, key, checksum)
        result = extract_child(files.path(owner,key), password)
    except (OSError, ValueError):
        result = {"error": "original_or_extractor_unavailable"}
    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM imports WHERE id=? AND lease=?", (item,lease)).fetchone():
            return True
        pages = result.get("pages")
        parsed = None
        if pages:
            parsed = normalize(pages, json.loads(edits))
            status, reason = finalize(db,owner,item,parsed, any(p["method"] == "ocr" for p in pages))
        else:
            reason = result["error"]
            status = "password_required" if reason == "password_required" else "failed"
        db.execute("""UPDATE imports SET status=?,reason=?,lease=NULL,deadline=NULL,
                   evidence=?,parsed=?,revision=revision+1 WHERE id=?""",
                   (status,reason,json.dumps(pages),json.dumps(parsed),item))
    return True


def inspect_import(owner, item):
    with connection() as db:
        db.row_factory = sqlite3.Row
        record = db.execute("""SELECT id,status,reason,revision,evidence,parsed,edits FROM imports
                               WHERE owner=? AND id=?""", (owner,item)).fetchone()
        if record is None:
            return None
        result = dict(record)
        for name in ("evidence","parsed","edits"):
            result[name] = json.loads(result[name]) if result[name] else None
        result["audit"] = [dict(r) for r in db.execute("""SELECT revision,decision,edits,created FROM import_audit
                                 WHERE owner=? AND statement_id=? ORDER BY revision""", (owner,item))]
        return result

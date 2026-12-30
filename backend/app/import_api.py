import json
import os
import re
import socket
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .access import Owner
from .db import connection
from .entitlements import check_statement_cap
from .imports import accept, finalize, inspect_import, normalize

router = APIRouter(prefix="/api/v1")
FILE_LIMIT = 2 * 1024**2
BATCH_LIMIT = 5 * FILE_LIMIT + 65536


async def bounded(request, limit):
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            # MultiPartParser closes temporary files on this exception.
            raise MultiPartException("Request size limit exceeded")
        yield chunk


async def small_body(request, limit):
    try:
        return b"".join([part async for part in bounded(request, limit)])
    except MultiPartException:
        raise HTTPException(413, "Request too large") from None


@router.post("/statements/batch", status_code=202)
async def upload(owner: Owner, request: Request):
    if request.headers.get("content-type", "").split(";")[0] != "multipart/form-data":
        raise HTTPException(415, "Use a multipart PDF batch")
    try:
        form = await MultiPartParser(request.headers, bounded(request, BATCH_LIMIT),
                                     max_files=5, max_fields=0).parse()
    except (MultiPartException, ValueError):
        raise HTTPException(400, "Invalid or oversized batch (maximum five PDFs)") from None
    try:
        parts = form.multi_items()
        if not parts or any(name != "files" or not isinstance(f,UploadFile) for name,f in parts):
            raise HTTPException(400, "Expected files")
        check_statement_cap(owner, len(parts))
        batch = uuid4().hex
        receipts = []
        for position, (_, file) in enumerate(parts):
            data = await file.read(FILE_LIMIT+1)
            error = None
            if len(data) > FILE_LIMIT:
                error = "file_too_large"
            elif file.content_type != "application/pdf" or not data.startswith(b"%PDF-"):
                error = "invalid_pdf_type"
            receipts.append(accept(owner,batch,position,data,error))
        return {"batch_id": batch, "files": receipts}
    finally:
        await form.close()


@router.get("/statements/batches/{item}")
def batch_status(owner: Owner, item: str):
    with connection() as db:
        records = db.execute("""SELECT b.statement_id,coalesce(i.status,CASE WHEN b.error IS NULL THEN 'ready'
                            ELSE 'rejected' END),b.error FROM batch_items b LEFT JOIN imports i
                            ON b.owner=i.owner AND b.statement_id=i.id WHERE b.owner=? AND b.batch=?
                            ORDER BY b.position""", (owner,item)).fetchall()
    if not records:
        raise HTTPException(404,"Record unavailable")
    return {"batch_id":item,"files":[{"statement_id": i,"job_id": i,"status": s,"error": e} for i,s,e in records]}


@router.get("/statements/{item}/review")
def review(owner: Owner, item: str):
    result = inspect_import(owner,item)
    if result is None:
        raise HTTPException(404,"Record unavailable")
    return result


class Edit(BaseModel):
    page: int = Field(ge=1,le=12)
    line: int = Field(ge=1,le=160)
    text: str = Field(min_length=1,max_length=600)


class Decision(BaseModel):
    revision: int = Field(ge=0)
    action: Literal["approve","reject","retry"]
    edits: list[Edit] = Field(default_factory=list,max_length=100)


@router.post("/statements/{item}/review")
async def decide(owner: Owner, item: str, request: Request):
    try:
        decision = Decision.model_validate_json(await small_body(request, 131072))
    except ValidationError:
        raise HTTPException(422,"Invalid review decision") from None
    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("""SELECT status,evidence,revision,edits FROM imports WHERE owner=? AND id=?""",
                             (owner,item)).fetchone()
        if not current:
            raise HTTPException(404,"Record unavailable")
        status, evidence, revision, previous = current
        if decision.revision != revision:
            raise HTTPException(409,"Review changed; reload")
        if status not in ("failed","needs_review","password_required"):
            raise HTTPException(409,"Statement is not awaiting review")
        edits = json.loads(previous)
        reason = ""
        if decision.action == "approve":
            if status != "needs_review" or not evidence:
                raise HTTPException(409,"No extracted rows to approve")
            pages = json.loads(evidence)
            merged = {(e["page"],e["line"]):e for e in edits}
            for edit in decision.edits:
                try:
                    raw = pages[edit.page-1]["lines"][edit.line-1]
                except IndexError:
                    raise HTTPException(422,"Unknown source line") from None
                if not re.match(r"^\d",raw) or not re.fullmatch(r"\d[^\r\n]*",edit.text):
                    raise HTTPException(422,"Only transaction lines can be corrected")
                merged[edit.page,edit.line] = dict(**edit.model_dump(),original=raw)
            edits = list(merged.values())
            parsed = normalize(pages,edits)
            status,reason = finalize(db,owner,item,parsed,False)
            db.execute("UPDATE imports SET parsed=? WHERE owner=? AND id=?", (json.dumps(parsed),owner,item))
        elif decision.action == "reject":
            status = "rejected"
        else:
            status = "queued"
        db.execute("""UPDATE imports SET status=?,reason=?,revision=revision+1,edits=?,attempts=0
                   WHERE owner=? AND id=?""",(status,reason,json.dumps(edits),owner,item))
        db.execute("INSERT INTO import_audit(owner,statement_id,revision,decision,edits) VALUES (?,?,?,?,?)",
                   (owner,item,revision+1,decision.action,json.dumps(edits)))
    return inspect_import(owner,item)


@router.post("/statements/{item}/password", status_code=202)
async def unlock(owner: Owner, item: str, request: Request):
    with connection() as db:
        row = db.execute("SELECT status FROM imports WHERE owner=? AND id=?", (owner,item)).fetchone()
    if not row:
        raise HTTPException(404,"Record unavailable")
    if row[0] != "password_required":
        raise HTTPException(409,"Password not requested")
    try:
        password = (await small_body(request,256)).decode()
    except UnicodeDecodeError:
        raise HTTPException(422,"Invalid password encoding") from None
    if not password:
        raise HTTPException(422,"Provide a transient password")
    address = Path(os.environ["LOCAL_DB_PATH"]).parent / "worker.sock"
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as sock:
            sock.settimeout(1)
            sock.sendto(json.dumps([owner,item,password]).encode(),str(address))
    except OSError:
        raise HTTPException(503,"Worker unavailable; submit the password again") from None
    return {"status":"submitted"}


@router.get("/transactions/{item}/sources")
def sources(owner: Owner, item: str):
    with connection() as db:
        rows = db.execute("""SELECT statement_id,page,line FROM source_rows WHERE owner=? AND transaction_id=?
                            ORDER BY statement_id,page,line""",(owner,item)).fetchall()
        if not rows and not db.execute("SELECT 1 FROM ledger WHERE owner=? AND id=?", (owner,item)).fetchone():
            raise HTTPException(404,"Record unavailable")
    return [{"statement_id": i,"page": p,"line": n} for i,p,n in rows]

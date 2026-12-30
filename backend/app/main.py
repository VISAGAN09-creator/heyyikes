import sqlite3
from contextlib import asynccontextmanager
from hashlib import sha256
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .access import Credential, Owner, Repo, Verified, sessions
from .agent_api import router as agent_router
from .analytics_api import router as analytics_router
from .db import ready
from .deletion import router as deletion_router
from .entitlements import router as entitlements_router
from .import_api import router
from .repository import Collection
from .settings import validate
from .storage import LocalFiles, PrivateFiles


@asynccontextmanager
async def lifespan(app):
    validate()
    yield


app = FastAPI(title="Heyyikes local synthetic API", version="0.4.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"],
                   allow_headers=["Authorization"], allow_methods=["GET", "DELETE", "POST", "PATCH"])
app.include_router(router)
app.include_router(analytics_router)
app.include_router(agent_router)
app.include_router(entitlements_router)
app.include_router(deletion_router)
files: PrivateFiles = LocalFiles()


@app.middleware("http")
async def private_responses(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/v1/"):
        response.headers["Cache-Control"] = "private, no-store"
    return response


class Health(BaseModel):
    status: Literal["ok"] = "ok"


class Entry(BaseModel):
    id: str
    label: str
    minor: str
    date: str | None = None
    account_id: str | None = None
    reference: str | None = None
    value_date: str | None = None
    balance: str | None = None


class Overview(BaseModel):
    currency: Literal["INR"] = "INR"
    start: Literal["2026-12-01"] = "2026-12-01"
    end: Literal["2026-12-31"] = "2026-12-31"
    coverage: Literal["synthetic"] = "synthetic"
    net_minor: str
    entries: list[Entry]


@app.get("/healthz")
def health() -> Health:
    return Health()


@app.get("/readyz")
def readiness() -> Health:
    try:
        if ready():
            return Health()
    except sqlite3.Error:
        pass
    raise HTTPException(503, "Fixture schema unavailable")


@app.get("/api/v1/overview")
def overview(repo: Repo) -> Overview:
    jobs = repo.records(Collection.JOBS)
    if not any(job["status"] == "seed" and job["done"] for job in jobs):
        raise HTTPException(503, "Fixture preparation pending")
    entries = [Entry(**row) for row in repo.records(Collection.TRANSACTIONS)
               if row["date"] is None or "2026-12-01" <= row["date"] <= "2026-12-31"]
    return Overview(net_minor=str(sum(int(row.minor) for row in entries)), entries=entries)


class Profile(BaseModel):
    subject: str
    expires_at: int


class Account(BaseModel):
    id: str
    currency: str


class Statement(BaseModel):
    id: str
    account_id: str | None
    checksum: str
    status: str


class Job(BaseModel):
    id: str
    done: bool
    status: str


class Conversation(BaseModel):
    id: str
    title: str


class Export(BaseModel):
    accounts: list[Account]
    statements: list[Statement]
    transactions: list[Entry]
    jobs: list[Job]
    conversations: list[Conversation]


@app.get("/api/v1/me")
def me(session: Verified) -> Profile:
    return Profile(subject=session.subject, expires_at=session.expires_at)


@app.delete("/api/v1/session", status_code=204)
def sign_out(owner: Owner, credential: Credential) -> Response:
    sessions.revoke(credential.credentials)
    return Response(status_code=204)


@app.get("/api/v1/export", response_model=Export)
def export(repo: Repo):
    return repo.export()


@app.get("/api/v1/statements/{item}/document", response_class=Response,
         responses={200: {"content": {"application/pdf": {}}}})
def document(item: str, repo: Repo, owner: Owner):
    location = repo.document(item)
    if location is None:
        raise HTTPException(404, "Record unavailable")
    try:
        key, checksum, pending = location
        data = files.read(owner, key, checksum) if pending is None else pending
        if pending is not None and sha256(pending).hexdigest() != checksum:
            raise OSError("Checksum mismatch")
    except (OSError, ValueError):
        raise HTTPException(503, "Document unavailable") from None
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": 'attachment; filename="synthetic-statement.pdf"',
        "X-Content-Type-Options": "nosniff",
    })


class DeleteConfirmation(BaseModel):
    confirm: Literal[True]


@app.delete("/api/v1/agent/conversations/{item}", status_code=204)
def delete_conversation(item: str, confirmation: DeleteConfirmation, repo: Repo) -> Response:
    if not repo.delete_conversation(item):
        raise HTTPException(404, "Record unavailable")
    return Response(status_code=204)


def register_reads(path: str, kind: Collection, model):
    def list_records(repo: Repo):
        return repo.records(kind)

    def detail(item: str, repo: Repo):
        rows = repo.records(kind, item)
        if not rows:
            raise HTTPException(404, "Record unavailable")
        return rows[0]

    app.add_api_route(path, list_records, response_model=list[model], name=f"list_{kind}")
    app.add_api_route(path + "/{item}", detail, response_model=model, name=f"get_{kind}")


register_reads("/api/v1/accounts", Collection.ACCOUNTS, Account)
register_reads("/api/v1/statements", Collection.STATEMENTS, Statement)
register_reads("/api/v1/transactions", Collection.TRANSACTIONS, Entry)
register_reads("/api/v1/jobs", Collection.JOBS, Job)
register_reads("/api/v1/agent/conversations", Collection.CONVERSATIONS, Conversation)

"""Owner-scoped LangGraph-style agent chat endpoints."""
import json
import os
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .access import Owner
from .agent import run_agent_turn
from .db import connection
from .entitlements import consume_quota
from .providers import ProviderError, get_provider

router = APIRouter(prefix="/api/v1")


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    conversation_id: str | None = Field(default=None, min_length=1, max_length=64)
    cloud_consent: bool = False


@router.post("/agent/chat")
def agent_chat(body: ChatRequest, owner: Owner):
    provider_name = os.environ.get("LLM_PROVIDER", "mock")
    try:
        provider = get_provider(provider_name, cloud_consent=body.cloud_consent)
    except ProviderError as exc:
        raise HTTPException(400, str(exc)) from None

    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        conv_id = body.conversation_id
        if conv_id is None:
            conv_id = uuid4().hex
            title = body.message.strip()[:60] or "Financial chat"
            db.execute("INSERT INTO conversations(owner, id, title) VALUES (?, ?, ?)", (owner, conv_id, title))
        else:
            exists = db.execute(
                "SELECT 1 FROM conversations WHERE owner=? AND id=?", (owner, conv_id)
            ).fetchone()
            if not exists:
                raise HTTPException(404, "Record unavailable")

        rows = db.execute(
            "SELECT role, content FROM agent_messages WHERE owner=? AND conversation_id=? ORDER BY id DESC LIMIT 6",
            (owner, conv_id),
        ).fetchall()
        history = [{"role": r[0], "content": r[1]} for r in reversed(rows)]
        consume_quota(owner, "chat", 1, db=db)

    turn = run_agent_turn(owner, body.message, history, provider)

    with connection() as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT INTO agent_messages(owner, conversation_id, role, content) VALUES (?, ?, 'user', ?)",
            (owner, conv_id, body.message),
        )
        db.execute(
            """INSERT INTO agent_messages(owner, conversation_id, role, content, citations, caveats)
               VALUES (?, ?, 'assistant', ?, ?, ?)""",
            (owner, conv_id, turn.reply, json.dumps(turn.citations), json.dumps(turn.caveats)),
        )

    return {
        "conversation_id": conv_id,
        "reply": turn.reply,
        "citations": turn.citations,
        "tool_calls": turn.tool_calls,
        "caveats": turn.caveats,
        "provider": turn.provider,
        "model": turn.model,
    }


@router.get("/agent/conversations/{item}/messages")
def conversation_messages(item: str, owner: Owner):
    with connection() as db:
        exists = db.execute("SELECT 1 FROM conversations WHERE owner=? AND id=?", (owner, item)).fetchone()
        if not exists:
            raise HTTPException(404, "Record unavailable")
        rows = db.execute(
            """SELECT id, role, content, citations, caveats, created_at
               FROM agent_messages WHERE owner=? AND conversation_id=? ORDER BY id""",
            (owner, item),
        ).fetchall()
    return [
        {
            "id": r[0],
            "role": r[1],
            "content": r[2],
            "citations": json.loads(r[3]),
            "caveats": json.loads(r[4]),
            "created_at": r[5],
        }
        for r in rows
    ]

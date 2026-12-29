from telegram_api import send_telegram
import os
import secrets

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel

from conversation_db import (
    connect,
    get_conversation,
    set_status,
    now
)

security = HTTPBasic()


def require_staff(
    credentials: HTTPBasicCredentials = Depends(security)
):
    password = os.getenv("STAFF_PASSWORD", "")

    if (
        not password
        or credentials.username != "staff"
        or not secrets.compare_digest(
            credentials.password.encode(),
            password.encode()
        )
    ):
        raise HTTPException(
            status_code=401,
            detail="Unauthorized",
            headers={"WWW-Authenticate": "Basic"}
        )

    return credentials.username


router = APIRouter(
    dependencies=[Depends(require_staff)]
)


class StaffReply(BaseModel):
    text: str


@router.get("/api/conversations")
def conversations():

    with connect() as conn:
        rows = conn.execute("""
            SELECT c.*,
            (
                SELECT content
                FROM messages
                WHERE conversation_id = c.id
                ORDER BY id DESC
                LIMIT 1
            ) AS last_message
            FROM conversations c
            ORDER BY updated_at DESC
        """).fetchall()

    return [dict(row) for row in rows]


@router.get("/api/conversations/{cid}")
def conversation_details(cid: str):

    conversation = get_conversation(cid)

    if not conversation:
        raise HTTPException(404, "Conversation not found")

    with connect() as conn:
        messages = conn.execute("""
            SELECT * FROM messages
            WHERE conversation_id = ?
            ORDER BY id
        """, (cid,)).fetchall()

    return {
        "conversation": conversation,
        "messages": [dict(row) for row in messages]
    }


@router.post("/api/conversations/{cid}/reply")
def staff_reply(cid: str, request: StaffReply):

    conversation = get_conversation(cid)

    if not conversation:
        raise HTTPException(404, "Conversation not found")

    if conversation["status"] not in [
        "waiting_human", "human"
    ]:
        raise HTTPException(409, "Conversation is not assigned")

    if conversation["channel"] not in ["web", "telegram"]:
        raise HTTPException(503, "Channel not connected yet")

    if not request.text.strip():
        raise HTTPException(400, "Message is empty")

    with connect() as conn:
        conn.execute("""
            UPDATE conversations
            SET status = 'human',
                assigned_to = 'staff',
                updated_at = ?
            WHERE id = ?
        """, (now(), cid))

        conn.execute("""
            INSERT INTO messages
            (conversation_id, role, content, created_at)
            VALUES (?, 'staff', ?, ?)
        """, (cid, request.text.strip(), now()))

    if conversation["channel"] == "telegram":
        try:
            send_telegram(
                conversation["external_id"],
                request.text.strip()
            )
            return {"status": "human", "saved": True, "sent": True}

        except Exception:
            return {"status": "human", "saved": True, "sent": False}

    return {"status": "human", "saved": True}


@router.post("/api/conversations/{cid}/release")
def release_conversation(cid: str):

    if not get_conversation(cid):
        raise HTTPException(404, "Conversation not found")

    set_status(cid, "bot")

    return {"status": "bot"}
@router.post("/api/telegram/register")
def register_telegram():

    from telegram_api import telegram_call

    base = (
        os.getenv("PUBLIC_BASE_URL")
        or os.getenv("RENDER_EXTERNAL_URL", "")
    ).rstrip("/")

    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")

    if not base.startswith("https://") or not secret:
        raise HTTPException(503, "Missing webhook settings")

    url = base + "/webhooks/telegram"

    try:
        telegram_call(
            "setWebhook",
            {
                "url": url,
                "secret_token": secret,
                "allowed_updates": [
                    "message", "callback_query"
                ]
            }
        )

    except RuntimeError:
        raise HTTPException(502, "Telegram registration failed")

    return {
        "registered": True,
        "webhook_url": url
    }
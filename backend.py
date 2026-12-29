import os
import time
import json

from uuid import UUID
from pathlib import Path
from fastapi import FastAPI, Depends
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from google.genai import types

load_dotenv()

from agent import Agent
from session_state import load_state, save_state
from memory import summarize_older
from database import init
from staff_api import router as staff_router, require_staff

from conversation_db import (
    create_conversation,
    save_message,
    get_messages,
    get_conversation
)

from runtime import (
    allow_message,
    extract_sources,
    log_response
)

init()

app = FastAPI(title="SmartServe Task 4")
app.include_router(staff_router)

BASE_DIR = Path(__file__).resolve().parent


class ChatRequest(BaseModel):
    conversation_id: str
    channel: str
    text: str = Field(min_length=1, max_length=4000)
    action: str = Field(default="message", pattern="^(message|confirm|reject)$")


@app.get("/")
def home():
    return {"message": "SmartServe API is running"}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/website")
def website():
    return FileResponse(BASE_DIR / "index.html")


@app.get("/widget.js")
def widget():
    return FileResponse(
        BASE_DIR / "widget.js",
        media_type="application/javascript"
    )


@app.get("/dashboard", dependencies=[Depends(require_staff)])
def dashboard():
    return FileResponse(BASE_DIR / "dashboard.html")


@app.get("/api/web/session/{session_id}")
def web_session(session_id: UUID):

    cid = f"web:{session_id}"
    conversation = get_conversation(cid)

    if not conversation:
        return {"status": "bot", "messages": []}

    return JSONResponse(
        content={
            "status": conversation["status"],
            "pending_confirmation": bool(load_state(cid)["pending"]),
            "messages": [
                {
                    "id": m["id"],
                    "role": m["role"],
                    "content": m["content"],
                    "sources": json.loads(m["sources"] or "[]")
                }
                for m in get_messages(cid, limit=200)
                if m["role"] in ["user", "assistant", "staff"]
            ]
        },
        headers={"Cache-Control": "no-store"}
    )


def process_chat(request: ChatRequest):

    started = time.monotonic()
    cid = f"{request.channel}:{request.conversation_id}"

    if not allow_message(cid):
        return JSONResponse(
            status_code=429,
            content={
                "reply": "أرسلت رسائل كثيرة، يرجى الانتظار قليلاً."
            }
        )

    create_conversation(
        cid,
        request.channel,
        request.conversation_id
    )

    conversation = get_conversation(cid)

    if conversation["status"] in ["waiting_human", "human"]:

        save_message(cid, "user", request.text)

        log_response(request.channel, cid, [], started)

        return {
            "conversation_id": request.conversation_id,
            "channel": request.channel,
            "status": conversation["status"],
            "reply": "",
            "sources": [],
            "tools_used": []
        }

    previous_messages = get_messages(cid, limit=14)

    save_message(cid, "user", request.text)

    tools_used = []

    try:
        state = load_state(cid)
        agent = Agent(
            api_key=os.getenv("GEMINI_API_KEY"),
            model=os.getenv("GEMINI_MODEL"),
            customer_id=state["customer_id"]
        )

        agent.tools.conversation_id = cid
        agent.tools.pending = state["pending"]
        agent.context_summary = summarize_older(cid, previous_messages, agent)

        for message in previous_messages:

            role = (
                "user" if message["role"] == "user"
                else "model"
            )

            agent.history.append(
                types.Content(
                    role=role,
                    parts=[
                        types.Part.from_text(
                            text=message["content"]
                        )
                    ]
                )
            )

        if request.action == "confirm":
            answer = agent.confirm_pending()

        elif request.action == "reject":
            answer = agent.reject_pending()

        elif request.text.strip().lower() in [
            "التحدث مع موظف",
            "بدي احكي مع موظف",
            "talk to a human",
            "/human"
        ]:
            result = agent.tools.call(
                "transfer_to_human",
                {
                    "reason": "customer_request",
                    "summary": request.text,
                    "priority": "normal"
                }
            )

            answer = result.get(
                "message",
                "تعذر التحويل، يرجى المحاولة مجدداً."
            )

        else:
            answer = agent.reply(request.text)

        if get_conversation(cid)["status"] in ["waiting_human", "human"]:
            agent.tools.deny()

        save_state(cid, agent)

        tools_used = [
            entry["tool"] for entry in agent.tools.logs
        ]

    except Exception as error:
        print("Agent error:", type(error).__name__)

        answer = (
            "عذراً، حدث خطأ مؤقت. "
            "يرجى المحاولة مرة أخرى."
        )

    conversation = get_conversation(cid)

    if conversation["status"] == "waiting_human":
        answer = (
            "تم تحويل طلبك إلى فريق الدعم، "
            "يرجى انتظار رد الموظف."
        )

    sources = extract_sources(answer)

    save_message(
        cid,
        "assistant",
        answer,
        sources
    )

    log_response(
        request.channel,
        cid,
        tools_used,
        started
    )

    return {
        "conversation_id": request.conversation_id,
        "channel": request.channel,
        "status": conversation["status"],
        "reply": answer,
        "sources": sources,
        "pending_confirmation": bool(load_state(cid)["pending"]),
        "tools_used": tools_used
    }

from threading import Lock
from fastapi import HTTPException
from fastapi.middleware.cors import CORSMiddleware
from telegram_api import create_telegram_router

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"]
)

session_locks = {}
lock_guard = Lock()


def handle_chat(request):
    cid = f"{request.channel}:{request.conversation_id}"

    with lock_guard:
        lock = session_locks.setdefault(cid, Lock())

    with lock:
        return process_chat(request)


@app.post("/api/chat")
def public_chat(request: ChatRequest):

    if request.channel != "web":
        raise HTTPException(403, "Use Telegram webhook")

    try:
        session = UUID(request.conversation_id)

        if session.version != 4:
            raise ValueError()

    except ValueError:
        raise HTTPException(400, "Invalid web session")

    request.conversation_id = str(session)

    return handle_chat(request)


app.include_router(
    create_telegram_router(handle_chat, ChatRequest)
)

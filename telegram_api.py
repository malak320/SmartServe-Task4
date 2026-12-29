import os
import json
import secrets
import httpx

from fastapi import APIRouter, Header, HTTPException
from fastapi.responses import JSONResponse

from conversation_db import (
    connect,
    create_conversation,
    save_message,
    get_conversation
)

from runtime import allow_message


def telegram_call(method, payload):

    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

    if not token:
        raise RuntimeError("Telegram token missing")

    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{token}/{method}",
            json=payload,
            timeout=15
        )

        if not response.is_success or not response.json().get("ok"):
            raise RuntimeError("Telegram request failed")

    except httpx.HTTPError:
        raise RuntimeError("Telegram unavailable") from None


def send_telegram(chat_id, text, keyboard=None):

    chunks = [
        text[i:i + 1900]
        for i in range(0, len(text), 1900)
    ]

    for i, chunk in enumerate(chunks):

        payload = {
            "chat_id": chat_id,
            "text": chunk
        }

        if keyboard and i == len(chunks) - 1:
            payload["reply_markup"] = keyboard

        telegram_call("sendMessage", payload)


def quick_keyboard():
    return {
        "inline_keyboard": [
            [
                {"text": "الخدمات", "callback_data": "services"},
                {"text": "الأسعار", "callback_data": "prices"}
            ],
            [
                {"text": "حجز موعد", "callback_data": "book"},
                {"text": "موظف", "callback_data": "human"}
            ]
        ]
    }


def confirm_keyboard():
    return {
        "inline_keyboard": [
            [
                {"text": "تأكيد", "callback_data": "confirm"},
                {"text": "رفض", "callback_data": "reject"}
            ]
        ]
    }


def claim_update(update_id):

    with connect() as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS telegram_updates (
                update_id INTEGER PRIMARY KEY
            )
        """)

        result = conn.execute("""
            INSERT OR IGNORE INTO telegram_updates
            VALUES (?)
        """, (update_id,))

        return result.rowcount == 1


def create_telegram_router(handle_chat, request_model):

    router = APIRouter()

    @router.post("/webhooks/telegram")
    def webhook(
        update: dict,
        secret: str = Header(
            default="",
            alias="X-Telegram-Bot-Api-Secret-Token"
        )
    ):

        expected = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")

        if not expected:
            raise HTTPException(503, "Webhook not configured")

        if not secrets.compare_digest(
            secret.encode(), expected.encode()
        ):
            raise HTTPException(403, "Invalid secret")

        callback = update.get("callback_query")

        message = (
            callback.get("message", {})
            if callback else update.get("message", {})
        )

        if message.get("chat", {}).get("type") != "private":
            return {"ok": True}

        chat_id = message["chat"]["id"]
        cid = f"telegram:{chat_id}"

        update_id = update.get("update_id")

        if update_id is not None and not claim_update(update_id):
            return {"ok": True, "duplicate": True}

        action = "message"

        if callback:

            options = {
                "services": "الخدمات",
                "prices": "الأسعار",
                "book": "حجز موعد",
                "human": "/human",
                "confirm": "تأكيد العملية",
                "reject": "رفض العملية"
            }

            key = callback.get("data", "")
            text = options.get(key, "")

            if key in ["confirm", "reject"]:
                action = key

            telegram_call(
                "answerCallbackQuery",
                {"callback_query_id": callback["id"]}
            )

        else:
            text = message.get("text", "")

        if not text:
            return {"ok": True}

        if text == "/start":

            create_conversation(
                cid, "telegram", str(chat_id)
            )

            if get_conversation(cid)["status"] != "bot":
                return {"ok": True}

            if not allow_message(cid):
                send_telegram(chat_id, "يرجى الانتظار قليلاً.")
                return {"ok": True}

            answer = "أهلاً بك في SmartServe AI!"

            save_message(cid, "user", text)
            save_message(cid, "assistant", answer)

            send_telegram(chat_id, answer, quick_keyboard())

            return {"ok": True}

        result = handle_chat(
            request_model(
                conversation_id=str(chat_id),
                channel="telegram",
                text=text,
                action=action
            )
        )

        if isinstance(result, JSONResponse):
            result = json.loads(result.body)

        answer = result.get("reply", "")

        if answer:

            keyboard = None

            if result.get("pending_confirmation"):
                keyboard = confirm_keyboard()

            elif result.get("status") == "bot":
                keyboard = quick_keyboard()

            send_telegram(chat_id, answer, keyboard)

        return {"ok": True}

    return router
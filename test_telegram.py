import os
import secrets

from unittest.mock import patch
from fastapi.testclient import TestClient
from backend import app

from conversation_db import get_conversation, set_status

client = TestClient(app)

secret = os.getenv("TELEGRAM_WEBHOOK_SECRET")
assert secret, "Webhook secret missing"

chat_id = 9000000000 + secrets.randbelow(1000000000)
update_id = secrets.randbelow(1000000000)

cid = f"telegram:{chat_id}"

headers = {
    "X-Telegram-Bot-Api-Secret-Token": secret
}


def update(text, number):

    return {
        "update_id": number,
        "message": {
            "chat": {
                "id": chat_id,
                "type": "private"
            },
            "text": text
        }
    }


with patch("telegram_api.telegram_call"):

    response = client.post(
        "/webhooks/telegram",
        json=update("/start", update_id)
    )

    assert response.status_code == 403
    print("Webhook security: PASSED")

    response = client.post(
        "/webhooks/telegram",
        headers=headers,
        json=update("/start", update_id)
    )

    assert response.status_code == 200
    print("Telegram start command: PASSED")

    response = client.post(
        "/webhooks/telegram",
        headers=headers,
        json=update("/human", update_id + 1)
    )

    assert response.status_code == 200
    assert get_conversation(cid)["status"] == "waiting_human"

    print("Telegram Human Handoff: PASSED")

    response = client.post(
        f"/api/conversations/{cid}/reply",
        json={"text": "مرحباً من فريق الدعم"},
        auth=("staff", os.getenv("STAFF_PASSWORD"))
    )

    assert response.status_code == 200
    assert response.json()["sent"] is True

    print("Telegram staff reply simulation: PASSED")

set_status(cid, "closed")

print("Telegram simulation: SUCCESS")
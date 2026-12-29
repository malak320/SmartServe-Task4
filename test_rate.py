from uuid import uuid4
from fastapi.testclient import TestClient
from backend import app
from conversation_db import create_conversation, set_status

session = str(uuid4())
cid = f"web:{session}"

create_conversation(cid, "web", session)
set_status(cid, "waiting_human")

client = TestClient(app)

results = []

for i in range(25):
    response = client.post(
        "/api/chat",
        json={
            "conversation_id": session,
            "channel": "web",
            "text": "Rate limit test"
        }
    )

    results.append(response.status_code)

set_status(cid, "closed")

print("Accepted:", results.count(200))
print("Blocked:", results.count(429))

assert results == [200] * 20 + [429] * 5

print("Rate Limiting Test: PASSED")
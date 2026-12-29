import time
import json
import re
from collections import defaultdict, deque
from threading import Lock

requests = defaultdict(deque)
lock = Lock()


def allow_message(conversation_id):
    current = time.monotonic()

    with lock:
        history = requests[conversation_id]

        while history and current - history[0] >= 60:
            history.popleft()

        if len(history) >= 20:
            return False

        history.append(current)
        return True


def extract_sources(answer):
    match = re.search(
        r"\n+\*\*(?:المصادر|Sources):\*\*\s*(.*)$",
        answer,
        re.I | re.S
    )

    if not match:
        return []

    return [
        line.strip()
        for line in match.group(1).splitlines()
        if line.strip()
    ]


def log_response(channel, cid, tools, started):
    entry = {
        "channel": channel,
        "conversation_id": cid,
        "tools": tools,
        "response_time_seconds": round(
            time.monotonic() - started, 2
        )
    }

    print(json.dumps(entry, ensure_ascii=False), flush=True)
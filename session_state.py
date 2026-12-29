import json
from conversation_db import connect


def init_state():
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS agent_sessions (
                conversation_id TEXT PRIMARY KEY,
                customer_id INTEGER,
                pending TEXT
            )
        """)


def load_state(cid):
    with connect() as conn:
        row = conn.execute("""
            SELECT * FROM agent_sessions
            WHERE conversation_id = ?
        """, (cid,)).fetchone()

    if not row:
        return {
            "customer_id": None,
            "pending": None
        }

    return {
        "customer_id": row["customer_id"],
        "pending": json.loads(row["pending"] or "null")
    }


def save_state(cid, agent):
    with connect() as conn:
        conn.execute("""
            INSERT INTO agent_sessions
            (conversation_id, customer_id, pending)
            VALUES (?, ?, ?)
            ON CONFLICT(conversation_id)
            DO UPDATE SET
                customer_id = excluded.customer_id,
                pending = excluded.pending
        """, (
            cid,
            agent.tools.customer_id,
            json.dumps(agent.tools.pending)
        ))


init_state()
import sqlite3
import json
from pathlib import Path
from datetime import datetime, timezone

DB_PATH = Path(__file__).resolve().parent / "conversations.db"


def connect():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def now():
    return datetime.now(timezone.utc).isoformat()


def init_db():
    with connect() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY,
            channel TEXT NOT NULL,
            external_id TEXT NOT NULL,
            status TEXT DEFAULT 'bot',
            summary TEXT DEFAULT '',
            assigned_to TEXT,
            created_at TIMESTAMP,
            updated_at TIMESTAMP,
            UNIQUE(channel, external_id)
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            conversation_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            sources JSON DEFAULT '[]',
            created_at TIMESTAMP,
            FOREIGN KEY (conversation_id)
                REFERENCES conversations(id)
        );
        """)


def create_conversation(conversation_id, channel, external_id):
    with connect() as conn:
        conn.execute("""
            INSERT OR IGNORE INTO conversations
            (id, channel, external_id, status,
             created_at, updated_at)
            VALUES (?, ?, ?, 'bot', ?, ?)
        """, (conversation_id, channel, external_id,
              now(), now()))


def save_message(conversation_id, role, content, sources=None):
    with connect() as conn:
        conn.execute("""
            INSERT INTO messages
            (conversation_id, role, content, sources, created_at)
            VALUES (?, ?, ?, ?, ?)
        """, (conversation_id, role, content,
              json.dumps(sources or [], ensure_ascii=False), now()))

        conn.execute("""
            UPDATE conversations
            SET updated_at = ?
            WHERE id = ?
        """, (now(), conversation_id))


def get_messages(conversation_id, limit=15):
    with connect() as conn:
        rows = conn.execute("""
            SELECT * FROM messages
            WHERE conversation_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (conversation_id, limit)).fetchall()

        return [dict(row) for row in reversed(rows)]


init_db()
def get_conversation(conversation_id):
    with connect() as conn:
        row = conn.execute("""
            SELECT * FROM conversations
            WHERE id = ?
        """, (conversation_id,)).fetchone()

        return dict(row) if row else None


def request_handoff(conversation_id, reason,
                    summary, priority="normal"):
    with connect() as conn:
        conn.execute("""
            UPDATE conversations
            SET status = 'waiting_human',
                summary = ?,
                updated_at = ?
            WHERE id = ? AND status = 'bot'
        """, (
            f"Reason: {reason}\nPriority: {priority}\n{summary}",
            now(),
            conversation_id
        ))


def set_status(conversation_id, status):
    with connect() as conn:
        conn.execute("""
            UPDATE conversations
            SET status = ?, updated_at = ?
            WHERE id = ?
        """, (status, now(), conversation_id))
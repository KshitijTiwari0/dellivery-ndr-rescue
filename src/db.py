import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path("ndr_rescue.db")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                awb TEXT NOT NULL,
                ndr_id TEXT NOT NULL,
                tms_api_key TEXT NOT NULL,
                brand TEXT DEFAULT 'default',
                ndr_reason TEXT,
                customer_phone TEXT,
                customer_address TEXT,
                language TEXT DEFAULT 'en',
                status TEXT DEFAULT 'open',
                outcome TEXT,
                reminder_sent INTEGER DEFAULT 0,
                human_takeover INTEGER DEFAULT 0,
                cost_inr REAL DEFAULT 0.0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL,
                text TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id)
            );

            CREATE TABLE IF NOT EXISTS timeline_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                awb TEXT NOT NULL,
                event_type TEXT NOT NULL,
                payload_json TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id)
            );
            """
        )


def create_conversation(
    awb: str,
    ndr_id: str,
    tms_api_key: str,
    ndr_reason: str,
    customer_phone: str = "",
    customer_address: str = "",
    brand: str = "default",
) -> str:
    conv_id = str(uuid.uuid4())
    now = utc_now()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO conversations (
                id, awb, ndr_id, tms_api_key, brand, ndr_reason,
                customer_phone, customer_address, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conv_id,
                awb,
                ndr_id,
                tms_api_key,
                brand,
                ndr_reason,
                customer_phone,
                customer_address,
                now,
                now,
            ),
        )
    log_event(conv_id, awb, "conversation_started", {"ndr_id": ndr_id, "reason": ndr_reason})
    return conv_id


def get_conversation(conv_id: str) -> Optional[Dict[str, Any]]:
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
        return dict(row) if row else None


def update_conversation(conv_id: str, **fields: Any) -> None:
    if not fields:
        return
    fields["updated_at"] = utc_now()
    cols = ", ".join(f"{k} = ?" for k in fields.keys())
    vals = list(fields.values()) + [conv_id]
    with get_conn() as conn:
        conn.execute(f"UPDATE conversations SET {cols} WHERE id = ?", vals)


def add_cost(conv_id: str, cost_inr: float) -> None:
    with get_conn() as conn:
        conn.execute(
            "UPDATE conversations SET cost_inr = cost_inr + ?, updated_at = ? WHERE id = ?",
            (cost_inr, utc_now(), conv_id),
        )


def add_message(conv_id: str, role: str, text: str) -> None:
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO messages (conversation_id, role, text, created_at) VALUES (?, ?, ?, ?)",
            (conv_id, role, text, utc_now()),
        )


def get_messages(conv_id: str) -> List[Dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT role, text, created_at FROM messages WHERE conversation_id = ? ORDER BY id ASC",
            (conv_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def log_event(conv_id: str, awb: str, event_type: str, payload: Optional[Dict[str, Any]] = None) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO timeline_events (conversation_id, awb, event_type, payload_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (conv_id, awb, event_type, json.dumps(payload or {}), utc_now()),
        )
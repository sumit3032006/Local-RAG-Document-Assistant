"""SQLite data-access layer.

All SQL lives here so route handlers and RAG services never build queries.
Each function opens a short-lived connection (see ``db.get_connection``),
which keeps thread handling simple under FastAPI's thread pool.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Iterable

from app.database.db import get_connection
from app.utils.logger import get_logger

logger = get_logger(__name__)

DOCUMENT_STATUSES = (
    "uploaded",
    "extracting",
    "chunking",
    "embedding",
    "indexing",
    "ready",
    "failed",
)

_UPDATABLE_DOCUMENT_FIELDS = {
    "filename",
    "page_count",
    "status",
    "progress",
    "error",
    "warnings",
    "chunk_count",
    "processed_at",
}

def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_id() -> str:
    return str(uuid.uuid4())


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def _json_list(value: str | None) -> list[Any]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
        return parsed if isinstance(parsed, list) else []
    except (ValueError, TypeError):
        return []


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
def create_document(
    *,
    filename: str,
    stored_filename: str,
    file_type: str,
    size_bytes: int,
    sha256: str,
    document_id: str | None = None,
) -> dict[str, Any]:
    doc_id = document_id or new_id()
    upload_time = utc_now()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO documents (
                id, filename, stored_filename, file_type, size_bytes,
                sha256, status, progress, uploaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'uploaded', 0, ?)
            """,
            (
                doc_id,
                filename,
                stored_filename,
                file_type,
                size_bytes,
                sha256,
                upload_time,
            ),
        )
    document = get_document(doc_id)
    assert document is not None
    return document


def get_document(document_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE id = ?", (document_id,)
        ).fetchone()
    return _row_to_dict(row)


def get_document_by_hash(sha256: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM documents WHERE sha256 = ? AND status != 'failed' "
            "ORDER BY uploaded_at DESC LIMIT 1",
            (sha256,),
        ).fetchone()
    return _row_to_dict(row)


def list_documents() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM documents ORDER BY uploaded_at DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def update_document(document_id: str, **fields: Any) -> dict[str, Any] | None:
    updates: dict[str, Any] = {}
    for key, value in fields.items():
        if key not in _UPDATABLE_DOCUMENT_FIELDS:
            raise ValueError(f"Field '{key}' cannot be updated")
        updates[key] = value

    if not updates:
        return get_document(document_id)

    set_clause = ", ".join(f"{key} = ?" for key in updates)
    with get_connection() as conn:
        conn.execute(
            f"UPDATE documents SET {set_clause} WHERE id = ?",
            (*updates.values(), document_id),
        )
    return get_document(document_id)


def delete_document_row(document_id: str) -> bool:
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
    return cursor.rowcount > 0


def serialize_document(document: dict[str, Any]) -> dict[str, Any]:
    """Return a public, path-safe document representation."""
    warnings = _json_list(document.get("warnings"))
    return {
        "id": document["id"],
        "filename": document["filename"],
        "file_type": document["file_type"],
        "size_bytes": document["size_bytes"],
        "page_count": document.get("page_count"),
        "status": document.get("status", "uploaded"),
        "progress": document.get("progress", 0),
        "error": document.get("error"),
        "warnings": warnings,
        "chunk_count": document.get("chunk_count", 0),
        "uploaded_at": document["uploaded_at"],
        "processed_at": document.get("processed_at"),
    }


def count_documents() -> dict[str, int]:
    with get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        ready = conn.execute(
            "SELECT COUNT(*) FROM documents WHERE status = 'ready'"
        ).fetchone()[0]
    return {"total": total, "ready": ready}


# ---------------------------------------------------------------------------
# Conversations and messages
# ---------------------------------------------------------------------------
def create_conversation(
    title: str, document_ids: Iterable[str] | None = None
) -> dict[str, Any]:
    conversation_id = new_id()
    timestamp = utc_now()
    docs = json.dumps(list(document_ids or []))
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO conversations (id, title, document_ids, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (conversation_id, title.strip() or "New conversation", docs, timestamp, timestamp),
        )
    conversation = get_conversation(conversation_id)
    assert conversation is not None
    return conversation


def get_conversation(conversation_id: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
        ).fetchone()
    return _row_to_dict(row)


def list_conversations() -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT c.*,
                   (SELECT COUNT(*) FROM messages m
                    WHERE m.conversation_id = c.id) AS message_count,
                   (SELECT m.content FROM messages m
                    WHERE m.conversation_id = c.id
                    ORDER BY m.created_at DESC, m.rowid DESC LIMIT 1) AS last_message
            FROM conversations c
            ORDER BY c.updated_at DESC
            """
        ).fetchall()
    return [dict(row) for row in rows]


def rename_conversation(conversation_id: str, title: str) -> dict[str, Any] | None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
            (title.strip(), utc_now(), conversation_id),
        )
    return get_conversation(conversation_id)


def update_conversation_documents(
    conversation_id: str, document_ids: Iterable[str]
) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE conversations SET document_ids = ?, updated_at = ? WHERE id = ?",
            (json.dumps(list(document_ids)), utc_now(), conversation_id),
        )


def touch_conversation(conversation_id: str) -> None:
    with get_connection() as conn:
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (utc_now(), conversation_id),
        )


def delete_conversation(conversation_id: str) -> bool:
    with get_connection() as conn:
        cursor = conn.execute(
            "DELETE FROM conversations WHERE id = ?", (conversation_id,)
        )
    return cursor.rowcount > 0


def add_message(
    conversation_id: str,
    role: str,
    content: str,
    *,
    sources: list[dict[str, Any]] | None = None,
    model: str | None = None,
    latency_ms: int | None = None,
) -> dict[str, Any]:
    if role not in {"user", "assistant"}:
        raise ValueError("role must be 'user' or 'assistant'")
    message_id = new_id()
    timestamp = utc_now()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO messages (
                id, conversation_id, role, content, sources, model,
                latency_ms, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message_id,
                conversation_id,
                role,
                content,
                json.dumps(sources or []),
                model,
                latency_ms,
                timestamp,
            ),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = ? WHERE id = ?",
            (timestamp, conversation_id),
        )
    return {
        "id": message_id,
        "conversation_id": conversation_id,
        "role": role,
        "content": content,
        "sources": sources or [],
        "model": model,
        "latency_ms": latency_ms,
        "created_at": timestamp,
    }


def delete_message(message_id: str) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM messages WHERE id = ?", (message_id,))


def list_messages(conversation_id: str) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM messages WHERE conversation_id = ? "
            "ORDER BY created_at ASC, rowid ASC",
            (conversation_id,),
        ).fetchall()
    messages = []
    for row in rows:
        item = dict(row)
        item["sources"] = _json_list(item.get("sources"))
        messages.append(item)
    return messages


def recent_user_messages(conversation_id: str, limit: int = 3) -> list[str]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT content FROM messages WHERE conversation_id = ? AND role = 'user' "
            "ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (conversation_id, limit),
        ).fetchall()
    return [row["content"] for row in rows]


def serialize_conversation(conversation: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": conversation["id"],
        "title": conversation["title"],
        "document_ids": _json_list(conversation.get("document_ids")),
        "created_at": conversation["created_at"],
        "updated_at": conversation["updated_at"],
        "message_count": conversation.get("message_count", 0),
        "last_message": conversation.get("last_message"),
    }


# ---------------------------------------------------------------------------
# App settings (key/value)
# ---------------------------------------------------------------------------
def get_all_settings() -> dict[str, Any]:
    with get_connection() as conn:
        rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
    result: dict[str, Any] = {}
    for row in rows:
        try:
            result[row["key"]] = json.loads(row["value"])
        except (ValueError, TypeError):
            logger.warning("Ignoring corrupt stored setting %s", row["key"])
    return result


def save_settings(values: dict[str, Any]) -> None:
    timestamp = utc_now()
    with get_connection() as conn:
        conn.executemany(
            """
            INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value,
                                           updated_at = excluded.updated_at
            """,
            [(key, json.dumps(value), timestamp) for key, value in values.items()],
        )

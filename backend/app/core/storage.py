"""Хранение диалогов в SQLite (общий доступ для API, Telegram и Discord)."""

from __future__ import annotations

import sqlite3
import threading
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.config import settings


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Message:
    role: str  # system | user | assistant
    content: str
    created_at: str = field(default_factory=utc_now)


@dataclass
class Conversation:
    id: str = field(default_factory=lambda: str(uuid4()))
    language: str = "ru"
    channel: str = "web"
    messages: deque[Message] = field(default_factory=lambda: deque(maxlen=40))

    def add(self, role: str, content: str) -> None:
        self.messages.append(Message(role=role, content=content))

    def as_prompt_messages(self) -> list[dict[str, str]]:
        return [{"role": m.role, "content": m.content} for m in self.messages]


class ConversationStore:
    def __init__(self, db_path: Path | str | None = None) -> None:
        path = Path(db_path) if db_path is not None else settings.db_path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    language TEXT NOT NULL DEFAULT 'ru',
                    channel TEXT NOT NULL DEFAULT 'web',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL
                        REFERENCES conversations(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_conv
                    ON messages(conversation_id, id);
                """
            )
            self._conn.commit()

    def get_or_create(
        self, conversation_id: str | None, language: str = "ru", channel: str = "web"
    ) -> Conversation:
        conv_id = conversation_id or str(uuid4())
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conv_id,)
            ).fetchone()
            now = utc_now()
            if row is None:
                self._conn.execute(
                    "INSERT INTO conversations (id, language, channel, created_at, updated_at)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (conv_id, language, channel, now, now),
                )
                self._conn.commit()
            elif row["language"] != language:
                self._conn.execute(
                    "UPDATE conversations SET language = ?, updated_at = ? WHERE id = ?",
                    (language, now, conv_id),
                )
                self._conn.commit()

            msg_rows = self._conn.execute(
                "SELECT role, content, created_at FROM messages"
                " WHERE conversation_id = ? ORDER BY id DESC LIMIT 40",
                (conv_id,),
            ).fetchall()
            messages = deque(
                [Message(r["role"], r["content"], r["created_at"]) for r in reversed(msg_rows)],
                maxlen=40,
            )
            return Conversation(
                id=conv_id, language=language, channel=channel, messages=messages
            )

    def append_message(self, conversation_id: str, role: str, content: str) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO messages (conversation_id, role, content, created_at)"
                " VALUES (?, ?, ?, ?)",
                (conversation_id, role, content, utc_now()),
            )
            self._conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (utc_now(), conversation_id),
            )
            self._conn.commit()

    def get_messages(self, conversation_id: str) -> list[dict[str, str]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT role, content, created_at FROM messages"
                " WHERE conversation_id = ? ORDER BY id",
                (conversation_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_conversations(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT c.id, c.language, c.channel, c.created_at, c.updated_at,
                       COUNT(m.id) AS message_count
                FROM conversations c
                LEFT JOIN messages m ON m.conversation_id = c.id
                GROUP BY c.id
                ORDER BY c.updated_at DESC, c.created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def delete(self, conversation_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM conversations WHERE id = ?", (conversation_id,)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def close(self) -> None:
        with self._lock:
            self._conn.close()


store = ConversationStore()

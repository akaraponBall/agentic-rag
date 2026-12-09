"""SQLite conversation history with import from the Agents SDK format."""

import json
import sqlite3
from contextlib import closing, contextmanager

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    ToolMessage,
    messages_from_dict,
    messages_to_dict,
)


def legacy_messages(items):
    """Keep calls attached to the assistant message that issued them."""
    messages = []
    calls = []
    for item in [*items, {}]:
        kind = item.get("type")
        if kind == "function_call":
            calls.append(
                {
                    "id": item["call_id"],
                    "name": item["name"],
                    "args": json.loads(item["arguments"]),
                }
            )
            continue
        if calls:
            messages.append(AIMessage(content="", tool_calls=calls))
            calls = []
        if kind == "function_call_output":
            messages.append(
                ToolMessage(content=item["output"], tool_call_id=item["call_id"])
            )
        elif item.get("role") in {"user", "assistant"}:
            content = item["content"]
            if isinstance(content, list):
                content = "".join(
                    block.get("text", block.get("refusal", ""))
                    for block in content
                    if block.get("type")
                    in {"input_text", "output_text", "text", "refusal"}
                )
            factory = HumanMessage if item["role"] == "user" else AIMessage
            messages.append(factory(content=content))
    return messages


class ConversationHistory:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS langchain_history_v1
                   (id INTEGER PRIMARY KEY, session_id TEXT NOT NULL, message_data TEXT NOT NULL)"""
            )
            db.execute(
                """CREATE INDEX IF NOT EXISTS langchain_history_v1_session
                   ON langchain_history_v1 (session_id, id)"""
            )
            yield db

    @staticmethod
    def _has_legacy_history(db):
        return (
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'agent_messages'"
            ).fetchone()
            is not None
        )

    @staticmethod
    def _read(db, table, session_id):
        return [
            json.loads(row[0])
            for row in db.execute(
                f"SELECT message_data FROM {table} WHERE session_id = ? ORDER BY id",
                (session_id,),
            )
        ]

    def load(self, session_id):
        with self.connect() as db:
            rows = self._read(db, "langchain_history_v1", session_id)
            if rows:
                return messages_from_dict(rows)
            if self._has_legacy_history(db):
                return legacy_messages(self._read(db, "agent_messages", session_id))
            return []

    def append(self, session_id, messages):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            initialized = db.execute(
                "SELECT 1 FROM langchain_history_v1 WHERE session_id = ? LIMIT 1",
                (session_id,),
            ).fetchone()
            if not initialized and self._has_legacy_history(db):
                messages = [
                    *legacy_messages(self._read(db, "agent_messages", session_id)),
                    *messages,
                ]
            db.executemany(
                "INSERT INTO langchain_history_v1 (session_id, message_data) VALUES (?, ?)",
                [
                    (session_id, json.dumps(item, ensure_ascii=False))
                    for item in messages_to_dict(messages)
                ],
            )

    def clear(self, session_id):
        with self.connect() as db:
            db.execute(
                "DELETE FROM langchain_history_v1 WHERE session_id = ?", (session_id,)
            )
            if self._has_legacy_history(db):
                db.execute(
                    "DELETE FROM agent_messages WHERE session_id = ?", (session_id,)
                )
                db.execute(
                    "DELETE FROM agent_sessions WHERE session_id = ?", (session_id,)
                )

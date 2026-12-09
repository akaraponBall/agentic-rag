import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from langchain.messages import AIMessage, HumanMessage, ToolMessage

from agent_with_tools.history import ConversationHistory


class HistoryTests(unittest.TestCase):
    def test_legacy_import_restart_and_scoped_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "conversations.sqlite3"
            items = [
                {"role": "user", "content": "Find my note"},
                {
                    "type": "function_call",
                    "call_id": "call_001",
                    "name": "search_articles",
                    "arguments": '{"query":"note"}',
                },
                {
                    "type": "function_call_output",
                    "call_id": "call_001",
                    "output": '{"chunks":["evidence"]}',
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "I found it."}],
                },
            ]
            scopes = ("alice:corpus", "alice:corpus:csv-scope")
            with closing(sqlite3.connect(path)) as db, db:
                db.executescript(
                    """CREATE TABLE agent_sessions (session_id TEXT PRIMARY KEY);
                       CREATE TABLE agent_messages (id INTEGER PRIMARY KEY, session_id TEXT NOT NULL, message_data TEXT NOT NULL);"""
                )
                for scope in scopes:
                    db.execute("INSERT INTO agent_sessions VALUES (?)", (scope,))
                    db.executemany(
                        "INSERT INTO agent_messages (session_id, message_data) VALUES (?, ?)",
                        [(scope, json.dumps(item)) for item in items],
                    )

            history = ConversationHistory(path)
            for scope in scopes:
                prior = history.load(scope)
                self.assertEqual(prior[0].text, "Find my note")
                assert isinstance(prior[1], AIMessage)
                assert isinstance(prior[2], ToolMessage)
                self.assertEqual(prior[1].tool_calls[0]["id"], prior[2].tool_call_id)
                self.assertEqual(prior[1].tool_calls[0]["args"], {"query": "note"})
                self.assertEqual(prior[3].text, "I found it.")
            active = scopes[0]
            history.append(
                active, [HumanMessage("What did it say?"), AIMessage("Evidence.")]
            )
            rebuilt = ConversationHistory(path)
            self.assertEqual(len(rebuilt.load(active)), 6)
            rebuilt.append(
                active, [HumanMessage("Thanks"), AIMessage("You're welcome.")]
            )
            self.assertEqual(len(ConversationHistory(path).load(active)), 8)

            rebuilt.clear(active)
            self.assertEqual(ConversationHistory(path).load(active), [])
            self.assertEqual(len(ConversationHistory(path).load(scopes[1])), 4)
            self.assertEqual(rebuilt.load("alice:different-corpus"), [])
            self.assertEqual(rebuilt.load("alice:corpus:changed-access"), [])
            self.assertEqual(rebuilt.load("bob:corpus"), [])

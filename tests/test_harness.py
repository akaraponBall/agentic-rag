"""Harness behaviour through the real CLI process and a fake model server."""

import json
import shutil
import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

from fake_model import ROOT, FakeModel, ToolCall, cli_env, run_cli, start_cli

from agent_with_tools.prompts import (
    CSV_INSTRUCTIONS,
    INSTRUCTIONS,
    NOTES_INSTRUCTIONS,
)
from agent_with_tools.structured.catalog import local_principal

FIXTURES = ROOT / "evaluations/structured/fixtures"
ARTICLE_TOOLS = {"search_articles", "read_article_chunk"}
NOTES_TOOLS = {"save_note"}
CSV_TOOLS = {"search_csv", "inspect_csv", "query_csv"}


class PluginTests(unittest.TestCase):
    def setUp(self):
        # Embedded Qdrant can hold file locks briefly on Windows.
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "articles").mkdir()
        (self.root / "articles/launch.md").write_text(
            "ZXQ9917 means violet lantern. This is a source article."
        )
        self.model = FakeModel().__enter__()
        self.addCleanup(self.model.__exit__)
        self.env = cli_env(self.model.url, self.root)
        self.private_state = self.root / "state/structured" / local_principal()

    def ask(self, *questions):
        result = run_cli(self.env, "".join(f"{q}\n" for q in questions) + "/exit\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("[Assistant]\nok", result.stdout, result.stdout + result.stderr)
        return self.model.chats()[-1]

    def test_csv_plugin_offers_its_tools_and_instructions(self):
        shutil.copytree(FIXTURES, self.root / "structured_data")
        request = self.ask("Hello")
        self.assertEqual(
            {tool["function"]["name"] for tool in request["tools"]},
            ARTICLE_TOOLS | CSV_TOOLS | NOTES_TOOLS,
        )
        self.assertEqual(
            request["messages"][0],
            {
                "role": "system",
                "content": INSTRUCTIONS + CSV_INSTRUCTIONS + NOTES_INSTRUCTIONS,
            },
        )
        # With CSV data, local state is principal-scoped, as before plugins.
        self.assertTrue((self.private_state / "conversations.sqlite3").exists())
        self.assertTrue(list((self.private_state / "logs").glob("*.jsonl")))
        self.assertFalse((self.root / "state/conversations.sqlite3").exists())

    def test_without_csv_files_no_csv_tools_or_instructions(self):
        request = self.ask("Hello")
        self.assertEqual(
            {tool["function"]["name"] for tool in request["tools"]},
            ARTICLE_TOOLS | NOTES_TOOLS,
        )
        self.assertEqual(
            request["messages"][0],
            {"role": "system", "content": INSTRUCTIONS + NOTES_INSTRUCTIONS},
        )
        self.assertTrue((self.root / "state/conversations.sqlite3").exists())
        self.assertFalse(self.private_state.exists())

    def test_history_survives_restart_until_csv_scope_changes(self):
        data = self.root / "structured_data"
        data.mkdir()
        shutil.copy(FIXTURES / "export_11.csv", data)
        self.ask("My name is Ada.")
        resumed = self.ask("What is my name?")
        self.assertIn("My name is Ada.", str(resumed["messages"]))

        shutil.copy(FIXTURES / "export_12.csv", data)
        rescoped = self.ask("What is my name?")
        self.assertNotIn("My name is Ada.", str(rescoped["messages"]))

    def test_ingest_only_prepares_every_plugin_without_the_model(self):
        shutil.copytree(FIXTURES, self.root / "structured_data")
        result = run_cli(self.env, "", "--ingest-only")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.model.chats(), [])
        self.assertFalse(any(p.endswith("/responses") for p, _ in self.model.requests))
        self.assertTrue((self.root / "state/index.json").exists())
        self.assertTrue((self.private_state / "catalog.sqlite3").exists())


def stored_items(state):
    """Conversation items exactly as the SQLite session stored them."""
    with closing(sqlite3.connect(state / "conversations.sqlite3")) as db:
        rows = db.execute("SELECT message_data FROM agent_messages ORDER BY id")
        return [json.loads(data) for (data,) in rows]


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "articles").mkdir()
        (self.root / "articles/launch.md").write_text("ZXQ9917 means violet lantern.")
        self.notes = self.root / "state/notes.md"
        self.after_tool = "ok"

        def route(body):
            if body["messages"][-1]["role"] == "user":
                return ToolCall("save_note", {"text": "ZXQ9917 is violet"})
            return self.after_tool

        self.model = FakeModel(route).__enter__()
        self.addCleanup(self.model.__exit__)

    def save_note(self, answer):
        result = run_cli(
            cli_env(self.model.url, self.root), f"Save a note\n{answer}\n/exit\n"
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('save_note {"text": "ZXQ9917 is violet"}', result.stdout)
        self.assertIn("[Assistant]\nok", result.stdout, result.stdout + result.stderr)
        # Each item once, even though the turn paused and resumed.
        self.assertEqual(
            [
                (i.get("type", "message"), i.get("role"))
                for i in stored_items(self.root / "state")
            ],
            [
                ("message", "user"),
                ("function_call", None),
                ("function_call_output", None),
                ("message", "assistant"),
            ],
        )
        return [
            m["content"]
            for m in self.model.chats()[-1]["messages"]
            if m["role"] == "tool"
        ]

    def test_rejected_write_leaves_notes_untouched_and_tells_the_model(self):
        self.assertEqual(self.save_note("n"), ["Tool execution was not approved."])
        self.assertFalse(self.notes.exists())

    def test_approved_write_appends_the_note(self):
        self.notes.parent.mkdir()
        self.notes.write_text("earlier\n")
        [output] = self.save_note("y")
        self.assertNotIn("not approved", output)
        self.assertEqual(self.notes.read_text(), "earlier\nZXQ9917 is violet\n")

    def test_failure_after_resume_rolls_back_the_whole_turn(self):
        self.after_tool = ToolCall("missing_tool", {})
        result = run_cli(cli_env(self.model.url, self.root), "Save a note\ny\n/exit\n")
        self.assertIn("Failed turn removed from memory", result.stdout + result.stderr)
        self.assertEqual(stored_items(self.root / "state"), [])

    def test_time_spent_deciding_is_outside_the_turn_timeout(self):
        child = start_cli(cli_env(self.model.url, self.root, TURN_TIMEOUT="3"))
        self.addCleanup(child.kill)
        child.stdin.write("Save a note\n")
        child.stdin.flush()
        waited = time.monotonic() + 60
        while not self.model.chats():
            self.assertLess(time.monotonic(), waited, "no model request")
            time.sleep(0.1)
        time.sleep(4)  # the approval prompt stays open longer than TURN_TIMEOUT
        stdout, stderr = child.communicate("y\n/exit\n", timeout=60)
        self.assertIn("[Assistant]\nok", stdout, stdout + stderr)
        self.assertEqual(self.notes.read_text(), "ZXQ9917 is violet\n")


class TrimmingTests(unittest.TestCase):
    def test_old_tool_outputs_are_trimmed_in_model_input_only(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "articles").mkdir()
        # One long chunk, so every search returns an output above the trim limit.
        (root / "articles/lantern.md").write_text("ZXQ9917 violet lantern. " * 35)

        def route(body):
            last = body["messages"][-1]
            if last["role"] == "user":
                return ToolCall("search_articles", {"query": last["content"]})
            return "ok"

        with FakeModel(route) as model:
            result = run_cli(cli_env(model.url, root), "one\ntwo\nthree\n/exit\n")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            outputs = [
                m["content"]
                for m in model.chats()[-1]["messages"]
                if m["role"] == "tool"
            ]
        self.assertEqual(len(outputs), 3)
        # Outputs older than the last two user turns become a preview.
        self.assertTrue(outputs[0].startswith("[Trimmed: search_articles output"))
        for recent in outputs[1:]:
            self.assertIn("ZXQ9917 violet lantern", recent)
            self.assertNotIn("[Trimmed", recent)
            self.assertGreater(len(recent), len(outputs[0]))
        # The stored conversation keeps every output in full.
        stored = [
            item["output"]
            for item in stored_items(root / "state")
            if item.get("type") == "function_call_output"
        ]
        self.assertEqual(stored[1:], outputs[1:])
        self.assertIn("ZXQ9917 violet lantern", stored[0])
        self.assertNotIn("[Trimmed", stored[0])


if __name__ == "__main__":
    unittest.main()

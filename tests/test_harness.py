"""Harness behaviour through the real CLI process and a fake model server."""

import shutil
import tempfile
import unittest
from pathlib import Path

from fake_model import ROOT, FakeModel, cli_env, run_cli

from agent_with_tools.prompts import CSV_INSTRUCTIONS, INSTRUCTIONS
from agent_with_tools.structured.catalog import local_principal

FIXTURES = ROOT / "evaluations/structured/fixtures"
ARTICLE_TOOLS = {"search_articles", "read_article_chunk"}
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
            ARTICLE_TOOLS | CSV_TOOLS,
        )
        self.assertEqual(
            request["messages"][0],
            {"role": "system", "content": INSTRUCTIONS + CSV_INSTRUCTIONS},
        )
        # With CSV data, local state is principal-scoped, as before plugins.
        self.assertTrue((self.private_state / "conversations.sqlite3").exists())
        self.assertTrue(list((self.private_state / "logs").glob("*.jsonl")))
        self.assertFalse((self.root / "state/conversations.sqlite3").exists())

    def test_without_csv_files_no_csv_tools_or_instructions(self):
        request = self.ask("Hello")
        self.assertEqual(
            {tool["function"]["name"] for tool in request["tools"]}, ARTICLE_TOOLS
        )
        self.assertEqual(
            request["messages"][0], {"role": "system", "content": INSTRUCTIONS}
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


if __name__ == "__main__":
    unittest.main()

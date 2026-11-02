"""Human-facing diagnostics omit model payloads and repeated retrieval content."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace

from agent_with_tools.cli import Diagnostics
from agent_with_tools.logging_config import close_logging, configure_logging
from agent_with_tools.tools import read_article_chunk, search_articles


class DiagnosticsTests(unittest.IsolatedAsyncioTestCase):
    async def test_chunks_once_per_turn(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            redirect_stderr(io.StringIO()) as console,
        ):
            logger, path = configure_logging(Path(tmp), "readable", verbose=True)
            settings = SimpleNamespace(output_tokens=100, context_tokens=32768)
            diagnostics = Diagnostics(logger, settings, [])
            first = {
                "chunk_id": "83eb4c3e-5b88-4349-9050-101b7ef261bb",
                "source": "forecast.md",
                "line_start": 1,
                "line_end": 5,
                "text": "UNIQUE_FIRST_CHUNK_TEXT",
                "rrf_score": 0.8,
            }
            second = first | {
                "chunk_id": "fe7802d3-a33d-425e-b529-f94fd60f9b51",
                "line_start": 6,
                "line_end": 10,
                "text": "UNIQUE_SECOND_CHUNK_TEXT",
            }
            search = search_articles
            read = read_article_chunk

            try:
                await diagnostics.on_llm_start(
                    None, None, "PRIVATE_INSTRUCTIONS", ["PRIVATE_HISTORY"]
                )
                await diagnostics.on_tool_start(None, None, search)
                await diagnostics.on_tool_end(
                    None,
                    None,
                    search,
                    json.dumps(
                        {
                            "status": "ok",
                            "chunks": [first],
                        }
                    ),
                )
                await diagnostics.on_tool_start(None, None, read)
                await diagnostics.on_tool_end(
                    None,
                    None,
                    read,
                    {
                        "status": "ok",
                        "chunks": [first, second],
                    },
                )
                await diagnostics.on_tool_end(
                    None, None, search, {"status": "empty", "chunks": []}
                )
                diagnostics.summary()
                raw = path.read_text()
                records = [json.loads(line) for line in raw.splitlines()]
                self.assertEqual(
                    [r["event"] for r in records],
                    [
                        "context_chunks",
                        "context_chunks",
                        "context_chunks",
                        "turn_summary",
                    ],
                )
                for text in (first["text"], second["text"]):
                    self.assertEqual(raw.count(text), 1)
                    self.assertEqual(console.getvalue().count(text), 1)
                for text in (
                    first["chunk_id"],
                    second["chunk_id"],
                    "PRIVATE_INSTRUCTIONS",
                    "PRIVATE_HISTORY",
                    "rrf_score",
                ):
                    self.assertNotIn(text, raw + console.getvalue())
                self.assertIn("1 already listed", records[1]["message"])
                self.assertIn("0 returned", records[2]["message"])
                self.assertEqual(
                    records[-1]["data"], {"tool_calls": 2, "unique_chunks": 2}
                )
                # A new user turn should display the same evidence again.
                new_turn = Diagnostics(logger, settings, [])
                await new_turn.on_tool_end(None, None, search, {"chunks": [first]})
                self.assertEqual(path.read_text().count(first["text"]), 2)
            finally:
                close_logging(logger)

    async def test_context_and_tool_limits_still_apply(self):
        diagnostics = Diagnostics(
            None, SimpleNamespace(output_tokens=100, context_tokens=200), []
        )
        with self.assertRaisesRegex(RuntimeError, "Estimated context"):
            await diagnostics.on_llm_start(
                None, None, "instructions", ["large input" * 100]
            )
        for _ in range(10):
            await diagnostics.on_tool_start(None, None, None)
        with self.assertRaisesRegex(RuntimeError, "10 tool calls"):
            await diagnostics.on_tool_start(None, None, None)

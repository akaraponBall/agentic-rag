"""Reasoning-effort configuration, isolated from the user's .env."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_with_tools.config import Settings


class ConfigTests(unittest.TestCase):
    def limits(self, overrides):
        with (
            patch.dict(
                os.environ, {"LLM_SERVER": "http://fixture/v1", **overrides}, clear=True
            ),
            patch("agent_with_tools.config.load_dotenv"),
        ):
            return Settings.load()

    def test_independent_turn_limits(self):
        default = self.limits({})
        self.assertEqual((default.max_turns, default.max_tool_calls), (8, 10))
        model_only = self.limits({"MAX_MODEL_CALLS_PER_TURN": "24"})
        self.assertEqual((model_only.max_turns, model_only.max_tool_calls), (24, 10))
        tools_only = self.limits({"MAX_TOOL_CALLS_PER_TURN": "24"})
        self.assertEqual((tools_only.max_turns, tools_only.max_tool_calls), (8, 24))
        explicit = self.limits(
            {
                "MAX_MODEL_CALLS_PER_TURN": "6",
                "MAX_TOOL_CALLS_PER_TURN": "30",
            }
        )
        self.assertEqual((explicit.max_turns, explicit.max_tool_calls), (6, 30))

    def test_invalid_turn_limits_fail_configuration(self):
        for name in ("MAX_MODEL_CALLS_PER_TURN", "MAX_TOOL_CALLS_PER_TURN"):
            for value in ("0", "-1", "1.5", "", "unlimited"):
                with (
                    self.subTest(name=name, value=value),
                    self.assertRaises(ValueError),
                ):
                    self.limits({name: value})

    def load(self, value=None):
        env = {"LLM_SERVER": "http://fixture/v1"}
        if value is not None:
            env["REASONING_EFFORT"] = value
        with (
            patch.dict(os.environ, env, clear=True),
            patch("agent_with_tools.config.load_dotenv"),
        ):
            return Settings.load()

    def test_optional_reasoning_effort(self):
        for value in (None, "", "  "):
            with self.subTest(value=value):
                self.assertIsNone(self.load(value).reasoning_effort)

    def test_reasoning_effort_values(self):
        for value in ("none", "minimal", "low", "medium", "high", "xhigh", "max"):
            with self.subTest(value=value):
                self.assertEqual(self.load(value).reasoning_effort, value)
        self.assertEqual(self.load(" HIGH ").reasoning_effort, "high")

    def test_invalid_reasoning_effort(self):
        with self.assertRaisesRegex(ValueError, "REASONING_EFFORT"):
            self.load("typo")

    def test_graph_settings_do_not_change_chat_or_passage_configuration(self):
        env = {
            "LLM_SERVER": "http://fixture/v1",
            "REASONING_EFFORT": "high",
            "RAG_GRAPH_REASONING_EFFORT": "low",
            "RAG_GRAPH_MAX_SECTIONS": "2",
            "RAG_GRAPH_EVENT_ENRICHMENT": "true",
        }
        with (
            patch.dict(os.environ, env, clear=True),
            patch("agent_with_tools.config.load_dotenv"),
        ):
            settings = Settings.load()
        self.assertEqual(settings.reasoning_effort, "high")
        self.assertEqual(settings.graph_reasoning_effort, "low")
        self.assertEqual(settings.graph_max_sections, 2)
        self.assertTrue(settings.graph_event_enrichment)
        self.assertEqual(
            (settings.chunk_chars, settings.overlap_chars, settings.bm25_mode),
            (1000, 200, "bilingual"),
        )

    def test_dotenv_settings_and_exported_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text(
                "LLM_SERVER=http://fixture/v1\nREASONING_EFFORT=high\n"
                "TOTAL_CONTEXT_LENGTH=8192\nOUTPUT_TOKENS_PER_TURN=512\n"
                "MAX_MODEL_CALLS_PER_TURN=3\nMAX_TOOL_CALLS_PER_TURN=24\nTURN_TIMEOUT=45\n"
            )
            with (
                patch.dict(os.environ, {}, clear=True),
                patch("agent_with_tools.config.ROOT", root),
            ):
                settings = Settings.load()
                self.assertEqual(settings.reasoning_effort, "high")
                self.assertEqual(
                    (
                        settings.context_tokens,
                        settings.output_tokens,
                        settings.max_turns,
                        settings.max_tool_calls,
                        settings.timeout,
                    ),
                    (8192, 512, 3, 24, 45),
                )
            with (
                patch.dict(
                    os.environ,
                    {
                        "REASONING_EFFORT": "low",
                        "MAX_MODEL_CALLS_PER_TURN": "5",
                        "MAX_TOOL_CALLS_PER_TURN": "12",
                    },
                    clear=True,
                ),
                patch("agent_with_tools.config.ROOT", root),
            ):
                settings = Settings.load()
                self.assertEqual(settings.reasoning_effort, "low")
                self.assertEqual((settings.max_turns, settings.max_tool_calls), (5, 12))

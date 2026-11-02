"""Reasoning-effort configuration, isolated from the user's .env."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_with_tools.config import Settings


class ConfigTests(unittest.TestCase):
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

    def test_dotenv_settings_and_exported_precedence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".env").write_text(
                "LLM_SERVER=http://fixture/v1\nREASONING_EFFORT=high\n"
                "TOTAL_CONTEXT_LENGTH=8192\nOUTPUT_TOKENS_PER_TURN=512\n"
                "TOOL_RETRIES_PER_TURN=3\nTURN_TIMEOUT=45\n"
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
                        settings.timeout,
                    ),
                    (8192, 512, 3, 45),
                )
            with (
                patch.dict(os.environ, {"REASONING_EFFORT": "low"}, clear=True),
                patch("agent_with_tools.config.ROOT", root),
            ):
                self.assertEqual(Settings.load().reasoning_effort, "low")

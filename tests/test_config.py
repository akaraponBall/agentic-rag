"""Settings tests isolated from the user's .env."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_with_tools.harness.config import Settings


class ConfigTests(unittest.TestCase):
    def limits(self, overrides):
        with (
            patch.dict(
                os.environ, {"LLM_SERVER": "http://fixture/v1", **overrides}, clear=True
            ),
            patch("agent_with_tools.harness.config.load_dotenv"),
        ):
            return Settings.load()

    def test_explicit_dgx_uses_private_server_and_model(self):
        settings = self.limits(
            {
                "DGX_MODEL_CALL": " TRUE ",
                "LLM_API_KEY": "private-key",
                "RAG_LLM_MODEL": "private-model",
                "OPENROUTER_API_KEY": "unused-key",
                "MODEL_NAME": "unused/model",
                "EMBEDDING_MODEL": "unused/embedding",
                "EMBEDDING_SERVER": "http://embedding-fixture/v1",
                "EMBEDDING_API_KEY": "embedding-key",
                "RAG_EMBEDDING_MODEL": "private-embedding",
            }
        )
        self.assertEqual(settings.endpoint, "http://10.10.10.187:4000/v1")
        self.assertEqual(settings.api_key, "private-key")
        self.assertEqual(settings.model, "private-model")
        self.assertEqual(settings.embedding_endpoint, "http://embedding-fixture/v1")
        self.assertEqual(settings.embedding_key, "embedding-key")
        self.assertEqual(settings.embedding_model, "private-embedding")
        self.assertIsNone(settings.private_model_name)

    def test_openrouter_uses_its_own_key_and_model(self):
        settings = self.limits(
            {
                "DGX_MODEL_CALL": "false",
                "OPENROUTER_API_KEY": "router-key",
                "MODEL_NAME": "vendor/router-model",
                "EMBEDDING_MODEL": "vendor/router-embedding",
                "EMBEDDING_SERVER": "http://embedding-fixture/v1",
                "EMBEDDING_API_KEY": "embedding-key",
                "RAG_EMBEDDING_MODEL": "private-embedding",
                "LLM_API_KEY": "private-key",
                "RAG_LLM_MODEL": "private-model",
            }
        )
        self.assertEqual(settings.endpoint, "https://openrouter.ai/api/v1")
        self.assertEqual(settings.api_key, "router-key")
        self.assertEqual(settings.model, "vendor/router-model")
        self.assertEqual(settings.private_model_name, settings.model)
        self.assertEqual(settings.embedding_endpoint, "https://openrouter.ai/api/v1")
        self.assertEqual(settings.embedding_key, "router-key")
        self.assertEqual(settings.embedding_model, "vendor/router-embedding")
        self.assertNotIn("router-key", repr(settings))
        self.assertNotIn("vendor/router-model", repr(settings))

    def test_unset_selector_keeps_existing_local_server(self):
        settings = self.limits(
            {
                "OPENROUTER_API_KEY": "unused-key",
                "MODEL_NAME": "unused/model",
            }
        )
        self.assertEqual(settings.endpoint, "http://fixture/v1")
        self.assertEqual(settings.model, "gemma4")
        self.assertEqual(settings.api_key, "local")

    def test_openrouter_requires_key_and_both_models(self):
        for key in ("MODEL_NAME", "OPENROUTER_API_KEY", "EMBEDDING_MODEL"):
            overrides = {
                "DGX_MODEL_CALL": "false",
                "OPENROUTER_API_KEY": "router-key",
                "MODEL_NAME": "vendor/router-model",
                "EMBEDDING_MODEL": "vendor/router-embedding",
                key: " ",
            }
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key):
                self.limits(overrides)

    def test_invalid_route_fails_configuration(self):
        with self.assertRaisesRegex(ValueError, "DGX_MODEL_CALL"):
            self.limits({"DGX_MODEL_CALL": "typo"})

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
            patch("agent_with_tools.harness.config.load_dotenv"),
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
                "MAX_MODEL_CALLS_PER_TURN=3\nMAX_TOOL_CALLS_PER_TURN=24\nTURN_TIMEOUT=45\n"
            )
            with (
                patch.dict(os.environ, {}, clear=True),
                patch("agent_with_tools.harness.config.ROOT", root),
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
                patch("agent_with_tools.harness.config.ROOT", root),
            ):
                settings = Settings.load()
                self.assertEqual(settings.reasoning_effort, "low")
                self.assertEqual((settings.max_turns, settings.max_tool_calls), (5, 12))

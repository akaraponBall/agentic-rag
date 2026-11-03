"""Conversation output stays separate from detailed, redacted developer logs."""

import asyncio
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from prompt_toolkit import PromptSession
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from agent_with_tools.logging_config import close_logging, configure_logging
from agent_with_tools.terminal import Terminal


class OutputTests(unittest.TestCase):
    def test_conversation_and_developer_streams_preserve_plain_logs(self):
        for verbose in (False, True):
            with self.subTest(verbose=verbose), tempfile.TemporaryDirectory() as tmp:
                out, err = io.StringIO(), io.StringIO()
                with (
                    redirect_stdout(out),
                    redirect_stderr(err),
                    patch.dict(os.environ, {"FORCE_COLOR": "1"}),
                ):
                    logger, path = configure_logging(
                        Path(tmp), "ux", ["private-key"], verbose=verbose
                    )
                    try:
                        for event, message in (
                            ("user_question", "Explain [red]private-key[/red]"),
                            ("context_chunks", "source.md | lines 1-2\nfull evidence"),
                            ("answer", "**Answer**\n\n```python\nprint('hello')\n```"),
                        ):
                            logger.info(
                                message, extra={"event": event, "console": True}
                            )
                        logger.error(
                            "Turn failed: private-key", extra={"event": "turn_error"}
                        )
                    finally:
                        close_logging(logger)
                self.assertIn("[You]", out.getvalue())
                self.assertIn("[Assistant]", out.getvalue())
                self.assertIn("[red][REDACTED][/red]", out.getvalue())
                self.assertNotIn("full evidence", out.getvalue())
                self.assertEqual("full evidence" in err.getvalue(), verbose)
                self.assertIn("Turn failed", err.getvalue())
                combined = out.getvalue() + err.getvalue() + path.read_text()
                self.assertNotIn("private-key", combined)
                self.assertNotIn("\x1b", combined)
                records = [json.loads(line) for line in path.read_text().splitlines()]
                self.assertIn("full evidence", records[1]["message"])
                self.assertEqual(
                    records[2]["message"],
                    "**Answer**\n\n```python\nprint('hello')\n```",
                )

    def test_no_color_terminal(self):
        output = io.StringIO()
        with (
            patch.object(output, "isatty", return_value=True),
            redirect_stdout(output),
            patch.dict(os.environ, {"NO_COLOR": ""}),
        ):
            from agent_with_tools.terminal import console

            console().print("[You]", style="bold cyan")
        self.assertNotIn("\x1b", output.getvalue())

    def test_duration_footer_is_stdout_in_both_modes(self):
        for verbose in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    logger, path = configure_logging(
                        Path(tmp), "timing", verbose=verbose
                    )
                    try:
                        logger.info("The answer.", extra={"event": "answer"})
                        logger.info(
                            "Response time: 1.25 s",
                            extra={
                                "event": "turn_duration",
                                "data": {
                                    "duration_seconds": 1.25,
                                    "status": "completed",
                                },
                            },
                        )
                    finally:
                        close_logging(logger)
                self.assertLess(
                    out.getvalue().index("The answer."),
                    out.getvalue().index("Response time:"),
                )
                self.assertEqual(out.getvalue().count("Response time:"), 1)
                self.assertNotIn("Response time:", err.getvalue())
                self.assertEqual(
                    json.loads(path.read_text().splitlines()[-1])["data"][
                        "duration_seconds"
                    ],
                    1.25,
                )

    def test_activity_visibility_and_replay_in_plain_output(self):
        out = io.StringIO()
        with redirect_stdout(out), tempfile.TemporaryDirectory() as tmp:
            terminal = Terminal(Path(tmp) / "history")
            terminal.activity_command("/activity hide")
            with terminal.turn_activity():
                terminal.activity("Searching the web with Exa…")
            self.assertNotIn("Searching the web", out.getvalue())
            terminal.activity_command("/activity last")
            self.assertIn("Searching the web", out.getvalue())
            terminal.activity_command("/activity show")
            with terminal.turn_activity():
                terminal.activity("Searching internal articles…")
            self.assertIn("[Activity] Searching internal articles", out.getvalue())
            self.assertNotIn("Searching the web", "\n".join(terminal.last_activity))
        self.assertNotIn("\x1b", out.getvalue())


class InputTests(unittest.IsolatedAsyncioTestCase):
    async def test_activity_toggle_and_interrupt_during_turn(self):
        with tempfile.TemporaryDirectory() as tmp, create_pipe_input() as source:
            with (
                redirect_stdout(io.StringIO()),
                patch("sys.stdin.isatty", return_value=True),
                patch("sys.stdout.isatty", return_value=True),
                patch(
                    "agent_with_tools.terminal.PromptSession",
                    side_effect=lambda **kwargs: PromptSession(
                        input=source, output=DummyOutput(), **kwargs
                    ),
                ),
            ):
                terminal = Terminal(Path(tmp) / "history")

            async def processing():
                with terminal.turn_activity():
                    await asyncio.Event().wait()

            task = asyncio.create_task(processing())
            await asyncio.sleep(0.02)
            source.send_text("\x14")
            await asyncio.sleep(0.02)
            self.assertFalse(terminal.activity_visible)
            source.send_text("\x14")
            await asyncio.sleep(0.02)
            self.assertTrue(terminal.activity_visible)
            source.send_text("\x03")
            with self.assertRaises(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=1)
            self.assertIsNone(terminal._activity_live)
            # The temporary reader must release input back to the prompt.
            source.send_text("next question\r")
            self.assertEqual(await terminal.ask(None), "next question")

    async def test_multiline_history_and_eof(self):
        with tempfile.TemporaryDirectory() as tmp, create_pipe_input() as source:
            with (
                patch("sys.stdin.isatty", return_value=True),
                patch("sys.stdout.isatty", return_value=True),
                patch(
                    "agent_with_tools.terminal.PromptSession",
                    side_effect=lambda **kwargs: PromptSession(
                        input=source, output=DummyOutput(), **kwargs
                    ),
                ),
            ):
                terminal = Terminal(Path(tmp) / "input.history")
            terminal.session.app.input = source
            terminal.session.app.output = DummyOutput()
            source.send_text("first line\x1b\rsecond line\r")
            text = await terminal.ask(None)
            self.assertEqual(text, "first line\nsecond line")
            self.assertIn("first line", (Path(tmp) / "input.history").read_text())
            source.send_text("\x04")
            self.assertEqual(await terminal.ask(None), "")

"""Standard-library logging: one append-only JSONL file per conversation ID."""

import hashlib
import json
import logging
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from rich.console import Console
from rich.markdown import Markdown
from rich.text import Text

BANGKOK = ZoneInfo("Asia/Bangkok")


def console(*, stderr=False):
    stream = sys.stderr if stderr else sys.stdout
    # Explicitly suppress ANSI on redirected streams, even with FORCE_COLOR set.
    return Console(
        file=stream,
        force_terminal=stream.isatty(),
        color_system=None
        if "NO_COLOR" in os.environ or not stream.isatty()
        else "auto",
        markup=False,
        highlight=False,
    )


class JsonFormatter(logging.Formatter):
    def __init__(self, conversation_id, secrets=()):
        super().__init__()
        self.conversation_id = conversation_id
        self.secrets = [s for s in secrets if s and s != "local"]

    def redact(self, text):
        for secret in self.secrets:
            text = text.replace(secret, "[REDACTED]")
        return text

    def format(self, record):
        data = {
            "time": datetime.fromtimestamp(record.created, BANGKOK).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "conversation_id": self.conversation_id,
            "event": getattr(record, "event", "log"),
            "message": record.getMessage(),
            "data": getattr(record, "data", {}),
        }
        # Keep console presentation independent of concise on-disk records.
        event = data["event"]
        if event in {"user_question", "answer"}:
            data["data"] = {**data["data"], "characters": len(data["message"])}
            data["message"] = (
                "Question submitted."
                if event == "user_question"
                else "Answer generated."
            )
        elif event == "tool_selected":
            data["data"] = {"name": data["data"].get("name")}
            data["message"] = f"Tool selected: {data['data']['name']}"
        elif event == "context_chunks":
            data["message"] = data["message"].split("\n", 1)[0]
        elif event == "tool_result":
            data["message"] = "External tool returned."
        elif event in {"job_tool_call", "job_tool_result"}:
            data["message"] = f"Job tool {data['data'].get('name')}."

        # Bound individual fields, including unexpected error/server payloads.
        def concise(value):
            if isinstance(value, str):
                value = self.redact(value)
                return value if len(value) <= 1000 else value[:1000] + "… [truncated]"
            if isinstance(value, dict):
                return {key: concise(item) for key, item in value.items()}
            if isinstance(value, (list, tuple)):
                return [concise(item) for item in value[:20]]
            return value

        data = concise(data)
        if record.exc_info:
            data["error_type"] = record.exc_info[0].__name__
            data["traceback"] = self.redact(self.formatException(record.exc_info))[
                -2000:
            ]

        # Redact before serialization so credentials with quotes/backslashes are
        # removed as well. Re-encoding preserves valid JSON for every record.
        def sanitize(value):
            if isinstance(value, str):
                return self.redact(value)
            if isinstance(value, dict):
                return {key: sanitize(item) for key, item in value.items()}
            if isinstance(value, list):
                return [sanitize(item) for item in value]
            return value

        normalized = json.loads(json.dumps(data, ensure_ascii=False, default=str))
        return json.dumps(sanitize(normalized), ensure_ascii=False)


class ConsoleHandler(logging.Handler):
    """Route selected human-readable records without dumping model inputs twice."""

    def __init__(self, verbose=False):
        super().__init__()
        self.verbose = verbose

    def emit(self, record):
        event = getattr(record, "event", "log")
        conversation = event in {"user_question", "answer", "turn_duration"}
        notice = (
            event in {"session_reset", "turn_error", "csv_startup"}
            or record.levelno >= logging.WARNING
        )
        if (
            not conversation
            and not notice
            and not (self.verbose and getattr(record, "console", False))
        ):
            return
        try:
            formatter = self.formatter
            if not isinstance(formatter, JsonFormatter):
                raise TypeError("ConsoleHandler requires a JsonFormatter")
            message = formatter.redact(record.getMessage())
            output = console(stderr=not conversation)
            if event == "turn_duration":
                output.print(Text(message, style="dim italic"))
            elif conversation:
                label, style = (
                    ("[You]", "bold cyan")
                    if event == "user_question"
                    else ("[Assistant]", "bold green")
                )
                output.print()
                output.print(Text(label, style=style))
                output.print(
                    Markdown(message)
                    if event == "answer" and output.is_terminal
                    else Text(message),
                    soft_wrap=not output.is_terminal,
                )
                output.print()
            else:
                style = (
                    "red"
                    if record.levelno >= logging.ERROR
                    else "yellow"
                    if notice
                    else "dim"
                )
                output.print(
                    Text(f"[developer · {event}] {message}", style=style),
                    soft_wrap=not output.is_terminal,
                )
        except Exception:  # noqa: BLE001 - standard Handler.handleError boundary
            self.handleError(record)


def log_tool_call(logger, name, arguments, chunk=None):
    """Keep exact execution arguments in data and a readable reference in the message."""
    displayed = arguments
    if chunk is not None:
        displayed = {
            **arguments,
            "chunk_id": f"{chunk['source']}, lines {chunk['line_start']}-{chunk['line_end']}",
        }
    logger.info(
        f"[agent chose] {name}({json.dumps(displayed, ensure_ascii=False)})",
        extra={
            "event": "tool_selected",
            "data": {"name": name, "arguments": arguments},
            "console": True,
        },
    )


def configure_logging(state: Path, conversation_id: str, secrets=(), *, verbose=False):
    directory = state / "logs"
    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(conversation_id.encode()).hexdigest()[:12]
    slug = re.sub(r"[^a-zA-Z0-9_-]", "_", conversation_id)[:40] or "conversation"
    path = directory / f"conversation-{slug}-{digest}.jsonl"
    logger = logging.getLogger(f"agent_with_tools.conversation.{digest}")
    close_logging(logger)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    formatter = JsonFormatter(conversation_id, secrets)
    file_handler = logging.FileHandler(path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    console = ConsoleHandler(verbose=verbose)
    console.setFormatter(formatter)
    logger.addHandler(console)
    return logger, path


def close_logging(logger):
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

"""Standard-library logging: one append-only JSONL file per conversation ID."""

import hashlib
import json
import logging
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BANGKOK = ZoneInfo("Asia/Bangkok")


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
        if record.exc_info:
            data["traceback"] = self.formatException(record.exc_info)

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

    def emit(self, record):
        if not getattr(record, "console", False):
            return
        try:
            stream = sys.stderr if getattr(record, "stderr", False) else sys.stdout
            formatter = self.formatter
            print(formatter.redact(record.getMessage()), file=stream, flush=True)
        except Exception:  # noqa: BLE001 - standard Handler.handleError boundary
            self.handleError(record)


def configure_logging(state: Path, conversation_id: str, secrets=()):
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
    console = ConsoleHandler()
    console.setFormatter(formatter)
    logger.addHandler(console)
    return logger, path


def close_logging(logger):
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)
        handler.close()

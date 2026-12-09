"""Per-turn hooks: tool-call limits, the context estimate and result summaries."""

import json
import math
from time import perf_counter
from typing import Any

from agents.tool_context import ToolContext

from .limits import ToolCallLimit
from .logging_config import log_tool_call


def tool_payload(value: Any) -> dict[str, Any]:
    """MCP/SDK versions can wrap JSON in one text block or a block array."""
    if isinstance(value, str):
        return tool_payload(json.loads(value))
    if isinstance(value, list):
        if len(value) != 1:
            raise ValueError("Expected one JSON text block")
        return tool_payload(value[0])
    if isinstance(value, dict) and value.get("type") == "text":
        return tool_payload(value["text"])
    if not isinstance(value, dict):
        raise TypeError("Expected an object tool payload")
    return value


class Diagnostics(ToolCallLimit):
    """Enforce limits and summarize results."""

    def __init__(self, logger, settings, tool_schemas, activity=None, self_logged=()):
        super().__init__(getattr(settings, "max_tool_calls", 10))
        self.logger, self.settings, self.tool_schemas = logger, settings, tool_schemas
        self.self_logged = set(self_logged)
        self.chunks = set()
        self.activity = activity or (lambda message: None)
        self.model_calls = 0
        self.csv_query_started: dict[str, float] = {}

    async def on_llm_start(self, context, agent, system_prompt, input_items):
        self.model_calls += 1
        self.activity(
            f"Model request {self.model_calls}: reviewing the question and available evidence…"
        )
        serialized = json.dumps(
            {
                "instructions": system_prompt,
                "messages": input_items,
                "tools": self.tool_schemas,
            },
            ensure_ascii=False,
            default=str,
        )
        # No tokenizer is assumed for the custom local model. Never label this exact.
        estimated = math.ceil(len(serialized.encode("utf-8")) / 3) + 128
        if estimated + self.settings.output_tokens > self.settings.context_tokens:
            raise RuntimeError(
                "Estimated context exceeds the configured window. Use /reset, "
                "a smaller retrieval limit, or configure TOTAL_CONTEXT_LENGTH to the real model limit."
            )

    async def on_llm_end(self, context, agent, response):
        usage = response.usage
        data = {
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "total_tokens": usage.total_tokens,
        }
        self.logger.info(
            f"[usage] {usage.input_tokens} input tokens, "
            f"{usage.output_tokens} output tokens, {usage.total_tokens} total tokens.",
            extra={"event": "token_usage", "data": data, "console": True},
        )

    async def on_tool_start(self, context, agent, tool):
        await super().on_tool_start(context, agent, tool)
        name = getattr(tool, "name", "")
        if name == "query_csv" and isinstance(context, ToolContext):
            self.csv_query_started[context.tool_call_id] = perf_counter()
        self.activity(
            {
                "search_csv": "Finding CSV datasets…",
                "inspect_csv": "Inspecting CSV columns…",
                "query_csv": "Querying CSV records…",
                "search_articles": "Searching internal articles…",
                "read_article_chunk": "Reading an article passage and surrounding context…",
                "start_background_job": "Starting a background job…",
                "web_search_exa": "Searching the web with Exa…",
                "web_fetch_exa": "Fetching web page content with Exa…",
            }.get(name, "Running an external tool…")
        )
        if tool is not None and tool.name not in self.self_logged:
            arguments = getattr(context, "tool_arguments", None)
            if isinstance(arguments, (str, bytes, bytearray)):
                try:
                    arguments = json.loads(arguments)
                except ValueError:
                    pass
            log_tool_call(self.logger, tool.name, arguments)

    async def on_tool_end(self, context, agent, tool, result):
        self.activity("Tool returned; reviewing its result…")
        if tool.name in {"search_csv", "query_csv", "inspect_csv"}:
            data = {"tool": tool.name}
            if tool.name == "query_csv":
                if isinstance(context, ToolContext):
                    started = self.csv_query_started.pop(context.tool_call_id, None)
                    if started is not None:
                        data["seconds"] = perf_counter() - started
                try:
                    payload = tool_payload(result)
                except (ValueError, TypeError):
                    payload = {}
                if "citation" in payload:
                    data.update(
                        version=payload["citation"]["version"],
                        row_count=len(payload["rows"]),
                        truncated=payload["truncated"],
                    )
            self.logger.info(
                "CSV tool returned.",
                extra={"event": "tool_result", "data": data},
            )
            return
        try:
            data = tool_payload(result)
        except (ValueError, TypeError):
            data = {"error_or_unparsed_result": str(result)}
        # Only complete evidence chunks belong in the per-turn passage display.
        chunk_fields = {"chunk_id", "source", "line_start", "line_end", "text"}
        returned = [
            chunk
            for chunk in data.get("chunks", [])
            if isinstance(chunk, dict) and chunk_fields <= chunk.keys()
        ]
        if "chunks" not in data or len(returned) != len(data["chunks"]):
            displayed = {key: value for key, value in data.items() if key != "chunks"}
            self.logger.info(
                f"[tool result] {tool.name}: {json.dumps(displayed, ensure_ascii=False)}",
                extra={
                    "event": "tool_result",
                    "data": {"tool": tool.name},
                    "console": True,
                },
            )
            if not returned:
                return

        new_chunks = []
        for chunk in returned:
            if chunk["chunk_id"] not in self.chunks:
                self.chunks.add(chunk["chunk_id"])
                new_chunks.append(chunk)
        repeated = len(returned) - len(new_chunks)
        message = f"[retrieved chunks] {tool.name}: {len(returned)} returned, {len(new_chunks)} new"
        if repeated:
            message += f", {repeated} already listed"
        if data.get("status") not in {None, "ok", "empty"}:
            message += f" (status: {data['status']})"
        for chunk in new_chunks:
            message += (
                f"\n\n{chunk['source']} | lines {chunk['line_start']}-{chunk['line_end']}\n"
                f"{chunk['text']}"
            )
        self.logger.info(
            message,
            extra={
                "event": "context_chunks",
                "data": {
                    "tool": tool.name,
                    "returned": len(returned),
                    "new": len(new_chunks),
                },
                "console": True,
            },
        )

    def summary(self):
        self.logger.info(
            f"[turn] {self.tool_calls} tool calls, {len(self.chunks)} unique chunks retrieved.",
            extra={
                "event": "turn_summary",
                "data": {
                    "tool_calls": self.tool_calls,
                    "unique_chunks": len(self.chunks),
                },
                "console": True,
            },
        )

import argparse
import asyncio
import getpass
import json
import math
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any

from langchain.agents.middleware import AgentMiddleware
from langchain.messages import HumanMessage, ToolMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from openai import APITimeoutError, AsyncOpenAI

from .articles.store import KnowledgeStore
from .articles.tools import read_article_chunk, search_articles, tool_error
from .config import Settings
from .context import AgentContext
from .history import ConversationHistory
from .logging_config import close_logging, configure_logging, log_tool_call
from .mcp_connections import connect_mcp_servers
from .model import OutputTokenLimitError, build_agent
from .observability import Observability
from .prompts import CSV_INSTRUCTIONS, INSTRUCTIONS
from .structured.catalog import Catalog, catalog_path, scan
from .structured.enrichment import csv_worker
from .structured.query import QueryError
from .structured.tools import TOOLS as CSV_TOOLS
from .terminal import HELP, Terminal


def log_turn_error(logger, error, settings, log_path, *, turn_timed_out=False):
    """Explain turn failures without confusing request and overall deadlines."""
    detail = str(error).strip()
    if turn_timed_out:
        reason = (
            f"Turn exceeded TURN_TIMEOUT={settings.timeout:g} seconds across model "
            "requests and tool executions."
        )
    elif isinstance(error, APITimeoutError):
        reason = "Model API request timed out before completing."
    elif isinstance(error, OutputTokenLimitError):
        reason = (
            "Model response was incomplete because it reached its output-token "
            f"limit (OUTPUT_TOKENS_PER_TURN={settings.output_tokens}, per response)."
        )
    elif isinstance(error, TimeoutError):
        reason = "An operation timed out before the overall turn deadline expired."
    elif isinstance(error, asyncio.CancelledError):
        reason = "Turn was cancelled."
    else:
        reason = detail or "No additional error details were provided."
    if detail and detail != reason:
        reason += f" Details: {detail}"
    logger.exception(
        f"[error] {type(error).__name__}: {reason}\n"
        f"Failed turn removed from memory. Details: {log_path}",
        extra={
            "event": "turn_error",
            "console": True,
            "data": {
                "error_type": type(error).__name__,
                "reason": reason,
                "turn_timed_out": turn_timed_out,
            },
        },
    )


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


class Diagnostics:
    """Enforce limits and summarize results; local tools own their invocation logs."""

    def __init__(self, logger, settings, tool_schemas, activity=None):
        self.logger, self.settings, self.tool_schemas = logger, settings, tool_schemas
        self.tool_calls = 0
        self.max_tool_calls = getattr(settings, "max_tool_calls", 10)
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
        data = response.usage_metadata or {
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
        }
        self.logger.info(
            f"[usage] {data['input_tokens']} input tokens, "
            f"{data['output_tokens']} output tokens, {data['total_tokens']} total tokens.",
            extra={
                "event": "token_usage",
                "data": {
                    key: data[key]
                    for key in ("input_tokens", "output_tokens", "total_tokens")
                },
                "console": True,
            },
        )

    async def on_tool_start(self, context, agent, tool):
        self.tool_calls += 1
        if self.tool_calls > self.max_tool_calls:
            raise RuntimeError(
                f"Per-turn limit of {self.max_tool_calls} tool calls reached "
                f"(MAX_TOOL_CALLS_PER_TURN={self.max_tool_calls})"
            )
        name = getattr(tool, "name", "")
        if name == "query_csv" and getattr(context, "tool_call_id", None) is not None:
            self.csv_query_started[context.tool_call_id] = perf_counter()
        self.activity(
            {
                "search_csv": "Finding CSV datasets…",
                "inspect_csv": "Inspecting CSV columns…",
                "query_csv": "Querying CSV records…",
                "search_articles": "Searching internal articles…",
                "read_article_chunk": "Reading an article passage and surrounding context…",
                "web_search_exa": "Searching the web with Exa…",
                "web_fetch_exa": "Fetching web page content with Exa…",
            }.get(name, "Running an external tool…")
        )
        # Local tools log inside their implementations; external MCP tools use this hook.
        if (
            tool is not None
            and tool is not search_articles
            and tool is not read_article_chunk
        ):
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
                if getattr(context, "tool_call_id", None) is not None:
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


class DiagnosticsMiddleware(AgentMiddleware):
    async def awrap_model_call(self, request, handler):
        diagnostics = request.runtime.context.diagnostics
        assert diagnostics is not None
        diagnostics.tool_schemas = [
            convert_to_openai_tool(tool) for tool in request.tools
        ]
        await diagnostics.on_llm_start(
            None,
            None,
            request.system_message.text if request.system_message else "",
            [
                message.model_dump(mode="json", exclude={"artifact"})
                for message in request.messages
            ],
        )
        response = await handler(request)
        for message in response.result:
            if hasattr(message, "usage_metadata"):
                await diagnostics.on_llm_end(None, None, message)
        return response

    async def awrap_tool_call(self, request, handler):
        diagnostics = request.runtime.context.diagnostics
        assert diagnostics is not None
        tool = request.tool
        if tool is None:
            return await handler(request)
        runtime = request.runtime
        await diagnostics.on_tool_start(
            ToolInvocation(runtime.tool_call_id, request.tool_call["args"]), None, tool
        )
        try:
            result = await handler(request)
        except Exception as error:
            if tool is search_articles or tool is read_article_chunk:
                content = tool_error(runtime, error)
            elif tool in CSV_TOOLS:
                content = (
                    str(error)
                    if isinstance(error, QueryError)
                    else (
                        f"An error occurred while running the tool. Please try again. Error: {error}"
                    )
                )
            else:
                raise
            result = ToolMessage(
                content=content,
                tool_call_id=runtime.tool_call_id,
                name=tool.name,
                status="error",
            )
        if isinstance(result, ToolMessage):
            if result.status != "error" and isinstance(result.artifact, dict):
                structured = result.artifact.get("structured_content")
                if structured:
                    result = result.model_copy(
                        update={"content": json.dumps(structured, ensure_ascii=False)}
                    )
            await diagnostics.on_tool_end(runtime, None, tool, result.content)
        return result


@dataclass
class ToolInvocation:
    tool_call_id: str | None
    tool_arguments: dict


async def terminal_input():
    """Cancellable Linux terminal/pipe input: no blocked input thread on Ctrl+C."""
    print("\nQuestion> ", end="", flush=True)
    loop = asyncio.get_running_loop()
    future = loop.create_future()

    def ready():
        line = sys.stdin.readline()
        if not future.done():
            future.set_result(line)

    try:
        loop.add_reader(sys.stdin.fileno(), ready)
    except (NotImplementedError, PermissionError):
        # Regular-file stdin is always ready and cannot be registered with epoll.
        if not sys.stdin.isatty():
            return sys.stdin.readline()
        raise RuntimeError(
            "This CLI needs an asyncio terminal reader; use Linux/macOS or WSL."
        )
    try:
        return await future
    finally:
        loop.remove_reader(sys.stdin.fileno())


async def run(args):
    settings = Settings.load()

    csv_root = Path(
        os.getenv("RAG_CSV_DIR", settings.articles.parent / "structured_data")
    ).resolve()
    paths = scan(csv_root)
    principal = f"uid-{os.getuid()}"
    csv_path = catalog_path(settings.state, principal)
    csv_catalog = Catalog(csv_root, principal, csv_path) if paths else None
    local_state = csv_path.parent if paths else settings.state
    if paths:
        local_state.mkdir(mode=0o700, parents=True, exist_ok=True)
    logger, log_path = configure_logging(
        local_state,
        args.session_id,
        (
            settings.api_key,
            settings.private_model_name,
            settings.embedding_key,
            os.getenv("LANGFUSE_PUBLIC_KEY"),
            os.getenv("LANGFUSE_SECRET_KEY"),
        ),
        verbose=args.verbose,
    )
    model_label = "OpenRouter" if settings.private_model_name else settings.model
    logger.info(
        f"Local Agentic RAG | LLM: {model_label} with reasoning: {settings.reasoning_effort} | embeddings: {settings.embedding_model}\n"
        f"Articles: {settings.articles}\nConversation log: {log_path}",
        extra={"event": "startup", "console": True},
    )
    terminal = Terminal(log_path.with_suffix(".history"))
    terminal.activity_visible = not getattr(args, "hide_activity", False)
    terminal.welcome(model_label, log_path)
    observability = None
    try:
        observability = Observability(logger, settings)
        store = KnowledgeStore(settings, logger)
        try:
            with terminal.busy("Preparing article index…"):
                manifest = await store.ingest()
            csv_tools = []
            instructions = INSTRUCTIONS
            if csv_catalog:
                with terminal.busy("Preparing CSV datasets…"):
                    await asyncio.to_thread(csv_catalog.prepare, paths, logger)
                if await asyncio.to_thread(csv_catalog.search, ""):
                    csv_tools = CSV_TOOLS
                    instructions += CSV_INSTRUCTIONS
            if args.ingest_only:
                return
            async with connect_mcp_servers(args.mcp_config, logger) as mcp_tools:
                tools = [search_articles, read_article_chunk, *csv_tools, *mcp_tools]
                if len({tool.name for tool in tools}) != len(tools):
                    raise ValueError("Configured tool names must be unique.")
                session_fingerprint = manifest.get(
                    "qdrant_fingerprint", manifest["fingerprint"]
                )
                session_key = f"{args.session_id}:{session_fingerprint[:16]}"
                history = ConversationHistory(local_state / "conversations.sqlite3")
                logger.info(
                    f"[memory] SQLite {session_key} | /reset clears this conversation; Ctrl+C exits.",
                    extra={
                        "event": "session",
                        "console": True,
                        "data": {"session_id": session_key},
                    },
                )
                async with (
                    AsyncOpenAI(
                        base_url=settings.endpoint,
                        api_key=settings.api_key,
                        timeout=60,
                        max_retries=1,
                    ) as client,
                    csv_worker(csv_catalog, client, settings, logger),
                ):
                    agent = build_agent(
                        settings,
                        client,
                        logger,
                        instructions=instructions,
                        tools=tools,
                        middleware=[DiagnosticsMiddleware()],
                    )
                    while True:
                        line = await terminal.ask(terminal_input)
                        submitted_at = perf_counter()
                        if not line or line.strip().lower() in {"/exit", "/quit"}:
                            break
                        question = line.strip()
                        if not question:
                            continue
                        if question == "/help":
                            terminal.output.print(HELP)
                            continue
                        if question == "/clear":
                            terminal.clear()
                            continue
                        if question.split(maxsplit=1)[0] == "/activity":
                            terminal.activity_command(question)
                            continue
                        if question.startswith("/") and question != "/reset":
                            terminal.output.print(
                                "Unknown command. Use /help for available commands."
                            )
                            continue
                        if csv_catalog:
                            # Recompute access before loading any prior CSV results.
                            scope = await asyncio.to_thread(csv_catalog.scope)
                            session_key = (
                                f"{args.session_id}:{session_fingerprint[:16]}:{scope}"
                            )
                        if question == "/reset":
                            history.clear(session_key)
                            logger.info(
                                "[memory] Conversation cleared.",
                                extra={"event": "session_reset", "console": True},
                            )
                            continue
                        prior_messages = history.load(session_key)
                        diagnostics = Diagnostics(
                            logger, settings, [], terminal.activity
                        )
                        logger.info(
                            question,
                            extra={
                                "event": "user_question",
                                "data": {
                                    "session_id": session_key,
                                },
                            },
                        )
                        turn_timeout = asyncio.timeout(settings.timeout)
                        status = "failed"
                        duration = None
                        try:
                            with terminal.turn_activity():
                                async with turn_timeout:
                                    result = await observability.run_turn(
                                        agent,
                                        question,
                                        messages=[
                                            *prior_messages,
                                            HumanMessage(content=question),
                                        ],
                                        context=AgentContext(
                                            store, csv_catalog, diagnostics
                                        ),
                                        session_id=session_key,
                                        recursion_limit=max(
                                            100, 5 * settings.max_turns + 10
                                        ),
                                    )
                            history.append(
                                session_key, result["messages"][len(prior_messages) :]
                            )
                            duration = perf_counter() - submitted_at
                            status = "completed"
                            logger.info(
                                result["messages"][-1].text,
                                extra={
                                    "event": "answer",
                                    "console": True,
                                },
                            )
                        except (Exception, asyncio.CancelledError) as error:
                            duration = perf_counter() - submitted_at
                            status = (
                                "cancelled"
                                if isinstance(error, asyncio.CancelledError)
                                else "failed"
                            )
                            log_turn_error(
                                logger,
                                error,
                                settings,
                                log_path,
                                turn_timed_out=turn_timeout.expired(),
                            )
                            if isinstance(error, asyncio.CancelledError):
                                raise
                        finally:
                            logger.info(
                                f"Response time: {duration:.2f} s"
                                if status == "completed"
                                else f"Elapsed time ({status}): {duration:.2f} s",
                                extra={
                                    "event": "turn_duration",
                                    "data": {
                                        "duration_seconds": duration,
                                        "status": status,
                                    },
                                },
                            )
                            diagnostics.summary()
        finally:
            await store.close()
    except asyncio.CancelledError:
        logger.info("Session interrupted.", extra={"event": "session_interrupted"})
        raise
    except Exception:
        logger.exception("Application failed.", extra={"event": "application_error"})
        raise
    finally:
        if observability is not None:
            await observability.close()
        logger.info("Session closed.", extra={"event": "session_closed"})
        close_logging(logger)


def main():
    parser = argparse.ArgumentParser(
        description="Chat with local articles with direct agent tools and optional MCP capabilities."
    )
    parser.add_argument(
        "--session-id",
        default=getpass.getuser(),
        help="Conversation identity; reuse to resume, change for a separate user/chat.",
    )
    parser.add_argument(
        "--ingest-only",
        action="store_true",
        help="Prepare the local article index and CSV data, then exit.",
    )
    parser.add_argument(
        "--mcp-config",
        type=Path,
        help="Optional MCP JSON configuration; use mcp.exa.json for Exa web search/fetch.",
    )
    parser.add_argument(
        "--hide-activity",
        action="store_true",
        help="Hide activity updates initially; /activity or Ctrl+T toggles visibility.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Show developer diagnostics, including full retrieved chunks, on stderr.",
    )
    args = parser.parse_args()
    try:
        asyncio.run(run(args))
    except (KeyboardInterrupt, asyncio.CancelledError):
        print("\nSession ended.")
    except Exception as error:  # noqa: BLE001 - final CLI error boundary
        print(f"Startup failed: {type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

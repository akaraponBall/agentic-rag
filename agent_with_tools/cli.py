import argparse
import asyncio
import getpass
import json
import math
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from typing import Any

from agents import (
    Agent,
    FunctionTool,
    ModelSettings,
    SQLiteSession,
)
from agents.exceptions import ModelBehaviorError
from agents.tool_context import ToolContext
from openai import APITimeoutError, AsyncOpenAI
from openai.types.shared import Reasoning
from rich.text import Text

from .articles.tools import read_article_chunk, search_articles
from .config import Settings
from .context import AgentContext
from .harness.jobs import Jobs
from .harness.limits import MIN_OUTPUT_TOKENS, ToolCallLimit
from .harness.plugins import load_plugins
from .logging_config import close_logging, configure_logging, log_tool_call
from .mcp_connections import connect_mcp_servers
from .model import ModelCaller
from .observability import Observability
from .prompts import INSTRUCTIONS
from .structured.catalog import catalog_path, csv_root, local_principal, scan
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
    elif isinstance(error, ModelBehaviorError) and "max_output_tokens" in detail:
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


class Diagnostics(ToolCallLimit):
    """Enforce limits and summarize results; local tools own their invocation logs."""

    def __init__(self, logger, settings, tool_schemas, activity=None):
        super().__init__(getattr(settings, "max_tool_calls", 10))
        self.logger, self.settings, self.tool_schemas = logger, settings, tool_schemas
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
            # A thread keeps the loop, and so background jobs, running meanwhile.
            # shortcut: the read cannot be cancelled; fine for piped input.
            return await asyncio.to_thread(sys.stdin.readline)
        raise RuntimeError(
            "This CLI needs an asyncio terminal reader; use Linux/macOS or WSL."
        )
    try:
        return await future
    finally:
        loop.remove_reader(sys.stdin.fileno())


def state_dir(settings, principal):
    """Identity stays in core; CSV users keep their principal-scoped state path."""
    if not scan(csv_root(settings)):
        return settings.state
    path = catalog_path(settings.state, principal).parent
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


async def run(args):
    settings = Settings.load()
    principal = local_principal()
    local_state = state_dir(settings, principal)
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
        # Plugins close in reverse order, before the shared model client.
        async with AsyncExitStack() as stack:
            client = await stack.enter_async_context(
                AsyncOpenAI(
                    base_url=settings.endpoint,
                    api_key=settings.api_key,
                    timeout=60,
                    max_retries=1,
                )
            )
            app = SimpleNamespace(
                settings=settings,
                logger=logger,
                client=client,
                busy=terminal.busy,
                principal=principal,
                state_dir=local_state,
                ingest_only=args.ingest_only,
            )
            plugins = await load_plugins(app, stack)
            if args.ingest_only:
                return
            context = AgentContext(
                **{name: plugin.resource for name, plugin in plugins.items()}
            )
            tools = [tool for plugin in plugins.values() for tool in plugin.tools]
            # Sub-agents get only tools the manifests do not mark as writes.
            read_only = [
                tool
                for plugin in plugins.values()
                for tool in plugin.tools
                if tool.name not in plugin.writes
            ]
            jobs = Jobs(
                read_only,
                run=observability.run_turn,
                session_key=lambda: session_key,
                notify=terminal.notify,
                logger=logger,
                max_turns=settings.max_turns,
                max_tool_calls=settings.max_tool_calls,
            )
            # Runs before plugins close, so a running job stops first.
            stack.push_async_callback(jobs.close)
            tools.append(jobs.tool)
            instructions = INSTRUCTIONS + "".join(
                plugin.instructions for plugin in plugins.values()
            )
            scopes = [plugin.scope for plugin in plugins.values() if plugin.scope]

            async def scoped_key():
                return ":".join([args.session_id, *[await scope() for scope in scopes]])

            mcp_servers = await stack.enter_async_context(
                connect_mcp_servers(args.mcp_config, logger)
            )
            tool_schemas = [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.params_json_schema,
                }
                for tool in tools
                if isinstance(tool, FunctionTool)
            ]
            for server in mcp_servers:
                tool_schemas.extend(
                    tool.model_dump(mode="json", by_alias=True)
                    for tool in await server.list_tools()
                )
            session_key = await scoped_key()
            session = SQLiteSession(
                session_key, db_path=local_state / "conversations.sqlite3"
            )
            stack.callback(lambda: session.close())
            logger.info(
                f"[memory] SQLiteSession {session_key} | /reset clears this conversation; Ctrl+C exits.",
                extra={
                    "event": "session",
                    "console": True,
                    "data": {"session_id": session_key},
                },
            )
            agent = Agent[AgentContext](
                name="local assistant",
                instructions=instructions,
                model=ModelCaller(
                    model=settings.model,
                    openai_client=client,
                    logger=logger,
                ),
                model_settings=ModelSettings(
                    max_tokens=max(settings.output_tokens, MIN_OUTPUT_TOKENS),
                    parallel_tool_calls=False,
                    reasoning=(
                        Reasoning(effort=settings.reasoning_effort)
                        if settings.reasoning_effort is not None
                        else None
                    ),
                ),
                tools=list(tools),
                mcp_servers=mcp_servers,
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
                if question == "/jobs" or question.split(maxsplit=1)[0] == "/job":
                    terminal.output.print(jobs.command(question), soft_wrap=True)
                    continue
                if question.startswith("/") and question != "/reset":
                    terminal.output.print(
                        "Unknown command. Use /help for available commands."
                    )
                    continue
                # Plugin scopes change the key when data or access changes.
                if (key := await scoped_key()) != session_key:
                    session.close()
                    session_key = key
                    session = SQLiteSession(
                        session_key,
                        db_path=local_state / "conversations.sqlite3",
                    )
                if question == "/reset":
                    await session.clear_session()
                    logger.info(
                        "[memory] Conversation cleared.",
                        extra={"event": "session_reset", "console": True},
                    )
                    continue
                history = await session.get_items()
                diagnostics = Diagnostics(
                    logger, settings, tool_schemas, terminal.activity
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
                loop = asyncio.get_running_loop()
                deadline = loop.time() + settings.timeout
                turn_timeout = asyncio.timeout_at(deadline)
                status = "failed"
                duration = None
                state = None
                try:
                    async with turn_timeout:
                        while True:
                            with terminal.turn_activity():
                                result = await observability.run_turn(
                                    agent,
                                    question,
                                    state=state,
                                    context=context,
                                    session=session,
                                    hooks=diagnostics,
                                    max_turns=settings.max_turns,
                                    session_id=session_key,
                                )
                            if not result.interruptions:
                                break
                            state = result.to_state()
                            # The user's decision time is outside the turn budget.
                            paused = loop.time()
                            turn_timeout.reschedule(None)
                            for item in result.interruptions:
                                terminal.output.print(
                                    Text(f"Approve {item.name} {item.arguments}? [y/n]")
                                )
                                answer = await terminal.ask(terminal_input)
                                if answer.strip().lower() in {"y", "yes"}:
                                    state.approve(item)
                                else:
                                    state.reject(item)
                            deadline += loop.time() - paused
                            turn_timeout.reschedule(deadline)
                    duration = perf_counter() - submitted_at
                    status = "completed"
                    logger.info(
                        str(result.final_output),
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
                    await session.clear_session()
                    await session.add_items(history)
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
        help="Run the direct ingestion tool at startup and exit.",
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

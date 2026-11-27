import argparse
import asyncio
import getpass
import json
import math
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter
from typing import Any

from agents import (
    Agent,
    ModelSettings,
    RunHooks,
    SQLiteSession,
)
from agents.exceptions import ModelBehaviorError
from agents.tool_context import ToolContext
from openai import APITimeoutError, AsyncOpenAI
from openai.types.shared import Reasoning

from .config import Settings
from .logging_config import close_logging, configure_logging
from .mcp_connections import connect_mcp_servers
from .model import ModelCaller
from .observability import Observability
from .prompts import INSTRUCTIONS
from .store import KnowledgeStore
from .structured.catalog import Catalog, scan
from .terminal import HELP, Terminal
from .tools import (
    get_document_relationships,
    get_event_timeline,
    ingest_articles,
    log_tool_call,
    read_article_chunk,
    read_document,
    search_articles,
    search_document_graph,
    search_temporal_documents,
)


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


class Diagnostics(RunHooks[KnowledgeStore]):
    """Enforce limits and summarize results; local tools own their invocation logs."""

    def __init__(self, logger, settings, tool_schemas, activity=None):
        self.logger, self.settings, self.tool_schemas = logger, settings, tool_schemas
        self.tool_calls = 0
        self.max_tool_calls = getattr(settings, "max_tool_calls", 10)
        self.chunks = set()
        self.activity = activity or (lambda message: None)
        self.model_calls = 0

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
        self.tool_calls += 1
        if self.tool_calls > self.max_tool_calls:
            raise RuntimeError(
                f"Per-turn limit of {self.max_tool_calls} tool calls reached "
                f"(MAX_TOOL_CALLS_PER_TURN={self.max_tool_calls})"
            )
        name = getattr(tool, "name", "")
        self.activity(
            {
                "search_csv": "Finding CSV datasets…",
                "inspect_csv": "Inspecting CSV columns…",
                "query_csv": "Querying CSV records…",
                "search_articles": "Searching internal articles…",
                "read_article_chunk": "Reading an article passage and surrounding context…",
                "search_document_graph": "Finding documents and graph metadata…",
                "get_document_relationships": "Finding related documents…",
                "read_document": "Reading original document text…",
                "search_temporal_documents": "Finding related reports and developments…",
                "get_event_timeline": "Reading the event timeline and source evidence…",
                "web_search_exa": "Searching the web with Exa…",
                "web_fetch_exa": "Fetching web page content with Exa…",
            }.get(name, "Running an external tool…")
        )
        # Local tools log inside their implementations; external MCP tools use this hook.
        if tool is not None and not any(
            tool is local_tool
            for local_tool in (
                search_articles,
                read_article_chunk,
                search_document_graph,
                get_document_relationships,
                read_document,
                search_temporal_documents,
                get_event_timeline,
            )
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
            self.logger.info(
                "CSV tool returned.",
                extra={"event": "tool_result", "data": {"tool": tool.name}},
            )
            return
        try:
            data = tool_payload(result)
        except (ValueError, TypeError):
            data = {"error_or_unparsed_result": str(result)}
        # Document discovery can return chunk references without passage text.
        # Only complete evidence chunks belong in the per-turn passage display.
        chunk_fields = {"chunk_id", "source", "line_start", "line_end", "text"}
        returned = [
            chunk
            for chunk in data.get("chunks", [])
            if isinstance(chunk, dict) and chunk_fields <= chunk.keys()
        ]
        metadata = any(
            key in data for key in ("documents", "relationships", "document")
        )
        if "chunks" not in data or metadata or len(returned) != len(data["chunks"]):
            displayed = {key: value for key, value in data.items() if key != "chunks"}
            counts = {
                key: len(data[key])
                for key in ("documents", "relationships")
                if isinstance(data.get(key), list)
            }
            self.logger.info(
                f"[tool result] {tool.name}: {json.dumps(displayed, ensure_ascii=False)}",
                extra={
                    "event": "tool_result",
                    "data": {"tool": tool.name, **counts},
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
            return sys.stdin.readline()
        raise RuntimeError(
            "This CLI needs an asyncio terminal reader; use Linux/macOS or WSL."
        )
    try:
        return await future
    finally:
        loop.remove_reader(sys.stdin.fileno())


@asynccontextmanager
async def csv_worker(catalog, client, settings, logger):
    task = None
    if catalog and catalog.aliases:
        from .structured.enrichment import enrich

        task = asyncio.create_task(enrich(catalog, client, settings.model, logger))
    try:
        yield
    finally:
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception as error:  # noqa: BLE001 - background enrichment is optional
                logger.warning("CSV enrichment stopped (%s).", type(error).__name__)


async def run(args):
    settings = Settings.load()

    csv_root = Path(
        os.getenv("RAG_CSV_DIR", settings.articles.parent / "structured_data")
    ).resolve()
    paths = scan(csv_root)
    principal = f"uid-{os.getuid()}"
    csv_catalog = Catalog(csv_root, principal) if paths else None
    local_state = settings.state / "structured" / principal if paths else settings.state
    if paths:
        local_state.mkdir(mode=0o700, parents=True, exist_ok=True)
    logger, log_path = configure_logging(
        local_state,
        args.session_id,
        (
            settings.api_key,
            settings.embedding_key,
            settings.falkordb_username,
            settings.falkordb_password,
            os.getenv("PGPASSWORD"),
            os.getenv("RAG_CSV_DSN"),
            os.getenv("LANGFUSE_PUBLIC_KEY"),
            os.getenv("LANGFUSE_SECRET_KEY"),
        ),
        verbose=args.verbose,
    )
    logger.info(
        f"Local Agentic RAG | LLM: {settings.model} with reasoning: {settings.reasoning_effort} | embeddings: {settings.embedding_model}\n"
        f"Articles: {settings.articles}\nConversation log: {log_path}",
        extra={"event": "startup", "console": True},
    )
    terminal = Terminal(log_path.with_suffix(".history"))
    terminal.activity_visible = not getattr(args, "hide_activity", False)
    terminal.welcome(settings.model, log_path)
    observability = None
    try:
        observability = (
            Observability(logger, settings, private=True)
            if paths
            else Observability(logger, settings)
        )
        store = KnowledgeStore(settings, logger)
        store.background_graph = not args.ingest_only
        try:
            # Invoke the decorated administration tool ourselves, before the agent
            # exists. The model only receives search/read tools during conversation.
            with terminal.busy("Preparing article index…"):
                manifest = await ingest_articles.on_invoke_tool(
                    ToolContext(
                        context=store,
                        tool_name="ingest_articles",
                        tool_call_id="startup-ingestion",
                        tool_arguments="{}",
                    ),
                    "{}",
                )
            csv_tools = []
            instructions = INSTRUCTIONS
            if csv_catalog:
                from .structured.tools import INSTRUCTIONS as CSV_INSTRUCTIONS
                from .structured.tools import TOOLS

                with terminal.busy("Preparing CSV datasets…"):
                    await asyncio.to_thread(csv_catalog.prepare, paths, logger)
                store.csv = csv_catalog
                if await asyncio.to_thread(csv_catalog.search, ""):
                    csv_tools = TOOLS
                    instructions += CSV_INSTRUCTIONS
            if args.ingest_only:
                return
            async with connect_mcp_servers(args.mcp_config, logger) as mcp_servers:
                tools = [search_articles, read_article_chunk, *csv_tools]
                if settings.temporal_mode != "off":
                    tools.extend(
                        [
                            search_document_graph,
                            get_document_relationships,
                            read_document,
                            search_temporal_documents,
                            get_event_timeline,
                        ]
                    )
                tool_schemas = [
                    {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.params_json_schema,
                    }
                    for tool in tools
                ]
                for server in mcp_servers:
                    tool_schemas.extend(
                        tool.model_dump(mode="json", by_alias=True)
                        for tool in await server.list_tools()
                    )
                session_fingerprint = manifest.get(
                    "qdrant_fingerprint", manifest["fingerprint"]
                )
                session_key = f"{args.session_id}:{session_fingerprint[:16]}"
                session = SQLiteSession(
                    session_key, db_path=local_state / "conversations.sqlite3"
                )
                logger.info(
                    f"[memory] SQLiteSession {session_key} | /reset clears this conversation; Ctrl+C exits.",
                    extra={
                        "event": "session",
                        "console": True,
                        "data": {"session_id": session_key},
                    },
                )
                try:
                    async with (
                        AsyncOpenAI(
                            base_url=settings.endpoint,
                            api_key=settings.api_key,
                            timeout=60,
                            max_retries=1,
                        ) as client,
                        csv_worker(csv_catalog, client, settings, logger),
                    ):
                        agent = Agent[KnowledgeStore](
                            name="local assistant",
                            instructions=instructions,
                            model=ModelCaller(
                                model=settings.model,
                                openai_client=client,
                                logger=logger,
                            ),
                            model_settings=ModelSettings(
                                max_tokens=settings.output_tokens,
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
                            if question.startswith("/") and question != "/reset":
                                terminal.output.print(
                                    "Unknown command. Use /help for available commands."
                                )
                                continue
                            if csv_catalog:
                                # Recompute access before loading any prior CSV results.
                                scope = await asyncio.to_thread(csv_catalog.scope)
                                scoped_key = f"{args.session_id}:{session_fingerprint[:16]}:{scope}"
                                if session_key != scoped_key:
                                    session.close()
                                    session_key = scoped_key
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
                            turn_timeout = asyncio.timeout(settings.timeout)
                            status = "failed"
                            duration = None
                            try:
                                with terminal.turn_activity():
                                    async with turn_timeout:
                                        result = await observability.run_turn(
                                            agent,
                                            question,
                                            context=store,
                                            session=session,
                                            hooks=diagnostics,
                                            max_turns=settings.max_turns,
                                            session_id=session_key,
                                        )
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
                finally:
                    session.close()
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

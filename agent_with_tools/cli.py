import argparse
import asyncio
import getpass
import io
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from agents import (
    SQLiteSession,
)
from openai import AsyncOpenAI
from rich.text import Text

from .harness.config import Settings, local_principal
from .harness.context import AgentContext
from .harness.diagnostics import Diagnostics
from .harness.jobs import Jobs
from .harness.logging_config import close_logging, configure_logging
from .harness.mcp_connections import activity_labels as mcp_activity
from .harness.mcp_connections import connect_mcp_servers
from .harness.observability import Observability
from .harness.plugins import activity_labels as plugin_activity
from .harness.plugins import load_plugins, plugin_state_dir
from .harness.prompts import INSTRUCTIONS
from .harness.turn import build_agent, list_tool_schemas, run_question
from .terminal import HELP, Terminal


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


def local_command(question, terminal, jobs):
    """Handle a command that never reaches the model; False if `question` is not one."""
    if question == "/help":
        terminal.output.print(HELP)
    elif question == "/clear":
        terminal.clear()
    elif question.split(maxsplit=1)[0] == "/activity":
        terminal.activity_command(question)
    elif question == "/jobs" or question.split(maxsplit=1)[0] == "/job":
        terminal.output.print(jobs.command(question), soft_wrap=True)
    elif question.startswith("/") and question != "/reset":
        terminal.output.print("Unknown command. Use /help for available commands.")
    else:
        return False
    return True


def confirmer(terminal):
    """The terminal's answer to an approval: print the call, read y/n."""

    async def confirm(item):
        terminal.output.print(Text(f"Approve {item.name} {item.arguments}? [y/n]"))
        answer = await terminal.ask(terminal_input)
        return answer.strip().lower() in {"y", "yes"}

    return confirm


async def run(args):
    settings = Settings.load()
    principal = local_principal()
    local_state = plugin_state_dir(settings, principal)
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
            self_logged = {
                name for plugin in plugins.values() for name in plugin.logs_calls
            }
            results_logged = {
                name for plugin in plugins.values() for name in plugin.logs_results
            }
            labels = plugin_activity() | mcp_activity(args.mcp_config)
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
            tool_schemas = await list_tool_schemas(tools, mcp_servers)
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
            agent = build_agent(
                settings, client, logger, instructions, tools, mcp_servers
            )
            while True:
                line = await terminal.ask(terminal_input)
                submitted_at = perf_counter()
                if not line or line.strip().lower() in {"/exit", "/quit"}:
                    break
                question = line.strip()
                if not question or local_command(question, terminal, jobs):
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
                diagnostics = Diagnostics(
                    logger,
                    settings,
                    tool_schemas,
                    terminal.activity,
                    self_logged,
                    labels=labels,
                    results_logged=results_logged,
                )
                await run_question(
                    question,
                    submitted_at,
                    agent=agent,
                    context=context,
                    session=session,
                    session_key=session_key,
                    diagnostics=diagnostics,
                    observability=observability,
                    activity=terminal.turn_activity,
                    confirm=confirmer(terminal),
                    logger=logger,
                    settings=settings,
                    log_path=log_path,
                )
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
    # Windows pipes default to the ANSI code page, which cannot carry Thai or "✓".
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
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

"""One turn: build the agent, run a question to an answer, resolve approvals."""

import asyncio
from time import perf_counter

from agents import Agent, FunctionTool, ModelSettings
from agents.exceptions import ModelBehaviorError
from openai import APITimeoutError
from openai.types.shared import Reasoning

from .context import AgentContext
from .limits import MIN_OUTPUT_TOKENS
from .model import ModelCaller
from .prompts import REJECTED_TOOL_MESSAGE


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


def build_agent(settings, client, logger, instructions, tools, mcp_servers):
    return Agent[AgentContext](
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


async def list_tool_schemas(tools, mcp_servers):
    schemas = [
        {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.params_json_schema,
        }
        for tool in tools
        if isinstance(tool, FunctionTool)
    ]
    for server in mcp_servers:
        schemas.extend(
            tool.model_dump(mode="json", by_alias=True)
            for tool in await server.list_tools()
        )
    return schemas


async def decide(interruptions, state, confirm):
    """Approve or reject each paused tool call; `confirm` asks the channel's user."""
    for item in interruptions:
        if await confirm(item):
            state.approve(item)
        else:
            state.reject(
                item,
                rejection_message=REJECTED_TOOL_MESSAGE.format(tool=item.name),
            )


async def run_question(
    question,
    submitted_at,
    *,
    agent,
    context,
    session,
    session_key,
    diagnostics,
    observability,
    activity,
    confirm,
    logger,
    settings,
    log_path,
):
    """Run one question to an answer; a failed turn leaves the session as it was."""
    history = await session.get_items()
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
                with activity():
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
                await decide(result.interruptions, state, confirm)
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
        status = "cancelled" if isinstance(error, asyncio.CancelledError) else "failed"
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

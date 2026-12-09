"""Responses-first model selection for OpenAI-compatible servers."""

import re
from typing import Any, TypedDict

from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentMiddleware,
    AgentState,
    ModelCallLimitMiddleware,
)
from langchain_openai import ChatOpenAI
from openai import APIStatusError, AsyncOpenAI

from .context import AgentContext


def responses_unsupported(error: APIStatusError) -> bool:
    """Recognize missing routes and explicit API capability errors only."""
    body = error.body
    if isinstance(body, dict):
        body = body.get("error", body)
    if isinstance(body, dict):
        message = str(body.get("message", "")).lower()
        code = str(body.get("code", "")).lower()
    else:
        message, code = str(body or "").lower(), ""

    # A missing model is not evidence that the endpoint is missing.
    if code in {"model_not_found", "invalid_model", "model_not_available"} or (
        "model" in message
        and any(
            term in message for term in ("not found", "does not exist", "unknown model")
        )
    ):
        return False
    if error.status_code in {404, 405, 501}:
        return True
    return error.status_code in {400, 422} and bool(
        re.search(
            r"\bresponses(?: api| endpoint| route)?[\"'`]?\s+(?:is |are )?"
            r"(?:not supported|unsupported|not implemented|unavailable)"
            r"|(?:does not support|doesn't support|unsupported|not implemented)"
            r"\s+(?:the )?(?:/v1/)?responses\b",
            message,
        )
    )


class OutputTokenLimitError(RuntimeError):
    """The provider stopped before returning a complete model response."""


class ChatClientOptions(TypedDict):
    model: str
    api_key: str
    base_url: str
    async_client: object
    root_async_client: AsyncOpenAI
    disable_streaming: bool


class ModelCaller(AgentMiddleware[AgentState, AgentContext]):
    """Retry an unsupported Responses call with Chat Completions for this process."""

    def __init__(
        self, model, openai_client: AsyncOpenAI, logger, *, output_tokens, effort=None
    ):
        options: ChatClientOptions = {
            "model": model,
            "api_key": openai_client.api_key,
            "base_url": str(openai_client.base_url),
            "async_client": openai_client.chat.completions,
            "root_async_client": openai_client,
            "disable_streaming": True,
        }
        self.responses = ChatOpenAI(
            **options,
            use_responses_api=True,
            use_previous_response_id=False,
            max_tokens=output_tokens,
            reasoning={"effort": effort} if effort is not None else None,
        )
        self.chat = ChatOpenAI(
            **options,
            use_responses_api=False,
            extra_body={"max_tokens": output_tokens},
            reasoning_effort=effort,
        )
        self.active = self.responses
        self.logger = logger

    async def awrap_model_call(self, request, handler):
        try:
            response = await handler(self._request(request))
        except APIStatusError as error:
            if self.active is not self.responses or not responses_unsupported(error):
                raise
            self.active = self.chat
            self.logger.warning(
                "[model API] Responses is unsupported; switching to Chat Completions for this process.",
                extra={
                    "event": "model_api_fallback",
                    "console": True,
                    "data": {
                        "api": "chat_completions",
                        "status_code": error.status_code,
                    },
                },
            )
            response = await handler(self._request(request))
        for message in response.result:
            metadata = message.response_metadata
            incomplete = metadata.get("incomplete_details") or {}
            if (
                metadata.get("finish_reason") == "length"
                or metadata.get("normalized_finish_reason") == "length"
                or incomplete.get("reason") == "max_output_tokens"
            ):
                raise OutputTokenLimitError("Model output reached max_output_tokens.")
            # LangGraph owns state identities. The provider ID remains in metadata.
            message.id = None
        return response

    def _request(self, request):
        return request.override(
            model=self.active,
            model_settings={"parallel_tool_calls": False} if request.tools else {},
        )


def build_agent(settings, client, logger, *, instructions, tools, middleware):
    model = ModelCaller(
        settings.model,
        client,
        logger,
        output_tokens=settings.output_tokens,
        effort=settings.reasoning_effort,
    )
    hooks: list[AgentMiddleware[Any, AgentContext]] = [
        ModelCallLimitMiddleware(run_limit=settings.max_turns, exit_behavior="error"),
        *middleware,
        model,
    ]
    return create_agent(
        model.responses,
        tools,
        name="local assistant",
        system_prompt=instructions,
        context_schema=AgentContext,
        middleware=hooks,
    )

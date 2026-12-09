"""Responses-first model selection for OpenAI-compatible servers."""

import re

from agents import Model, OpenAIChatCompletionsModel, OpenAIResponsesModel
from openai import APIStatusError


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


class ModelCaller(Model):
    """Remember a compatibility fallback for this CLI process, without replaying turns.

    Both adapters receive the complete SQLite-backed history. No server-side
    response chaining is used, so the same input can be sent to either API.
    """

    def __init__(self, model, openai_client, logger):
        self.responses = OpenAIResponsesModel(model=model, openai_client=openai_client)
        self.chat = OpenAIChatCompletionsModel(model=model, openai_client=openai_client)
        self.active = self.responses
        self.logger = logger

    def _fallback(self, error):
        if self.active is not self.responses or not responses_unsupported(error):
            return False
        self.active = self.chat
        self.logger.warning(
            "[model API] Responses is unsupported; switching to Chat Completions for this process.",
            extra={
                "event": "model_api_fallback",
                "console": True,
                "data": {"api": "chat_completions", "status_code": error.status_code},
            },
        )
        return True

    async def get_response(self, *args, **kwargs):
        try:
            return await self.active.get_response(*args, **kwargs)
        except APIStatusError as error:
            if not self._fallback(error):
                raise
        return await self.active.get_response(*args, **kwargs)

    async def stream_response(self, *args, **kwargs):
        emitted = False
        try:
            async for event in self.active.stream_response(*args, **kwargs):
                emitted = True
                yield event
            return
        except APIStatusError as error:
            # Never replay a request after any output has reached the caller.
            if emitted or not self._fallback(error):
                raise
        async for event in self.active.stream_response(*args, **kwargs):
            yield event

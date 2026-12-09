"""Optional Langfuse tracing, independent of model hosting and JSONL diagnostics."""

import asyncio
import os
from contextlib import contextmanager

from langchain.messages import AIMessage
from langsmith import tracing_context


def redact_value(value, secrets):
    """Redact credentials in plain text and serialized third-party span payloads."""
    import json

    if isinstance(value, str):
        for secret in secrets:
            if secret and secret != "local":
                value = value.replace(
                    json.dumps(secret, ensure_ascii=False)[1:-1], "[REDACTED]"
                )
                value = value.replace(secret, "[REDACTED]")
        return value
    if isinstance(value, dict):
        return {key: redact_value(item, secrets) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_value(item, secrets) for item in value]
    return value


class Observability:
    def __init__(self, logger, settings, *, private=False):
        self.logger = logger
        self.client = None
        self.provider = None
        if private:
            logger.info(
                "Cloud tracing disabled for CSV sessions.",
                extra={"event": "observability"},
            )
            return
        flag = os.getenv("LANGFUSE_ENABLED", "auto").strip().lower()
        if flag not in {"auto", "true", "false"}:
            raise ValueError("LANGFUSE_ENABLED must be auto, true, or false.")
        public = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
        secret = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
        if flag == "false" or (flag == "auto" and not public and not secret):
            logger.info("Langfuse tracing disabled.", extra={"event": "observability"})
            return
        if not public or not secret:
            raise ValueError(
                "Set both LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY, or LANGFUSE_ENABLED=false."
            )

        # Settings.load() has already loaded .env before these imports.
        from langfuse import Langfuse
        from langfuse.types import MaskOtelSpansResult, OtelSpanPatch
        from opentelemetry.sdk.trace import SpanLimits, TracerProvider

        secrets = (
            settings.api_key,
            getattr(settings, "private_model_name", None),
            settings.embedding_key,
            public,
            secret,
        )

        def mask_spans(*, params):
            return MaskOtelSpansResult(
                span_patches={
                    identifier: OtelSpanPatch(
                        set_attributes={
                            key: redact_value(value, secrets)
                            for key, value in span.attributes.items()
                        }
                    )
                    for identifier, span in params.spans.items()
                }
            )

        # OpenInference flattens history, messages and tool schemas into individual
        # attributes. OTel's default 128 can evict model identity and raw payloads.
        # Keep a finite budget while respecting explicit deployment overrides.
        attribute_limit = int(
            os.getenv(
                "OTEL_SPAN_ATTRIBUTE_COUNT_LIMIT",
                os.getenv("OTEL_ATTRIBUTE_COUNT_LIMIT", "4096"),
            )
        )
        self.provider = TracerProvider(
            span_limits=SpanLimits(max_span_attributes=attribute_limit)
        )
        self.public_key = public
        self.client = Langfuse(
            public_key=public,
            secret_key=secret,
            base_url=os.getenv("LANGFUSE_BASE_URL") or "https://cloud.langfuse.com",
            tracer_provider=self.provider,
            mask_otel_spans=mask_spans,
        )
        logger.info("Langfuse tracing enabled.", extra={"event": "observability"})

    @property
    def enabled(self):
        return self.client is not None

    @contextmanager
    def turn(self, question, session_id, model):
        client = self.client
        if client is None:
            yield None
            return
        from langfuse import propagate_attributes

        with (
            client.start_as_current_observation(
                name="rag-turn", input=question, metadata={"agent_name": model}
            ) as observation,
            propagate_attributes(session_id=session_id, tags=["agentic-rag"]),
        ):
            trace_id = client.get_current_trace_id()
            self.logger.info(
                "Langfuse trace created.",
                extra={
                    "event": "langfuse_trace",
                    "data": {"trace_id": trace_id},
                },
            )
            try:
                yield observation
            except BaseException as error:
                observation.update(level="ERROR", status_message=type(error).__name__)
                raise

    async def run_turn(
        self, agent, question, *, messages, context, session_id, recursion_limit
    ):
        with (
            self.turn(question, session_id, agent.name) as observation,
            tracing_context(enabled=False),
        ):
            config = {"recursion_limit": recursion_limit}
            if self.client is not None:
                from langfuse.langchain import CallbackHandler

                config["callbacks"] = [CallbackHandler(public_key=self.public_key)]
            result = await agent.ainvoke(
                {"messages": messages}, config=config, context=context
            )
            final = result["messages"][-1]
            if (
                result.get("__interrupt__")
                or not isinstance(final, AIMessage)
                or final.tool_calls
                or final.invalid_tool_calls
            ):
                raise RuntimeError("Agent stopped before returning a final answer.")
            if observation is not None:
                observation.update(output=final.text)
            return result

    async def close(self):
        if self.client is not None:
            try:
                await asyncio.to_thread(self.client.shutdown)
            except Exception:  # noqa: BLE001 - telemetry must not fail CLI shutdown
                self.logger.warning(
                    "Langfuse shutdown failed; some traces may not have been delivered.",
                    extra={"event": "observability_error"},
                )
        if self.provider is not None:
            await asyncio.to_thread(self.provider.shutdown)

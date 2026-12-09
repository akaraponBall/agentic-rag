"""Optional Langfuse tracing, independent of model hosting and JSONL diagnostics."""

import asyncio
import os
from contextlib import contextmanager

from agents import (
    RunConfig,
    Runner,
    RunState,
    set_trace_processors,
    set_tracing_disabled,
)
from agents.extensions import ToolOutputTrimmer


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
        self.instrumentor = None
        self.provider = None
        # Remove the default OpenAI exporter even when tracing is disabled.
        set_tracing_disabled(True)
        set_trace_processors([])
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
        from openinference.instrumentation.openai_agents import OpenAIAgentsInstrumentor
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
        self.client = Langfuse(
            public_key=public,
            secret_key=secret,
            base_url=os.getenv("LANGFUSE_BASE_URL") or "https://cloud.langfuse.com",
            tracer_provider=self.provider,
            mask_otel_spans=mask_spans,
        )
        self.instrumentor = OpenAIAgentsInstrumentor()
        self.instrumentor.instrument(
            tracer_provider=self.provider, exclusive_processor=True
        )
        set_tracing_disabled(False)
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
        self, agent, question, *, session_id, state: RunState | None = None, **kwargs
    ):
        """Run `question`, or resume `state`; the trace input stays the question."""
        with self.turn(question, session_id, agent.name) as observation:
            result = await Runner.run(
                agent,
                question if state is None else state,
                run_config=RunConfig(
                    tracing_disabled=not self.enabled,
                    trace_include_sensitive_data=True,
                    workflow_name="AI assistant workflow",
                    group_id=session_id,
                    # Model input only; the session keeps full tool outputs.
                    call_model_input_filter=ToolOutputTrimmer(recent_turns=2),
                ),
                **kwargs,
            )
            # An interrupted result has no final output yet.
            if observation is not None and not result.interruptions:
                observation.update(output=str(result.final_output))
            return result

    async def close(self):
        set_tracing_disabled(True)
        if self.instrumentor is not None:
            self.instrumentor.uninstrument()
        set_trace_processors([])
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

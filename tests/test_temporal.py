"""Temporal evidence, publication safety, and bounded tools with deterministic adapters."""

import asyncio
import json
import logging
import re
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import patch

import httpx2 as httpx
import numpy as np
from agents import Agent, RunConfig, Runner, SQLiteSession
from agents.tool_context import ToolContext
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletion

from agent_with_tools.config import Settings
from agent_with_tools.documents import digest
from agent_with_tools.model import ModelCaller
from agent_with_tools.store import KnowledgeStore
from agent_with_tools.temporal import (
    TemporalModelError,
    safe_failure,
    validate_model_response,
)
from agent_with_tools.temporal_models import (
    MatchDecision,
    Span,
    WindowExtraction,
    parse_time,
)
from agent_with_tools.temporal_retrieval import (
    TemporalRetrieval,
    publication_visible,
    query_filters,
    timeline_page,
)
from agent_with_tools.tools import get_event_timeline, search_temporal_documents


class Sparse:
    def vector(self, text):
        terms = sorted(
            {int(digest(t)[:8], 16) for t in re.findall(r"\w+", text.lower())}
        )
        return SimpleNamespace(indices=np.array(terms), values=np.ones(len(terms)))

    def embed(self, texts):
        return (self.vector(t) for t in texts)

    def query_embed(self, text):
        yield self.vector(text)


class Dense:
    def __init__(self):
        self.embeddings = self
        self.calls = 0

    async def create(self, **kwargs):
        self.calls += 1
        return SimpleNamespace(
            data=[
                SimpleNamespace(index=i, embedding=[1.0, 0.0, 0.0])
                for i in range(len(kwargs["input"]))
            ]
        )

    async def close(self):
        pass


class Graph:
    records: ClassVar[dict] = {}
    fail = False
    extraction_calls = 0
    query_calls = 0

    def __init__(self, settings, name, workspace, generation, dimension):
        self.name, self.workspace, self.generation = name, workspace, generation
        self.closed = False

    async def open(self):
        if type(self).fail:
            raise ConnectionError("secret-password should never be exposed")
        return self

    async def initialize(self):
        self.records[self.name] = {"episodes": 0, "ready": False}

    async def health(self):
        if type(self).fail:
            raise ConnectionError("secret-password")
        record = self.records[self.name]
        if not record["ready"]:
            raise RuntimeError("not ready")
        return record

    async def extract(self, schema, instruction, data):
        type(self).extraction_calls += 1
        if schema is WindowExtraction:
            text = data["window_text"]
            subject = re.search(r"Incident: ([\w-]+)", text)
            date = re.search(r"Observed: ([\d-]+)", text)
            mentions = []
            if subject:
                mentions = [
                    {
                        "description": text.strip()[:500],
                        "kind": "flood",
                        "location": "River District",
                        "subject": subject[1],
                        "scope": "River District",
                        "incident_date": "2026-09-01"
                        if subject[1] == "flood-1"
                        else "2026-10-01",
                        "observation_date": date[1] if date else "",
                        "evidence_id": 0,
                    }
                ]
            return schema.model_validate(
                {
                    "published_time": None,
                    "publication_evidence_id": None,
                    "mentions": mentions,
                }
            )
        return MatchDecision(
            decision="same_event"
            if data["left"]["subject"] == data["right"]["subject"]
            else "different_event",
            left_mention_id=data["left"]["mention_id"],
            right_mention_id=data["right"]["mention_id"],
            explanation="Explicit incident identifier",
        )

    async def add_episode(self, chunk, reference, previous, context):
        self.records[self.name]["episodes"] += 1
        return self.generation + ":" + chunk["chunk_id"]

    async def publish_records(self, catalog):
        self.records[self.name]["ready"] = True

    async def verify_catalog(self, catalog):
        if len(catalog["episodes"]) != self.records[self.name]["episodes"]:
            raise ValueError("Episode coverage mismatch")

    async def discover(self, query):
        type(self).query_calls += 1
        return []

    async def close(self):
        self.closed = True


class TimeTests(unittest.TestCase):
    def test_temporal_settings_validation(self):
        s = Settings(
            "http://fixture/v1",
            "local",
            "fake",
            "fake",
            "http://fixture/v1",
            "local",
            Path("articles"),
            Path("state"),
        )
        for changes in (
            {"temporal_mode": "typo"},
            {"falkordb_port": 0},
            {"falkordb_port": 65536},
            {"graph_namespace": "unsafe-name"},
            {"graph_structured_output": "auto"},
            {"graph_llm_timeout": float("nan")},
            {"graph_query_timeout": 0},
            {"graph_source_timezone": "Mars/Unknown"},
            {"temporal_mode": "required", "graph_llm_max_tokens": 32768},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(s, **changes)

    def test_precision_timezone_and_explicit_buddhist_era(self):
        day = parse_time("2026-09-01")
        self.assertEqual(day.lower.isoformat(), "2026-08-31T17:00:00+00:00")
        self.assertEqual(day.precision, "day")
        self.assertEqual(parse_time("๑ กันยายน พ.ศ. ๒๕๖๙").lower, day.lower)
        self.assertEqual(parse_time("2026-09-01T02:00:00+09:00").lower, day.lower)
        for invalid in ("03/09/2026", "yesterday", "2026-02-30", "2026-09-01T00:00:00"):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                parse_time(invalid)

    def test_span_offsets_combining_marks_and_repeated_phrases(self):
        text = "น้ำท่วม\nrepeat\nrepeat"
        start = text.rindex("repeat")
        Span(start=start, end=start + 6, quote="repeat").validate_text(text)
        with self.assertRaises(ValueError):
            Span(start=0, end=6, quote="repeat").validate_text(text)

    def test_partial_publication_conservative_cutoff_and_exact_boundary(self):
        s = SimpleNamespace(graph_source_timezone="Asia/Bangkok")
        doc = {"published_time": parse_time("2026-09-03").model_dump(mode="json")}
        self.assertFalse(
            publication_visible(
                doc, query_filters(s, known_by="2026-09-03T12:00:00+07:00")
            )
        )
        self.assertTrue(
            publication_visible(doc, query_filters(s, known_by="2026-09-03"))
        )
        doc["published_time"] = parse_time("2026-09-04T00:00:00+07:00").model_dump(
            mode="json"
        )
        self.assertFalse(
            publication_visible(doc, query_filters(s, known_by="2026-09-03"))
        )
        self.assertTrue(
            publication_visible(
                doc, query_filters(s, known_by="2026-09-04T00:00:00+07:00")
            )
        )

    def test_timeline_diversity_and_stable_continuation(self):
        entries = list(range(25))
        first, more = timeline_page(entries, 0, 8)
        self.assertEqual((first[0], first[-1], more), (0, 24, True))
        result = first[:]
        page = 1
        while more:
            batch, more = timeline_page(entries, page, 8)
            result += batch
            page += 1
        self.assertEqual(sorted(result), entries)
        self.assertEqual(len(set(result)), 25)


class ModelResponseTests(unittest.TestCase):
    @staticmethod
    def response(content="{}", finish_reason="stop"):
        return ChatCompletion.model_validate(
            {
                "id": "fixture",
                "created": 0,
                "object": "chat.completion",
                "model": "fixture",
                "choices": [
                    {
                        "index": 0,
                        "finish_reason": finish_reason,
                        "message": {"role": "assistant", "content": content},
                    }
                ],
                "usage": {
                    "prompt_tokens": 100,
                    "completion_tokens": 4096,
                    "total_tokens": 4196,
                    "completion_tokens_details": {"reasoning_tokens": 4000},
                },
            }
        )

    def test_truncation_is_actionable_even_if_content_looks_like_valid_json(self):
        response = self.response(finish_reason="length")
        with self.assertRaises(TemporalModelError) as caught:
            validate_model_response(response, max_tokens=4096)
        self.assertEqual(caught.exception.code, "incomplete_output")
        self.assertEqual(caught.exception.diagnostics["completion_tokens"], 4096)
        self.assertEqual(caught.exception.diagnostics["reasoning_tokens"], 4000)
        message = safe_failure(caught.exception)
        self.assertIn("finish_reason=length", message)
        self.assertIn("RAG_GRAPH_LLM_MAX_TOKENS", message)
        self.assertIn("REASONING_EFFORT", message)

    def test_failure_diagnostics_do_not_expose_response_text(self):
        for reason in ("length", "tool_calls", "content_filter"):
            with (
                self.subTest(reason=reason),
                self.assertRaises(TemporalModelError) as caught,
            ):
                validate_model_response(
                    self.response("SECRET_MODEL_OUTPUT", reason), max_tokens=4096
                )
            self.assertNotIn("SECRET_MODEL_OUTPUT", safe_failure(caught.exception))
            self.assertNotIn(
                "SECRET_MODEL_OUTPUT", json.dumps(caught.exception.diagnostics)
            )
        response = self.response()
        malformed = response.model_copy(
            update={
                "choices": [
                    response.choices[0].model_copy(
                        update={"finish_reason": "SECRET_PROVIDER_FIELD"}
                    )
                ]
            }
        )
        with self.assertRaises(TemporalModelError) as caught:
            validate_model_response(malformed, max_tokens=4096)
        self.assertEqual(caught.exception.diagnostics["finish_reason"], "unknown")
        self.assertNotIn(
            "SECRET_PROVIDER_FIELD", json.dumps(caught.exception.diagnostics)
        )

    def test_empty_responses_are_distinct_from_completed_output(self):
        validate_model_response(self.response(), max_tokens=4096)
        for response, expected in (
            (self.response(None), "empty_output"),
            (self.response().model_copy(update={"choices": []}), "missing_choices"),
        ):
            with (
                self.subTest(expected=expected),
                self.assertRaises(TemporalModelError) as caught,
            ):
                validate_model_response(response, max_tokens=4096)
            self.assertEqual(caught.exception.code, expected)


class TemporalTests(unittest.IsolatedAsyncioTestCase):
    @property
    def manifest(self):
        return self.store.active_manifest()

    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        articles = self.root / "articles"
        articles.mkdir()
        self.settings = Settings(
            "http://fixture/v1",
            "local",
            "fake",
            "fake",
            "http://fixture/v1",
            "local",
            articles,
            self.root / "state",
            chunk_chars=1000,
            overlap_chars=0,
            temporal_mode="required",
        )
        self.dense = Dense()
        Graph.fail = False
        Graph.extraction_calls = Graph.query_calls = 0
        self.store = KnowledgeStore(
            self.settings,
            logging.getLogger("temporal-tests"),
            dense_client=self.dense,
            sparse_model=Sparse(),
            temporal_factory=Graph,
        )
        for name, date, observed, text, incident in [
            (
                "z-initial.md",
                "2026-09-01",
                "2026-09-01",
                "30 households. INITIALONLY",
                "flood-1",
            ),
            (
                "b-update.md",
                "2026-09-02",
                "2026-09-02",
                "80 households affected.",
                "flood-1",
            ),
            ("c-outcome.md", "2026-09-04", "2026-09-04", "Road reopened.", "flood-1"),
            (
                "a-retrospective.md",
                "2026-10-01",
                "2026-09-04",
                "Retrospective SECRET_FUTURE_CORRECTION",
                "flood-1",
            ),
            (
                "other.md",
                "2026-10-01",
                "2026-10-01",
                "Separate flood. FORBIDDENINCIDENT",
                "flood-2",
            ),
        ]:
            self.write(
                name, date, f"Incident: {incident}\nObserved: {observed}\n{text}\n"
            )

    def write(self, name, date, text):
        (self.settings.articles / name).write_text(text, encoding="utf-8")
        metadata = {"title": name, "published_time": date} if date else {"title": name}
        (self.settings.articles / (name + ".meta.json")).write_text(
            json.dumps(metadata)
        )

    async def asyncTearDown(self):
        await self.store.close()
        self.temp.cleanup()

    async def ready(self):
        await self.store.ingest()
        result = await self.store.search("INITIALONLY", 1)
        seed = result["chunks"][0]
        return seed["chunk_id"], seed["events"][0]

    async def test_four_report_expansion_and_historical_visibility(self):
        seed, event = await self.ready()
        self.assertEqual(len((await self.store.search("INITIALONLY", 1))["chunks"]), 1)
        retrieval = TemporalRetrieval(self.store)
        result = await retrieval.search("flood", seed_chunk_id=seed, limit=8)
        self.assertEqual(len(result["chunks"]), 4)
        self.assertNotIn("FORBIDDENINCIDENT", json.dumps(result))
        historical = await retrieval.timeline(event, known_by="2026-09-03")
        self.assertEqual(len(historical["chunks"]), 2)
        self.assertNotIn("SECRET_FUTURE", json.dumps(historical))
        self.assertNotIn("retrospective", json.dumps(historical))
        self.assertEqual(len((await retrieval.timeline(event))["chunks"]), 4)
        for chunk in result["chunks"]:
            text = (self.settings.articles / chunk["source"]).read_text()
            self.assertEqual(
                text[chunk["char_start"] : chunk["char_end"]], chunk["text"]
            )

    async def test_unchanged_reuse_no_extraction_and_no_query_extraction(self):
        _, event = await self.ready()
        calls = Graph.extraction_calls
        first = self.manifest.copy()
        self.assertTrue((await self.store.ingest())["reused"])
        self.assertEqual(self.manifest, first)
        await TemporalRetrieval(self.store).timeline(event)
        self.assertEqual(Graph.extraction_calls, calls)

    async def test_sidecar_only_change_reuses_qdrant_changes_session(self):
        await self.ready()
        first = self.manifest.copy()
        metadata = self.settings.articles / "b-update.md.meta.json"
        record = json.loads(metadata.read_text())
        record["title"] = "Changed metadata only"
        metadata.write_text(json.dumps(record))
        await self.store.ingest()
        self.assertEqual(self.manifest["collection"], first["collection"])
        self.assertNotEqual(self.manifest["fingerprint"], first["fingerprint"])
        self.assertTrue((self.settings.state / "previous-index.json").exists())

    async def test_malformed_input_fatal_even_optional_preserves_manifest(self):
        await self.ready()
        previous = self.store.manifest_path.read_bytes()
        self.store.settings = replace(self.settings, temporal_mode="optional")
        (self.settings.articles / "b-update.md.meta.json").write_text(
            '{"published_time":"2026-02-30"}'
        )
        with self.assertRaises(ValueError):
            await self.store.ingest()
        self.assertEqual(self.store.manifest_path.read_bytes(), previous)

    async def test_model_truncation_preserves_snapshot_and_journals_safe_details(self):
        await self.ready()
        previous = self.store.manifest_path.read_bytes()
        self.write(
            "new.md",
            "2026-09-05",
            "Incident: flood-1\nObserved: 2026-09-05\nNew report",
        )
        with self.assertRaises(TemporalModelError) as caught:
            validate_model_response(
                ModelResponseTests.response("SECRET_MODEL_OUTPUT", "length"),
                max_tokens=4096,
            )
        with (
            patch.object(Graph, "extract", side_effect=caught.exception),
            self.assertRaisesRegex(RuntimeError, "finish_reason=length"),
        ):
            await self.store.ingest()
        self.assertEqual(self.store.manifest_path.read_bytes(), previous)
        journals = [
            json.loads(p.read_text())
            for p in self.settings.state.glob("generations/*/journal.json")
        ]
        failure = next(j for j in journals if j["status"] == "failed")
        self.assertEqual(failure["stage"], "metadata_extraction")
        self.assertEqual(failure["model_diagnostics"]["completion_tokens"], 4096)
        self.assertNotIn("SECRET_MODEL_OUTPUT", json.dumps(failure))

    async def test_required_failure_keeps_old_pair_and_optional_never_attaches_it(self):
        await self.ready()
        first = self.manifest.copy()
        saved = self.store.manifest_path.read_bytes()
        self.write(
            "new.md",
            "2026-09-05",
            "Incident: flood-1\nObserved: 2026-09-05\nNew evidence",
        )
        Graph.fail = True
        with self.assertRaises(RuntimeError):
            await self.store.ingest()
        self.assertEqual(self.store.manifest_path.read_bytes(), saved)
        self.assertTrue(self.store.qdrant.collection_exists(first["collection"]))
        self.store.settings = replace(self.settings, temporal_mode="optional")
        await self.store.ingest()
        self.assertEqual(self.manifest["temporal"]["status"], "unavailable")
        self.assertIsNone(self.manifest["temporal"]["graph_name"])
        self.assertIsNone(self.store.temporal_adapter)
        self.assertNotEqual(self.manifest["collection"], first["collection"])
        result = await TemporalRetrieval(self.store).search(
            "flood", known_by="2026-09-03"
        )
        self.assertEqual(result["status"], "degraded")
        self.assertIn("NOT applied", result["retrieval"])
        self.assertNotIn("secret-password", json.dumps(result))

    async def test_stale_event_seed_cursor_and_catalog_corruption(self):
        _, event = await self.ready()
        retrieval = TemporalRetrieval(self.store)
        for kwargs in ({"event_id": "invented"}, {"seed_chunk_id": "invented"}):
            with self.assertRaisesRegex(ValueError, "Stale"):
                await retrieval.search("flood", **kwargs)
        with self.assertRaisesRegex(ValueError, "cursor"):
            await retrieval.timeline(event, cursor="corrupt")
        path = self.settings.state / self.manifest["temporal"]["catalog_path"]
        path.write_text(path.read_text() + " ")
        with self.assertRaisesRegex(ValueError, "checksum"):
            await retrieval.timeline(event)

    async def test_snapshot_reads_do_not_use_live_files(self):
        _, event = await self.ready()
        for path in self.settings.articles.glob("*.md"):
            path.unlink()
        result = await TemporalRetrieval(self.store).timeline(event)
        self.assertEqual(len(result["chunks"]), 4)

    async def test_unknown_publication_and_latest_observation(self):
        self.write(
            "unknown.md",
            None,
            "Incident: flood-1\nObserved: 2026-09-05\nUndated evidence",
        )
        _, event = await self.ready()
        result = await TemporalRetrieval(self.store).timeline(
            event, known_by="2026-09-03"
        )
        self.assertEqual(result["coverage"]["excluded_unknown_dates"], 1)
        self.assertNotIn("Undated evidence", json.dumps(result))

    async def test_tool_contract_and_shared_limits(self):
        _, event = await self.ready()
        for tool, args in (
            (
                search_temporal_documents,
                {"query": "flood", "event_id": event, "limit": 8},
            ),
            (get_event_timeline, {"event_id": event}),
        ):
            context = ToolContext(
                context=self.store,
                tool_name=tool.name,
                tool_call_id="test",
                tool_arguments=json.dumps(args),
            )
            result = json.loads(await tool.on_invoke_tool(context, json.dumps(args)))
            self.assertEqual(result["status"], "ok")
            self.assertEqual(len(result["chunks"]), 4)

    async def test_off_does_not_construct_temporal_adapter_or_parse_sidecars(self):
        self.store.settings = replace(self.settings, temporal_mode="off")
        (self.settings.articles / "b-update.md.meta.json").write_text("broken")
        with patch(
            "agent_with_tools.temporal.TemporalAdapter",
            side_effect=AssertionError("must not initialize"),
        ):
            await self.store.ingest()
        self.assertNotIn("temporal", self.manifest)
        self.assertEqual(Graph.extraction_calls, 0)

    async def test_query_timeout_required_error_and_cancellation(self):
        _, event = await self.ready()
        self.store.settings = replace(self.settings, graph_query_timeout=0.02)

        async def slow():
            await asyncio.sleep(10)

        adapter = self.store.temporal_adapter
        assert adapter is not None
        adapter.health = slow
        result = await TemporalRetrieval(self.store).timeline(event)
        self.assertEqual(result["status"], "error")
        self.assertFalse(result["temporal_available"])
        task = asyncio.create_task(TemporalRetrieval(self.store).timeline(event))
        await asyncio.sleep(0)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task

    async def test_manifest_failure_before_and_after_replace_preserves_queryable_pair(
        self,
    ):
        from agent_with_tools.documents import atomic_json, load_catalog

        await self.ready()
        original = self.store.manifest_path.read_bytes()
        self.write(
            "new.md",
            "2026-09-05",
            "Incident: flood-1\nObserved: 2026-09-05\nNew report",
        )

        def before(path, value):
            if Path(path).name == "index.json":
                raise OSError("injected before publication")
            atomic_json(path, value)

        with (
            patch("agent_with_tools.documents.atomic_json", side_effect=before),
            self.assertRaises(OSError),
        ):
            await self.store.ingest()
        self.assertEqual(self.store.manifest_path.read_bytes(), original)

        def after(path, value):
            atomic_json(path, value)
            if Path(path).name == "index.json":
                raise OSError("injected crash after replace")

        with (
            patch("agent_with_tools.documents.atomic_json", side_effect=after),
            self.assertRaises(OSError),
        ):
            await self.store.ingest()
        published = json.loads(self.store.manifest_path.read_text())
        self.assertNotEqual(published["collection"], json.loads(original)["collection"])
        self.assertTrue(self.store.qdrant.collection_exists(published["collection"]))
        load_catalog(
            self.settings.state,
            published["temporal"],
            self.store.collection_chunks(published["collection"]),
        )

    async def test_mid_episode_failure_and_build_cancellation_do_not_publish(self):
        await self.ready()
        original = self.store.manifest_path.read_bytes()
        self.write(
            "new.md",
            "2026-09-05",
            "Incident: flood-1\nObserved: 2026-09-05\nNew report",
        )
        with (
            patch.object(
                Graph, "add_episode", side_effect=RuntimeError("injected mid-build")
            ),
            self.assertRaises(RuntimeError),
        ):
            await self.store.ingest()
        self.assertEqual(self.store.manifest_path.read_bytes(), original)
        started = asyncio.Event()

        async def blocked(*args, **kwargs):
            started.set()
            await asyncio.sleep(10)

        with patch.object(Graph, "add_episode", blocked):
            task = asyncio.create_task(self.store.ingest())
            await started.wait()
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertEqual(self.store.manifest_path.read_bytes(), original)

    async def test_new_tools_responses_and_chat_fallback_execute_once(self):
        from tests.test_model import response_message, response_output

        _, event = await self.ready()
        original = TemporalRetrieval.timeline
        for fallback in (False, True):
            executed = []

            async def observed(instance, *, executed=executed, **kwargs):
                executed.append(kwargs)
                return await original(instance, **kwargs)

            def handle(request, *, fallback=fallback, executed=executed):
                if request.url.path.endswith("/responses"):
                    if fallback:
                        return httpx.Response(
                            404, json={"error": {"message": "Not Found"}}
                        )
                    output = (
                        [response_message("[z-initial.md, lines 1-4]")]
                        if executed
                        else [
                            {
                                "type": "function_call",
                                "id": "fc_timeline",
                                "call_id": "call_timeline",
                                "name": "get_event_timeline",
                                "arguments": json.dumps({"event_id": event}),
                                "status": "completed",
                            }
                        ]
                    )
                    return httpx.Response(200, json=response_output(output))
                message = (
                    {"role": "assistant", "content": "[z-initial.md, lines 1-4]"}
                    if executed
                    else {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_timeline",
                                "type": "function",
                                "function": {
                                    "name": "get_event_timeline",
                                    "arguments": json.dumps({"event_id": event}),
                                },
                            }
                        ],
                    }
                )
                return httpx.Response(
                    200,
                    json={
                        "id": "chat_timeline",
                        "object": "chat.completion",
                        "created": 1,
                        "model": "fixture",
                        "choices": [
                            {
                                "index": 0,
                                "message": message,
                                "finish_reason": "stop" if executed else "tool_calls",
                            }
                        ],
                    },
                )

            session = SQLiteSession("temporal-protocol-" + str(fallback))
            try:
                async with AsyncOpenAI(
                    base_url="http://fixture/v1",
                    api_key="local",
                    max_retries=0,
                    http_client=httpx.AsyncClient(
                        transport=httpx.MockTransport(handle)
                    ),
                ) as client:
                    agent = Agent(
                        name="fixture",
                        model=ModelCaller("fixture", client, self.store.logger),
                        tools=[get_event_timeline, search_temporal_documents],
                    )
                    with patch.object(TemporalRetrieval, "timeline", observed):
                        result = await Runner.run(
                            agent,
                            "Read this incident timeline",
                            context=self.store,
                            session=session,
                            run_config=RunConfig(tracing_disabled=True),
                        )
                    self.assertIn("z-initial.md", result.final_output)
                    self.assertEqual(len(executed), 1)
                    self.assertIn(
                        "80 households", json.dumps(await session.get_items())
                    )
            finally:
                session.close()

    async def test_invented_span_and_match_ids_abort_without_publication(self):
        await self.ready()
        saved = self.store.manifest_path.read_bytes()
        self.write(
            "new.md",
            "2026-09-05",
            "Incident: flood-1\nObserved: 2026-09-05\nNew report",
        )
        original = Graph.extract
        for invalid_span in (True, False):

            async def corrupted(
                instance, schema, instruction, data, *, invalid_span=invalid_span
            ):
                value = await original(instance, schema, instruction, data)
                if invalid_span and schema is WindowExtraction and value.mentions:
                    return value.model_copy(
                        update={
                            "mentions": [
                                value.mentions[0].model_copy(
                                    update={"evidence_id": 99999}
                                )
                            ]
                        }
                    )
                if not invalid_span and schema is MatchDecision:
                    return value.model_copy(update={"left_mention_id": "invented"})
                return value

            with (
                patch.object(Graph, "extract", corrupted),
                self.assertRaises(RuntimeError),
            ):
                await self.store.ingest()
            self.assertEqual(self.store.manifest_path.read_bytes(), saved)

    async def test_later_update_revision_not_visible_at_original_publication(self):
        path = self.settings.articles / "z-initial.md.meta.json"
        metadata = json.loads(path.read_text())
        metadata["updated_time"] = "2026-10-01"
        path.write_text(json.dumps(metadata))
        _, event = await self.ready()
        result = await TemporalRetrieval(self.store).timeline(
            event, known_by="2026-09-03"
        )
        self.assertNotIn("z-initial.md", [c["source"] for c in result["chunks"]])

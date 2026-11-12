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
from typing import Any, ClassVar
from unittest.mock import AsyncMock, patch

import httpx2 as httpx
import numpy as np
from agents import Agent, RunConfig, Runner, SQLiteSession
from agents.tool_context import ToolContext
from openai import APITimeoutError, AsyncOpenAI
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
    DocumentExtraction,
    MatchDecision,
    RelationshipExtraction,
    Span,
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
        if schema is DocumentExtraction:
            text = data["document_text"]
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
                    "title": "Fixture document",
                    "description": text.strip()[:1000],
                    "topics": ["flood"] if subject else ["MCP"],
                    "entities": [subject[1]] if subject else ["MCP"],
                    "document_kind": "report" if subject else "other",
                    "published_time": None,
                    "publication_evidence_id": None,
                    "mentions": mentions,
                }
            )
        if schema is RelationshipExtraction:
            return RelationshipExtraction(relationships=[])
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
        return chunk["document_id"]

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
    def test_unused_query_date_strings_and_invalid_dates(self):
        settings = SimpleNamespace(graph_source_timezone="Asia/Bangkok")
        for key in ("known_by", "event_start", "event_end", "valid_at"):
            for value in (None, "None", "null", "", "  ", " NONE ", " NuLl "):
                with self.subTest(key=key, value=value):
                    self.assertEqual(query_filters(settings, **{key: value}), {})
            for value in ("2026-02-30", "2026", "yesterday", "nil", 42, False, []):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    query_filters(settings, **{key: value})
        filters = query_filters(settings, event_start="None", known_by="2026-09-02")
        self.assertEqual(set(filters), {"known_by"})
        self.assertEqual(filters["known_by"], parse_time("2026-09-02"))
        with self.assertRaisesRegex(ValueError, "event_start must precede event_end"):
            query_filters(settings, event_start="2026-09-03", event_end="2026-09-02")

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
    def test_model_request_timeout_identifies_request_budget_without_payload(self):
        error = APITimeoutError(request=httpx.Request("POST", "http://SECRET_HOST/v1"))
        message = safe_failure(error)
        self.assertIn("RAG_GRAPH_LLM_TIMEOUT", message)
        self.assertNotIn("RAG_GRAPH_BUILD_TIMEOUT", message)
        self.assertNotIn("SECRET_HOST", message)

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
    def catalog(self) -> dict[str, Any]:
        value = self.store.temporal_catalog
        assert value is not None
        return value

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
            graph_event_enrichment=True,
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
        self.assertEqual(failure["stage"], "section_extraction")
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

    async def test_mid_document_registration_failure_and_build_cancellation_do_not_publish(
        self,
    ):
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
                if invalid_span and schema is DocumentExtraction and value.mentions:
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

    async def test_whole_document_extraction_independent_of_chunk_count(self):
        self.store.settings = replace(self.settings, chunk_chars=70, overlap_chars=10)
        received = []
        original = Graph.extract

        async def observed(instance, schema, instruction, data):
            if schema is DocumentExtraction:
                received.append(data["document_text"])
            return await original(instance, schema, instruction, data)

        with patch.object(Graph, "extract", observed):
            await self.store.ingest()
        catalog = self.catalog
        self.assertEqual(len(received), 5)
        self.assertEqual(set(received), {d["text"] for d in catalog["documents"]})
        self.assertGreater(len(catalog["chunks"]), len(received))
        self.assertEqual(len(catalog["episodes"]), 5)
        for doc in catalog["documents"]:
            chunks = [
                c for c in catalog["chunks"] if c["document_id"] == doc["document_id"]
            ]
            self.assertEqual(len(chunks), len(doc["final_chunks"]))
            self.assertTrue(
                all(c["document_revision"] == doc["document_revision"] for c in chunks)
            )
            scoped = await self.store.search(
                "flood", 8, document_ids=[doc["document_id"]]
            )
            self.assertTrue(
                all(c["document_id"] == doc["document_id"] for c in scoped["chunks"])
            )
        self.assertEqual(
            (await self.store.search("flood", document_ids=[]))["chunks"], []
        )

    async def test_metadata_selectors_repair_once_before_applying_or_caching(self):
        original = Graph.extract
        for field in ("publication_evidence_id", "evidence_id", "evidence_ids"):
            text = f"Incident: flood-1\nObserved: 2026-09-01\nRepair {field}"
            self.write(f"repair-{field}.md", None, text)
            calls = []

            async def response(
                instance,
                schema,
                instruction,
                data,
                *,
                field=field,
                text=text,
                calls=calls,
            ):
                value = await original(instance, schema, instruction, data)
                if schema is DocumentExtraction and data["document_text"] == text:
                    calls.append(instruction)
                    self.assertTrue(
                        all(set(w) == {"evidence_id"} for w in data["evidence_windows"])
                    )
                    self.assertEqual(
                        [w["evidence_id"] for w in data["evidence_windows"]],
                        list(range(len(data["evidence_windows"]))),
                    )
                    if len(calls) == 1:
                        if field == "publication_evidence_id":
                            return value.model_copy(update={field: 1741})
                        return value.model_copy(
                            update={
                                "mentions": [
                                    value.mentions[0].model_copy(
                                        update={
                                            field: [1741]
                                            if field == "evidence_ids"
                                            else 1741
                                        }
                                    )
                                ]
                            }
                        )
                return value

            with patch.object(Graph, "extract", response):
                await self.store.ingest()
            self.assertEqual(len(calls), 2)
            self.assertIn("previous response", calls[1])
            source = f"repair-{field}.md"
            mentions = [m for m in self.catalog["mentions"] if m["source"] == source]
            self.assertEqual(len(mentions), 1)

    async def test_metadata_repeated_invalid_selector_preserves_snapshot_and_diagnoses_field(
        self,
    ):
        await self.ready()
        saved = self.store.manifest_path.read_bytes()
        text = "Incident: flood-1\nObserved: 2026-09-01\nPersistent invalid selector"
        self.write("invalid.md", None, text)
        original = Graph.extract
        calls = []

        async def response(instance, schema, instruction, data):
            value = await original(instance, schema, instruction, data)
            if schema is DocumentExtraction and data["document_text"] == text:
                calls.append(instruction)
                return value.model_copy(
                    update={
                        "mentions": [
                            value.mentions[0].model_copy(
                                update={"evidence_ids": [1741]}
                            )
                        ]
                    }
                )
            return value

        with patch.object(Graph, "extract", response), self.assertRaises(RuntimeError):
            await self.store.ingest()
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.store.manifest_path.read_bytes(), saved)
        journals = [
            json.loads(p.read_text())
            for p in self.settings.state.glob("generations/*/journal.json")
        ]
        failure = next(
            j for j in journals if j.get("error_code") == "invalid_evidence_id"
        )
        self.assertEqual(failure["stage"], "section_extraction")
        self.assertEqual(failure["model_diagnostics"]["attempt"], 2)
        self.assertEqual(failure["model_diagnostics"]["evidence_id"], 1741)
        self.assertEqual(
            failure["model_diagnostics"]["evidence_field"],
            "mention_additional_evidence_id",
        )
        self.assertIn("document_id", failure["model_diagnostics"])

    async def test_document_extraction_cache_survives_unrelated_source_change(self):
        await self.store.ingest()
        received = []
        original = Graph.extract

        async def observed(instance, schema, instruction, data):
            if schema is DocumentExtraction:
                received.append(data["document_text"])
            return await original(instance, schema, instruction, data)

        self.write("mcp.md", None, "MCP introduction and tool discovery")
        with patch.object(Graph, "extract", observed):
            await self.store.ingest()
        self.assertEqual(received, ["MCP introduction and tool discovery"])

    async def test_oversized_document_is_explicitly_unprocessed_and_still_searchable(
        self,
    ):
        original = Graph.extract

        async def oversized(instance, schema, instruction, data):
            if schema is DocumentExtraction and "INITIALONLY" in data["document_text"]:
                raise TemporalModelError("context_budget")
            return await original(instance, schema, instruction, data)

        with patch.object(Graph, "extract", oversized):
            await self.store.ingest()
        catalog = self.catalog
        doc = next(d for d in catalog["documents"] if d["source"] == "z-initial.md")
        self.assertEqual(doc["extraction_status"], "context_exceeded")
        self.assertEqual(len(catalog["episodes"]), 4)
        self.assertEqual(
            len(
                (
                    await self.store.search(
                        "INITIALONLY", document_ids=[doc["document_id"]]
                    )
                )["chunks"]
            ),
            1,
        )

    async def test_topical_document_links_have_validated_two_source_evidence(self):
        self.write("mcp-intro.md", None, "MCP is a protocol for tools.")
        self.write("mcp-guide.md", None, "MCP implementation guide explains tools.")
        original = Graph.extract

        async def related(instance, schema, instruction, data):
            if (
                schema is RelationshipExtraction
                and "MCP" in data["left"]["description"]
                and "MCP" in data["right"]["description"]
            ):
                return schema.model_validate(
                    {
                        "relationships": [
                            {
                                "kind": "APP_RELATED_SUBJECT",
                                "source": "left",
                                "certainty": "accepted",
                                "explanation": "Both discuss MCP tools",
                                "left_evidence_id": 0,
                                "right_evidence_id": 0,
                            }
                        ]
                    }
                )
            return await original(instance, schema, instruction, data)

        with patch.object(Graph, "extract", related):
            await self.store.ingest()
        links = [
            r
            for r in self.catalog["relationships"]
            if r["kind"] == "APP_RELATED_SUBJECT"
        ]
        self.assertEqual(len(links), 1)
        self.assertEqual(len(links[0]["evidence"]), 2)
        self.assertEqual(len(self.catalog["events"]), 2)

    async def test_event_matching_overflow_keeps_document_graph_ready(self):
        original = Graph.extract

        async def oversized(instance, schema, instruction, data):
            if schema is MatchDecision:
                raise TemporalModelError("context_budget")
            return await original(instance, schema, instruction, data)

        with patch.object(Graph, "extract", oversized):
            await self.store.ingest()
        catalog = self.catalog
        self.assertEqual(catalog["status"], "ready")
        self.assertEqual(len(catalog["episodes"]), 5)
        self.assertGreater(catalog["event_matching_context_exceeded"], 0)
        self.assertTrue(catalog["uncertain_links"])
        self.assertTrue(
            any("memberships remain unresolved" in w for w in catalog["warnings"])
        )

    async def test_temporal_search_uses_later_supporting_passage(self):
        self.store.settings = replace(self.settings, chunk_chars=60, overlap_chars=0)
        await self.store.ingest()
        original = self.store.search
        admitted = []

        async def lexical(query, limit=4, *, chunk_ids=None, **kwargs):
            admitted.extend(chunk_ids or [])
            return await original(query, limit, chunk_ids=chunk_ids, bm25_only=True)

        with patch.object(self.store, "search", lexical):
            result = await TemporalRetrieval(self.store).search("INITIALONLY")
        self.assertEqual(result["status"], "ok")
        self.assertTrue(any("INITIALONLY" in c["text"] for c in result["chunks"]))
        mention = next(
            m for m in self.catalog["mentions"] if m["source"] == "z-initial.md"
        )
        self.assertGreater(len(mention["support_chunk_ids"]), 1)
        self.assertTrue(set(mention["support_chunk_ids"]) <= set(admitted))
        self.assertEqual(result["events"][0]["event_id"], mention["event_id"])

    async def test_long_document_sections_retain_supported_date_and_source_offsets(
        self,
    ):
        text = "2026-09-01\nIncident: flood-1\n" + "Context without a date.\n" * 850
        self.write("long.md", None, text)
        original = Graph.extract
        received = []

        async def section(instance, schema, instruction, data):
            if schema is DocumentExtraction:
                received.append(data["document_text"])
            return await original(instance, schema, instruction, data)

        with patch.object(Graph, "extract", section):
            await self.store.ingest()
        mention = next(m for m in self.catalog["mentions"] if m["source"] == "long.md")
        self.assertEqual(mention["event_time"]["original"], "2026-09-01")
        self.assertNotIn(text, received)
        self.assertTrue(
            all(len(v.encode()) <= self.settings.graph_section_bytes for v in received)
        )
        for support in mention["evidences"]:
            Span.model_validate(support).validate_text(text)
        self.assertIn("2026-09-01", mention["evidence"]["quote"])
        self.assertIn("Incident: flood-1", mention["evidence"]["quote"])

    async def test_full_document_support_does_not_displace_timeline_dates(self):
        text = "Incident: flood-3\nObserved: 2026-10-01\n" + "More details. " * 650
        self.write("large.md", "2026-10-01", text)
        await self.store.ingest()
        mention = next(m for m in self.catalog["mentions"] if m["source"] == "large.md")
        self.assertGreater(len(mention["event_time"]["evidence"][0]["quote"]), 8000)
        result = await TemporalRetrieval(self.store).timeline(mention["event_id"])
        self.assertEqual(len(result["entries"]), 1)
        entry = result["entries"][0]
        self.assertEqual(entry["document_id"], mention["document_id"])
        self.assertEqual(entry["event_time"]["original"], "2026-10-01")
        self.assertEqual(entry["observation_time"]["original"], "2026-10-01")
        self.assertTrue(entry["evidence_requires_document_read"])
        self.assertLessEqual(len(entry["support_chunk_ids"]), 8)
        self.assertEqual(entry["support_offsets"], [{"start": 0, "end": len(text)}])
        self.assertNotIn("evidence", entry["event_time"])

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


class RelationshipEvidenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_evidence_retries_once_and_publishes_only_valid_pair(self):
        await self.check_pair(repair=True)

    async def test_repeated_invalid_evidence_has_safe_diagnostics_and_no_partial_edges(
        self,
    ):
        await self.check_pair(repair=False)

    async def check_pair(self, repair):
        from agent_with_tools.temporal_ingestion import build_relationships

        docs = [
            {
                "document_id": name,
                "document_revision": "revision",
                "text": "MCP",
                "title": "MCP",
                "description": "MCP guide",
                "topics": ["MCP"],
                "entities": [],
                "published_time": {},
                "extraction_status": "ready",
            }
            for name in ("a", "b")
        ]
        catalog: dict[str, Any] = {
            "documents": docs,
            "generation_id": "generation",
            "warnings": [],
        }
        windows = {
            name: [{"start": 0, "end": 3, "quote": "MCP"}] for name in ("a", "b")
        }
        base = {
            "kind": "APP_RELATED_SUBJECT",
            "source": "left",
            "certainty": "accepted",
            "explanation": "Shared protocol",
            "left_evidence_id": 0,
            "right_evidence_id": 0,
        }
        invalid = RelationshipExtraction.model_validate(
            {"relationships": [base, base | {"right_evidence_id": 999}]}
        )
        valid = RelationshipExtraction.model_validate({"relationships": [base]})
        adapter = SimpleNamespace(
            extract=AsyncMock(side_effect=[invalid, valid if repair else invalid])
        )
        if repair:
            await build_relationships(adapter, catalog, windows)
            self.assertEqual(len(catalog["relationships"]), 1)
            self.assertEqual(catalog["relationship_coverage"]["evaluated_pairs"], 1)
        else:
            with self.assertRaises(TemporalModelError) as caught:
                await build_relationships(adapter, catalog, windows)
            self.assertEqual(caught.exception.code, "invalid_evidence_id")
            self.assertEqual(caught.exception.diagnostics["attempt"], 2)
            self.assertEqual(caught.exception.diagnostics["evidence_count"], 1)
            self.assertEqual(catalog["relationships"], [])
            self.assertIn("nonexistent evidence_id", safe_failure(caught.exception))
            self.assertNotIn("MCP", str(caught.exception))
        self.assertEqual(adapter.extract.await_count, 2)
        for call in adapter.extract.await_args_list:
            self.assertEqual(
                call.args[2]["right"]["evidence_windows"][0]["evidence_id"], 0
            )
        self.assertIn("previous response", adapter.extract.await_args_list[1].args[1])

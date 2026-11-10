"""Document graph persistence contracts without FalkorDB or model requests.

The fake driver models the adapter's query results, not a Cypher implementation;
the opt-in FalkorDB integration test remains responsible for real query syntax.
"""

import copy
import json
import logging
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx2 as httpx
from openai import APIStatusError
from pydantic import BaseModel

from agent_with_tools.config import Settings
from agent_with_tools.documents import digest
from agent_with_tools.temporal import (
    TemporalAdapter,
    TemporalIntegrityError,
    TemporalModelError,
)

RELATIONSHIP_KINDS = {
    "APP_RELATED_SUBJECT",
    "APP_SAME_INCIDENT",
    "APP_ELABORATES",
    "APP_UPDATES",
    "APP_CORRECTS",
    "APP_CONTRADICTS",
    "APP_SUMMARIZES",
}


class FakeDocumentGraphDriver:
    def __init__(self):
        self.markers, self.docs, self.edges, self.calls = [], [], [], []
        self.extra_nodes = 0
        self.drop_edges = False
        self.delete = AsyncMock()
        self.client = self

    def select_graph(self, name):
        return self

    async def execute_query(self, query, **params):
        self.calls.append((query, copy.deepcopy(params)))
        rows = []
        if query == "MATCH (n) RETURN count(n) AS count":
            rows = [{"count": len(self.markers) + len(self.docs) + self.extra_nodes}]
        elif query.startswith("CREATE (:AppGeneration"):
            self.markers.append({**params, "status": "building", "episodes": None})
        elif query.startswith("CREATE INDEX"):
            if "AppDocument" not in query or "Entity" in query:
                raise AssertionError("Only application document indexes are allowed")
        elif query.startswith("MATCH (g:AppGeneration) RETURN"):
            rows = copy.deepcopy(self.markers)
        elif query.startswith("CREATE (d:AppDocument)"):
            self.docs.append(copy.deepcopy(params["properties"]))
        elif query.startswith("MATCH (d:AppDocument {id:"):
            if not self.drop_edges:
                self.edges.append(
                    {
                        "source": params["source"],
                        "target": params["target"],
                        "kind": self.relationship_kind(query),
                        "properties": copy.deepcopy(params["properties"]),
                    }
                )
        elif query.startswith("MATCH (d:AppDocument) WHERE d.id IN"):
            rows = [
                {"id": d["id"], "properties": copy.deepcopy(d)}
                for d in self.docs
                if d["id"] in params["ids"]
            ]
        elif query.startswith("MATCH (s)-[r]->(t)"):
            rows = copy.deepcopy(self.edges[params["offset"] : params["offset"] + 100])
        elif query.startswith("MATCH (g:AppGeneration {workspace:"):
            self.markers[0].update(status="ready", episodes=params["episodes"])
        elif query.startswith("MATCH (d:AppDocument) WHERE d.extraction_status"):
            rows = [
                {"count": sum(d["extraction_status"] == "ready" for d in self.docs)}
            ]
        elif "AS score" in query:
            ranked = []
            for d in self.docs:
                score = sum(t in d["search_text"] for t in params["terms"])
                if (
                    score
                    and d["extraction_status"] == "ready"
                    and d["generation_id"] == params["generation"]
                ):
                    ranked.append((-score, d["id"]))
            rows = [{"id": identifier} for score, identifier in sorted(ranked)[:40]]
        else:
            raise AssertionError(query)
        return rows, None, None

    @staticmethod
    def relationship_kind(query):
        match = re.search(r"\[r:(\w+)\]", query)
        if match is None:
            raise AssertionError("Document edge query has no relationship kind")
        return match[1]


def episode_mappings(documents):
    return {
        doc["document_id"]: {
            "chunk_ids": [doc["document_id"] + "-chunk"],
            "document_id": doc["document_id"],
            "document_revision": doc["document_revision"],
            "generation_id": "generation",
            "text_hash": digest(doc["text"]),
        }
        for doc in documents
        if doc["extraction_status"] == "ready"
    }


def document_catalog():
    docs = [
        {
            "document_id": identifier,
            "document_revision": digest("Flood report."),
            "text": "Flood report.",
            "source": identifier + ".md",
            "title": "Flood " + identifier,
            "description": "Distinctive river metadata",
            "topics": ["flood"],
            "entities": ["แม่น้ำ"],
            "dates": [{"date": "2026-09-02"}],
            "published_time": {"lower": "2026-09-02"},
            "updated_time": {"lower": "2026-09-03"},
            "metadata_origin": "sidecar",
            "events": [{"kind": "flood", "subject": "river", "scope": "district"}],
            "extraction_status": status,
        }
        for identifier, status in [
            ("a", "ready"),
            ("b", "ready"),
            ("c", "context_exceeded"),
        ]
    ]
    edges = [
        {
            "kind": kind,
            "source_document": "a",
            "target_document": "b",
            "generation_id": "generation",
            "document_revision": docs[0]["document_revision"],
            "explanation": "Source elaborates target",
            "certainty": "uncertain" if i % 2 else "accepted",
            "evidence": [{"document_id": "a", "start": 0, "end": 5, "quote": "Flood"}],
        }
        for i, kind in enumerate(sorted(RELATIONSHIP_KINDS))
    ]
    return {
        "generation_id": "generation",
        "documents": docs,
        "relationships": edges,
        "episodes": episode_mappings(docs),
    }


class DocumentGraphAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def make_adapter(self, data=None):
        adapter = TemporalAdapter(None, "graph", "workspace", "generation", 3)
        self.addAsyncCleanup(adapter.close)
        self.enterContext(
            patch.object(adapter, "driver", FakeDocumentGraphDriver(), create=True)
        )
        await adapter.initialize()
        if data is not None:
            await adapter.publish_records(data)
        return adapter

    async def test_metadata_dates_all_edge_kinds_and_ready_count(self):
        data = document_catalog()
        original = copy.deepcopy(data)
        adapter = await self.make_adapter(data)
        await adapter.verify_catalog(data)
        self.assertEqual((await adapter.health())["episodes"], 2)
        self.assertEqual(len(adapter.driver.docs), 3)
        self.assertEqual(
            {edge["kind"] for edge in adapter.driver.edges}, RELATIONSHIP_KINDS
        )
        self.assertEqual(len(adapter.driver.edges), len(RELATIONSHIP_KINDS))
        for node, doc in zip(adapter.driver.docs, data["documents"], strict=True):
            with self.subTest(document_id=doc["document_id"]):
                for field in ("source", "title", "description", "extraction_status"):
                    self.assertEqual(node[field], doc[field])
                for field in (
                    "dates",
                    "topics",
                    "entities",
                    "published_time",
                    "updated_time",
                ):
                    self.assertEqual(json.loads(node[field]), doc[field])
                self.assertEqual(node["id"], doc["document_id"])
                self.assertEqual(node["revision"], doc["document_revision"])
                self.assertEqual(node["generation_id"], data["generation_id"])
                self.assertEqual(node["origin"], doc["metadata_origin"])
                self.assertEqual(
                    json.loads(node["metadata"]),
                    {key: value for key, value in doc.items() if key != "text"},
                )
        for edge, relation in zip(
            adapter.driver.edges, data["relationships"], strict=True
        ):
            with self.subTest(kind=relation["kind"]):
                self.assertEqual(edge["source"], relation["source_document"])
                self.assertEqual(edge["target"], relation["target_document"])
                self.assertEqual(
                    edge["properties"],
                    {
                        "generation_id": relation["generation_id"],
                        "revision": relation["document_revision"],
                        "explanation": relation["explanation"],
                        "certainty": relation["certainty"],
                        "evidence": json.dumps(
                            relation["evidence"],
                            ensure_ascii=False,
                            sort_keys=True,
                            separators=(",", ":"),
                        ),
                    },
                )
        self.assertEqual(data, original)
        self.assertTrue(
            all(
                "Episodic" not in q and "AppEvent" not in q and "Entity" not in q
                for q, _ in adapter.driver.calls
            )
        )
        self.assertEqual((adapter.llm_calls, adapter.embedding_calls), (0, 0))
        adapter.driver.docs[-1]["extraction_status"] = "ready"
        with self.assertRaises(TemporalIntegrityError):
            await adapter.health()

    async def test_empty_integration_catalog(self):
        data = {"documents": [], "episodes": {}, "events": {}, "mentions": []}
        adapter = await self.make_adapter(data)
        self.assertEqual((await adapter.health())["episodes"], 0)
        await adapter.verify_catalog(data)
        self.assertEqual(await adapter.discover("flood"), [])

    async def test_episode_handle_has_no_side_effects(self):
        adapter = await self.make_adapter()
        count = len(adapter.driver.calls)
        for _ in range(2):
            self.assertEqual(
                await adapter.add_episode(
                    document_catalog()["documents"][0], None, [], "source"
                ),
                "a",
            )
        self.assertEqual(len(adapter.driver.calls), count)
        self.assertEqual((adapter.llm_calls, adapter.embedding_calls), (0, 0))

    async def test_discovery_metadata_unicode_and_bounds(self):
        adapter = await self.make_adapter(document_catalog())
        for query in ("distinctive", "แม่น้ำ", "2026-09-02", "river"):
            self.assertEqual(await adapter.discover(query), ["a", "b"])
        self.assertEqual(
            await adapter.discover("report"), []
        )  # Text is not node metadata.
        self.assertEqual(await adapter.discover("   .* ++ "), [])
        await adapter.discover("flood" + " " * 4096 + "beyondinputbound")
        self.assertEqual(adapter.driver.calls[-1][1]["terms"], ["flood"])
        query = "'); MATCH (n) DETACH DELETE n // " + " ".join(
            "term" + str(i) for i in range(1000)
        )
        await adapter.discover(query)
        cypher, params = adapter.driver.calls[-1]
        self.assertNotIn("DETACH DELETE", cypher)
        self.assertLessEqual(len(params["terms"]), 16)
        self.assertIn("LIMIT 40", cypher)
        self.assertEqual((adapter.llm_calls, adapter.embedding_calls), (0, 0))

    async def test_discovery_result_limit(self):
        data = document_catalog()
        base = data["documents"][0]
        data["documents"] = [{**base, "document_id": str(i)} for i in range(55)]
        data["relationships"] = []
        data["episodes"] = episode_mappings(data["documents"])
        adapter = await self.make_adapter(data)
        self.assertEqual(len(await adapter.discover("flood")), 40)

    async def test_complete_relationship_list_and_document_corruption(self):
        data = document_catalog()
        mutations = [
            lambda d: d.edges.pop(),
            lambda d: d.edges.append(copy.deepcopy(d.edges[0])),
            lambda d: d.edges[0].update(target="unknown"),
            lambda d: d.edges[0].update(kind="APP_UNSUPPORTED"),
            lambda d: d.edges[0]["properties"].update(certainty="accepted-changed"),
            lambda d: d.edges[0]["properties"].update(explanation="changed"),
            lambda d: d.edges[0]["properties"].update(evidence="[]"),
            lambda d: d.edges[0]["properties"].update(generation_id="foreign"),
            lambda d: d.edges[0]["properties"].update(revision="changed"),
            lambda d: d.docs[0].update(id="changed"),
            lambda d: d.docs[0].update(revision="changed"),
            lambda d: d.docs[0].update(description="changed"),
            lambda d: d.docs[0].update(generation_id="foreign"),
            lambda d: d.docs.append(copy.deepcopy(d.docs[0])),
            lambda d: setattr(d, "extra_nodes", 1),
        ]
        for i, mutate in enumerate(mutations):
            with self.subTest(i=i):
                adapter = await self.make_adapter(data)
                mutate(adapter.driver)
                with self.assertRaises(TemporalIntegrityError):
                    await adapter.verify_catalog(data)

    async def test_paginated_integrity(self):
        data = document_catalog()
        data["relationships"] *= 30
        adapter = await self.make_adapter(data)
        await adapter.verify_catalog(data)
        self.assertEqual(len(adapter.driver.edges), 210)
        adapter.driver.edges[-1]["properties"]["explanation"] = "changed"
        with self.assertRaises(TemporalIntegrityError):
            await adapter.verify_catalog(data)

        data = document_catalog()
        data["documents"].extend(
            {**data["documents"][0], "document_id": "extra-" + str(i)}
            for i in range(205)
        )
        data["episodes"] = episode_mappings(data["documents"])
        adapter = await self.make_adapter(data)
        await adapter.verify_catalog(data)
        adapter.driver.docs[-1]["revision"] = "changed"
        with self.assertRaises(TemporalIntegrityError):
            await adapter.verify_catalog(data)

    async def test_invalid_catalog_never_marks_ready(self):
        for field, value in [
            ("kind", "RELATES_TO"),
            ("source_document", "foreign"),
            ("generation_id", "foreign"),
            ("document_revision", "wrong"),
            ("certainty", "probably"),
            ("evidence", []),
            (
                "evidence",
                [{"document_id": "a", "start": 0, "end": 5, "quote": "WRONG"}],
            ),
        ]:
            with self.subTest(field=field):
                data = document_catalog()
                data["relationships"][0][field] = value
                adapter = await self.make_adapter()
                with self.assertRaises(TemporalIntegrityError):
                    await adapter.publish_records(data)
                self.assertEqual(adapter.driver.markers[0]["status"], "building")
                self.assertEqual(adapter.driver.docs, [])

    async def test_lost_edge_leaves_building_marker(self):
        adapter = await self.make_adapter()
        adapter.driver.drop_edges = True
        with self.assertRaises(TemporalIntegrityError):
            await adapter.publish_records(document_catalog())
        self.assertEqual(adapter.driver.markers[0]["status"], "building")

    async def test_ownership_reinitialization_and_protected_deletion(self):
        adapter = await self.make_adapter(document_catalog())
        with self.assertRaises(TemporalIntegrityError):
            await adapter.initialize()
        with self.assertRaises(TemporalIntegrityError):
            await adapter.delete_owned(["graph"])
        adapter.workspace = "foreign"
        for operation in (
            adapter.health,
            lambda: adapter.verify_catalog(document_catalog()),
            adapter.delete_owned,
        ):
            with self.assertRaises(TemporalIntegrityError):
                await operation()
        adapter.driver.delete.assert_not_awaited()
        adapter.workspace = "workspace"
        await adapter.delete_owned()
        adapter.driver.delete.assert_awaited_once()
        await adapter.close()
        await adapter.close()

    async def open_local_adapter(self):
        try:
            from graphiti_core.driver import falkordb_driver
        except ImportError:
            self.skipTest(
                "install the optional temporal extra for Graphiti client checks"
            )
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        settings = Settings(
            "http://unused/v1",
            "local",
            "fixture",
            "fixture",
            "http://unused/v1",
            "local",
            directory,
            directory,
            temporal_mode="required",
        )
        adapter = TemporalAdapter(settings, "graph", "workspace", "generation", 3)
        client = AsyncMock()
        client.select_graph.side_effect = AssertionError(
            "Unexpected FalkorDB query during open"
        )
        upstream = logging.getLogger("graphiti_core")
        for context in (
            patch.object(falkordb_driver, "FalkorDB", return_value=client),
            patch.dict(os.environ, {"GRAPHITI_TELEMETRY_ENABLED": "false"}),
            patch.object(upstream, "handlers", []),
            patch.object(upstream, "propagate", False),
        ):
            self.enterContext(context)
        self.addAsyncCleanup(adapter.close)
        await adapter.open()
        init_task = adapter.driver._init_task
        self.assertIsNotNone(init_task)
        if init_task is not None:
            await init_task
        return adapter, client

    async def test_open_suppresses_upstream_scheduled_schema_and_closes(self):
        adapter, client = await self.open_local_adapter()
        await adapter.graph.build_indices_and_constraints()
        self.assertEqual((adapter.llm_calls, adapter.embedding_calls), (0, 0))
        await adapter.close()
        await adapter.close()
        client.aclose.assert_awaited_once()

    async def test_provider_context_errors_are_classified_without_retry(self):
        class ExtractionResult(BaseModel):
            value: str

        llm_http, embedding_http = AsyncMock(), AsyncMock()
        llm_http.__aenter__.return_value = llm_http
        embedding_http.__aenter__.return_value = embedding_http
        self.enterContext(
            patch(
                "agent_with_tools.temporal.AsyncOpenAI",
                side_effect=[llm_http, embedding_http],
            )
        )
        adapter, _ = await self.open_local_adapter()
        request = httpx.Request("POST", "http://unused/v1/chat/completions")
        calls = 0
        cases = [
            (status, message, True)
            for status in (400, 413, 422)
            for message in (
                "context_length_exceeded",
                "Maximum context length exceeded",
                "Input is too long",
                "Prompt is too large",
                "Context has too many tokens",
            )
        ] + [
            (400, "Unsupported response schema", False),
            (413, "Request body rejected", False),
            (422, "Invalid parameter", False),
            (429, "Input is too long", False),
            (500, "Maximum context length exceeded", False),
        ]
        for status, message, is_context_error in cases:
            with self.subTest(status=status, message=message):
                provider_error = APIStatusError(
                    message + "; private-source-text",
                    response=httpx.Response(status, request=request),
                    body={"error": {"message": message}},
                )
                create = llm_http.chat.completions.create
                create.reset_mock()
                create.side_effect = provider_error
                error_type = TemporalModelError if is_context_error else APIStatusError
                with self.assertRaises(error_type) as raised:
                    await adapter.extract(
                        ExtractionResult, "Return structured JSON", {"text": "short"}
                    )
                if is_context_error:
                    self.assertEqual(raised.exception.code, "context_budget")
                    self.assertNotIn("private-source-text", str(raised.exception))
                    self.assertTrue(raised.exception.__suppress_context__)
                else:
                    self.assertIs(raised.exception, provider_error)
                calls += 1
                create.assert_awaited_once()
                self.assertEqual(adapter.llm_calls, calls)
        self.assertEqual(adapter.embedding_calls, 0)
        embedding_http.embeddings.create.assert_not_awaited()


if __name__ == "__main__":
    unittest.main(verbosity=2)


class ExtractionPromptTests(unittest.IsolatedAsyncioTestCase):
    async def test_graph_jobs_have_bounded_output_budgets(self):
        from types import SimpleNamespace

        from agent_with_tools.temporal_models import (
            DocumentExtraction,
            RelationshipExtraction,
        )

        adapter = TemporalAdapter(
            SimpleNamespace(graph_llm_max_tokens=32768), "g", "w", "v", 1
        )
        document = {
            "title": "Article",
            "description": "A source article",
            "topics": [],
            "entities": [],
            "document_kind": "other",
            "published_time": None,
            "publication_evidence_id": None,
            "mentions": [],
        }
        for budget in (2048, 32768):
            adapter.settings = SimpleNamespace(graph_llm_max_tokens=budget)
            for schema, value, expected in (
                (RelationshipExtraction, {"relationships": []}, min(budget, 4096)),
                (DocumentExtraction, document, min(budget, 4096)),
            ):
                with self.subTest(budget=budget, schema=schema.__name__):
                    client = SimpleNamespace(
                        generate_response=AsyncMock(return_value=value)
                    )
                    with patch.object(adapter, "llm", client, create=True):
                        await adapter.extract(schema, "Extract", {"text": "source"})
                    self.assertEqual(
                        client.generate_response.call_args.kwargs["max_tokens"],
                        expected,
                    )

    async def test_matching_schema_is_explicit_and_small_budget_reaches_client(self):
        from types import SimpleNamespace

        from agent_with_tools.temporal_models import MatchDecision

        adapter = TemporalAdapter(
            SimpleNamespace(graph_llm_max_tokens=32768), "g", "w", "v", 1
        )
        value = {
            "decision": "different_event",
            "left_mention_id": "left",
            "right_mention_id": "right",
            "explanation": "Distinct incidents",
        }
        client = SimpleNamespace(generate_response=AsyncMock(return_value=value))
        with patch.object(adapter, "llm", client, create=True):
            result = await adapter.extract(
                MatchDecision, "Compare incidents", {"left": "a", "right": "b"}
            )
        call = client.generate_response.call_args
        self.assertEqual(call.kwargs["max_tokens"], 4096)
        self.assertIn('"left_mention_id"', call.args[0][0].content)
        self.assertIn('"decision"', call.args[0][0].content)
        self.assertEqual(result.decision, "different_event")

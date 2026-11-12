"""Bounded graph work, incremental updates, recovery and baseline isolation."""

import asyncio
import json
import logging
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from agents.tool_context import ToolContext

from agent_with_tools.config import Settings
from agent_with_tools.document_retrieval import DocumentRetrieval
from agent_with_tools.graph_jobs import GraphJobs
from agent_with_tools.graph_sections import sampled_sections, sections
from agent_with_tools.store import KnowledgeStore
from agent_with_tools.temporal_ingestion import candidate_pairs
from agent_with_tools.temporal_models import (
    DocumentExtraction,
    RelationshipExtraction,
    Span,
)
from agent_with_tools.temporal_retrieval import TemporalRetrieval
from agent_with_tools.tools import search_articles, search_document_graph
from tests.test_temporal import Dense, Graph, Sparse


class GraphPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        articles = self.root / "articles"
        articles.mkdir()
        self.settings = Settings(
            "http://unused/v1",
            "local",
            "fixture",
            "fixture",
            "http://unused/v1",
            "local",
            articles,
            self.root / "state",
            temporal_mode="required",
            graph_section_bytes=512,
            graph_max_sections=4,
        )
        (articles / "original.md").write_text(
            "MCP INITIALONLY original report: the estimate is ten."
        )
        (articles / "correction.md").write_text(
            "Amendment: the earlier estimate of ten was a typo; the figure is two."
        )
        Graph.fail = False
        Graph.extraction_calls = 0
        self.store = self.make_store()
        self.addAsyncCleanup(self.close)

    def make_store(self):
        return KnowledgeStore(
            self.settings,
            logging.getLogger("graph-pipeline-tests"),
            dense_client=Dense(),
            sparse_model=Sparse(),
            temporal_factory=Graph,
        )

    async def close(self):
        Graph.fail = False
        await self.store.close()

    async def test_baseline_results_unchanged_while_pending_and_after_completion(self):
        self.store.settings = replace(self.settings, temporal_mode="off")
        await self.store.ingest()
        before = await self.store.search("INITIALONLY", 4)
        collection = self.store.active()
        entered, release = asyncio.Event(), asyncio.Event()
        original = Graph.extract

        async def delayed(instance, schema, instruction, data):
            entered.set()
            await release.wait()
            return await original(instance, schema, instruction, data)

        self.store.settings = self.settings
        self.store.background_graph = True
        with patch.object(Graph, "extract", delayed):
            pending = await self.store.ingest()
            self.assertEqual(pending["temporal"]["status"], "pending")
            await asyncio.wait_for(entered.wait(), 2)
            self.assertEqual(await self.store.search("INITIALONLY", 4), before)
            discovery = await DocumentRetrieval(self.store).search("INITIALONLY")
            self.assertEqual(discovery["graph_status"], "building")
            release.set()
            await self.store.wait_for_graph()
        self.assertEqual(self.store.graph_build_status, "ready")
        self.assertEqual(self.store.active(), collection)
        self.assertEqual(await self.store.search("INITIALONLY", 4), before)
        calls = Graph.extraction_calls
        await self.store.ingest()
        self.assertEqual(Graph.extraction_calls, calls)
        self.assertFalse(self.store.temporal_catalog["mentions"])
        incident_result = await TemporalRetrieval(self.store).search("flood")
        self.assertFalse(incident_result["temporal_available"])
        self.assertTrue(
            any(
                "Incident enrichment is disabled" in w
                for w in incident_result["warnings"]
            )
        )

    async def test_failed_background_graph_leaves_passage_search_available(self):
        self.store.background_graph = True
        Graph.fail = True
        await self.store.ingest()
        before = await self.store.search("INITIALONLY")
        await self.store.wait_for_graph()
        self.assertEqual(self.store.graph_build_status, "failed")
        self.assertEqual(await self.store.search("INITIALONLY"), before)
        result = await DocumentRetrieval(self.store).search("INITIALONLY")
        self.assertEqual(result["graph_status"], "failed")
        self.assertIn(
            "INITIALONLY",
            result["documents"][0]["description"]
            or (
                await DocumentRetrieval(self.store).read(
                    result["documents"][0]["document_id"]
                )
            )["text"],
        )

    async def test_invalid_optional_arguments_explain_safe_recovery(self):
        await self.store.ingest()

        async def invoke(tool, arguments):
            context = ToolContext(
                context=self.store,
                tool_name=tool.name,
                tool_call_id="argument-recovery",
                tool_arguments=json.dumps(arguments),
            )
            return json.loads(await tool.on_invoke_tool(context, json.dumps(arguments)))

        invalid = await invoke(
            search_articles, {"query": "MCP", "document_ids": ["truncated"]}
        )
        self.assertEqual(invalid["status"], "error")
        self.assertIn("JSON null", invalid["message"])
        empty = await invoke(search_articles, {"query": "MCP", "document_ids": []})
        self.assertEqual(empty["chunks"], [])
        self.assertIn("explicitly selects no documents", empty["message"])
        passages = await invoke(search_articles, {"query": "MCP", "document_ids": None})
        self.assertTrue(passages["chunks"])
        for unused_value in ("None", "null", ""):
            documents = await invoke(
                search_document_graph, {"query": "MCP", "known_by": unused_value}
            )
            self.assertTrue(documents["documents"])
            self.assertEqual(documents["interpreted_time_filters"], {})
        for bad_value in ("2026-02-30", "not-a-date"):
            invalid = await invoke(
                search_document_graph, {"query": "MCP", "known_by": bad_value}
            )
            self.assertEqual(invalid["status"], "error")
        documents = await invoke(
            search_document_graph, {"query": "MCP", "known_by": None}
        )
        self.assertTrue(documents["documents"])

    async def test_interrupted_build_reuses_completed_jobs_after_store_restart(self):
        entered = asyncio.Event()
        original = Graph.extract
        completed = []

        async def interrupted(instance, schema, instruction, data):
            if schema is DocumentExtraction and completed:
                entered.set()
                await asyncio.Event().wait()
            result = await original(instance, schema, instruction, data)
            if schema is DocumentExtraction:
                completed.append(data["document_text"])
            return result

        self.store.background_graph = True
        with patch.object(Graph, "extract", interrupted):
            await self.store.ingest()
            await asyncio.wait_for(entered.wait(), 2)
            await self.store.close()
        self.assertEqual(len(completed), 1)
        with sqlite3.connect(self.settings.state / "graph_jobs.sqlite3") as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM jobs WHERE state='done'").fetchone()[
                    0
                ],
                1,
            )
        self.store = self.make_store()
        received = []

        async def resumed(instance, schema, instruction, data):
            if schema is DocumentExtraction:
                received.append(data["document_text"])
            return await original(instance, schema, instruction, data)

        with patch.object(Graph, "extract", resumed):
            await self.store.ingest()
        self.assertNotIn(completed[0], received)
        self.assertEqual(self.store.temporal_catalog["status"], "ready")
        self.assertGreater(
            self.store.temporal_catalog["build_metrics"]["cache_hits"], 0
        )

    async def test_build_deadline_preserves_snapshot_and_resumes_completed_jobs(self):
        await self.store.ingest()
        published = self.store.manifest_path.read_bytes()
        (self.settings.articles / "original.md").write_text("Changed original source.")
        (self.settings.articles / "correction.md").write_text("Changed correction source.")
        self.store.settings = replace(self.settings, graph_build_timeout=1)
        original = Graph.extract
        completed = []

        async def blocked(instance, schema, instruction, data):
            if schema is DocumentExtraction and completed:
                await asyncio.Event().wait()
            result = await original(instance, schema, instruction, data)
            if schema is DocumentExtraction:
                completed.append(data["document_text"])
            return result

        with (
            patch.object(Graph, "extract", blocked),
            self.assertRaisesRegex(RuntimeError, "RAG_GRAPH_BUILD_TIMEOUT.*1 seconds"),
        ):
            await self.store.ingest()
        self.assertEqual(self.store.manifest_path.read_bytes(), published)
        self.assertEqual(len(completed), 1)
        journals = [
            json.loads(p.read_text())
            for p in self.settings.state.glob("generations/*/journal.json")
        ]
        failure = next(j for j in journals if j["status"] == "failed")
        self.assertEqual(failure["error_code"], "build_timeout")
        self.assertEqual(failure["model_diagnostics"], {"timeout_seconds": 1})
        self.assertEqual(failure["stage"], "section_extraction")

        received = []

        async def resumed(instance, schema, instruction, data):
            if schema is DocumentExtraction:
                received.append(data["document_text"])
            return await original(instance, schema, instruction, data)

        self.store.settings = self.settings
        with patch.object(Graph, "extract", resumed):
            await self.store.ingest()
        self.assertNotIn(completed[0], received)
        self.assertEqual(self.store.temporal_catalog["status"], "ready")

    async def test_provider_timeout_is_not_classified_as_build_deadline(self):
        with (
            patch.object(Graph, "extract", side_effect=TimeoutError("SECRET_PROVIDER")),
            self.assertRaisesRegex(RuntimeError, "Temporal operation failed") as caught,
        ):
            await self.store.ingest()
        self.assertNotIn("SECRET_PROVIDER", str(caught.exception))
        self.assertNotIn("RAG_GRAPH_BUILD_TIMEOUT", str(caught.exception))
        journals = list(self.settings.state.glob("generations/*/journal.json"))
        failure = json.loads(journals[0].read_text())
        self.assertEqual(failure["error_type"], "TimeoutError")
        self.assertIsNone(failure["error_code"])

    async def test_edit_reuses_unchanged_sections_and_unaffected_pairs(self):
        path = self.settings.articles / "long.md"
        text = "A" * 512 + "B" * 512 + "C" * 512
        path.write_text(text)
        await self.store.ingest()
        path.write_text(text.replace("B" * 512, "D" * 512))
        original = Graph.extract
        section_inputs, pair_inputs = [], []

        async def observed(instance, schema, instruction, data):
            if schema is DocumentExtraction:
                section_inputs.append(data["document_text"])
            elif schema is RelationshipExtraction:
                pair_inputs.append(
                    {data["left"]["document_id"], data["right"]["document_id"]}
                )
            return await original(instance, schema, instruction, data)

        with patch.object(Graph, "extract", observed):
            await self.store.ingest()
        self.assertEqual(section_inputs, ["D" * 512])
        changed = next(
            d["document_id"]
            for d in self.store.temporal_catalog["documents"]
            if d["source"] == "long.md"
        )
        self.assertTrue(all(changed in pair for pair in pair_inputs))

    async def test_sampling_and_pair_inputs_are_bounded_with_exact_evidence(self):
        self.store.settings = replace(self.settings, graph_max_sections=2)
        text = "".join(
            f"Section {i}: MCP tools and adapters. น้ำท่วม\n" * 30 for i in range(20)
        )
        (self.settings.articles / "large.md").write_text(text)
        original = Graph.extract
        inputs = []

        async def observed(instance, schema, instruction, data):
            inputs.append((schema, data))
            if schema is RelationshipExtraction:
                return RelationshipExtraction.model_validate(
                    {
                        "relationships": [
                            {
                                "kind": "APP_RELATED_SUBJECT",
                                "source": "left",
                                "certainty": "uncertain",
                                "explanation": "Possible shared subject",
                                "left_evidence_id": 0,
                                "right_evidence_id": 0,
                            }
                        ]
                    }
                )
            return await original(instance, schema, instruction, data)

        with patch.object(Graph, "extract", observed):
            await self.store.ingest()
        for schema, data in inputs:
            if schema is DocumentExtraction:
                self.assertLessEqual(len(data["document_text"].encode()), 512)
                self.assertEqual(data["evidence_windows"], [{"evidence_id": 0}])
            else:
                for side in ("left", "right"):
                    self.assertLessEqual(len(data[side]["evidence_windows"]), 3)
                    self.assertLessEqual(
                        sum(
                            len(w["quote"].encode())
                            for w in data[side]["evidence_windows"]
                        ),
                        6000,
                    )
        doc = next(
            d
            for d in self.store.temporal_catalog["documents"]
            if d["source"] == "large.md"
        )
        self.assertFalse(doc["graph_coverage"]["complete"])
        self.assertEqual(doc["graph_coverage"]["sections_selected"], 2)
        for relation in self.store.temporal_catalog["relationships"]:
            docs = {
                d["document_id"]: d for d in self.store.temporal_catalog["documents"]
            }
            self.assertEqual(len(relation["evidence"]), 2)
            for span in relation["evidence"]:
                Span.model_validate(
                    {k: span[k] for k in ("start", "end", "quote")}
                ).validate_text(docs[span["document_id"]]["text"])

    async def test_corrupt_cached_result_is_revalidated_and_repaired(self):
        await self.store.ingest()
        with sqlite3.connect(self.settings.state / "graph_jobs.sqlite3") as db:
            db.execute("UPDATE jobs SET result='{}' WHERE stage='section_extraction'")
        # Change a graph-only policy to require graph publication again, without
        # invalidating the model jobs whose actual input has not changed.
        self.store.settings = replace(self.settings, graph_candidate_limit=2)
        calls = Graph.extraction_calls
        await self.store.ingest()
        self.assertGreater(Graph.extraction_calls, calls)
        self.assertEqual(self.store.temporal_catalog["status"], "ready")

    async def test_deleting_source_removes_its_links_without_reextracting_survivors(
        self,
    ):
        (self.settings.articles / "third.md").write_text("MCP additional guide.")
        original = Graph.extract

        async def related(instance, schema, instruction, data):
            if schema is RelationshipExtraction:
                return RelationshipExtraction.model_validate(
                    {
                        "relationships": [
                            {
                                "kind": "APP_RELATED_SUBJECT",
                                "source": "left",
                                "certainty": "uncertain",
                                "explanation": "Possible shared subject",
                                "left_evidence_id": 0,
                                "right_evidence_id": 0,
                            }
                        ]
                    }
                )
            return await original(instance, schema, instruction, data)

        with patch.object(Graph, "extract", related):
            await self.store.ingest()
            removed = next(
                d["document_id"]
                for d in self.store.temporal_catalog["documents"]
                if d["source"] == "correction.md"
            )
            (self.settings.articles / "correction.md").unlink()
            calls = Graph.extraction_calls
            await self.store.ingest()
        self.assertEqual(Graph.extraction_calls, calls)
        self.assertNotIn(
            removed,
            {d["document_id"] for d in self.store.temporal_catalog["documents"]},
        )
        self.assertTrue(
            all(
                removed not in {r["source_document"], r["target_document"]}
                for r in self.store.temporal_catalog["relationships"]
            )
        )

    async def test_graph_adds_source_supported_correction_to_discovery(self):
        original = Graph.extract

        async def correction(instance, schema, instruction, data):
            if schema is RelationshipExtraction:
                left = data["left"]["evidence_windows"][0]["quote"]
                return RelationshipExtraction.model_validate(
                    {
                        "relationships": [
                            {
                                "kind": "APP_CORRECTS",
                                "source": "left" if "Amendment" in left else "right",
                                "certainty": "accepted",
                                "explanation": "Explicit amendment replaces the earlier estimate",
                                "left_evidence_id": 0,
                                "right_evidence_id": 0,
                            }
                        ]
                    }
                )
            return await original(instance, schema, instruction, data)

        with patch.object(Graph, "extract", correction):
            await self.store.ingest()
        baseline = await self.store.search("INITIALONLY", 1)
        self.assertEqual([c["source"] for c in baseline["chunks"]], ["original.md"])
        result = await DocumentRetrieval(self.store).search("INITIALONLY", 8)
        self.assertIn("correction.md", [d["source"] for d in result["documents"]])
        correction_id = next(
            d["document_id"]
            for d in result["documents"]
            if d["source"] == "correction.md"
        )
        passages = await self.store.search("figure", document_ids=[correction_id])
        self.assertIn("figure is two", passages["chunks"][0]["text"])


class GraphBoundsTests(unittest.TestCase):
    def test_unicode_sectioning_covers_source_without_corrupting_offsets(self):
        text = "# ภาษาไทย\n\n" + "น้ำท่วม😀é. " * 2000
        windows = list(sections(text, 512))
        self.assertEqual("".join(w["quote"] for w in windows), text)
        for window in windows:
            self.assertLessEqual(len(window["quote"].encode()), 512)
            Span.model_validate(window).validate_text(text)

    def test_candidate_pairs_have_linear_model_comparison_bound(self):
        docs = [
            {
                "document_id": str(i),
                "title": "shared subject",
                "description": "shared subject",
                "topics": ["shared"],
                "entities": [],
            }
            for i in range(1000)
        ]
        pairs, truncated = candidate_pairs(docs, limit=4)
        self.assertLessEqual(len(pairs), len(docs) * 4)
        self.assertTrue(truncated)

    def test_sampling_is_deterministic_and_keeps_header(self):
        settings = type(
            "Limits", (), {"graph_section_bytes": 512, "graph_max_sections": 4}
        )()
        text = "".join(chr(65 + i) * 512 for i in range(20))
        selected, total = sampled_sections(text, settings)
        self.assertEqual(total, 20)
        self.assertEqual(selected, sampled_sections(text, settings)[0])
        self.assertEqual(selected[0]["start"], 0)
        self.assertEqual(len(selected), 4)


class GraphJobConcurrencyTests(unittest.IsolatedAsyncioTestCase):
    async def test_duplicate_requests_share_one_validated_job(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock

        with tempfile.TemporaryDirectory() as directory:
            settings = Settings(
                "http://unused/v1",
                "local",
                "fixture",
                "fixture",
                "http://unused/v1",
                "local",
                Path(directory),
                Path(directory),
                graph_concurrency=2,
            )
            jobs = GraphJobs(settings)
            try:
                value = RelationshipExtraction(relationships=[])
                adapter = SimpleNamespace(extract=AsyncMock(return_value=value))
                await asyncio.gather(
                    *(
                        jobs.extract(
                            adapter,
                            RelationshipExtraction,
                            "Compare",
                            {},
                            lambda result: None,
                            "relationship_matching",
                        )
                        for _ in range(3)
                    )
                )
                self.assertEqual(adapter.extract.await_count, 1)
                self.assertEqual(jobs.metrics["cache_hits"], 2)
            finally:
                jobs.close()

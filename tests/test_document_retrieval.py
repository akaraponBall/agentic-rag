"""Source paging, cutoff safety, and document graph discovery without providers."""

import asyncio
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from agents.tool_context import ToolContext

from agent_with_tools.document_retrieval import METADATA_BUDGET, DocumentRetrieval
from agent_with_tools.documents import SCHEMA_VERSION, atomic_json, digest
from agent_with_tools.temporal import TemporalIntegrityError
from agent_with_tools.temporal_models import TemporalValue, parse_time
from agent_with_tools.tools import get_document_relationships, search_document_graph


def document(
    number, title="Unrelated title", text=None, published="2026-09-01", **kwargs
):
    text = text if text is not None else f"Immutable source {number}\nSecond line\n"
    return {
        "document_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"fixture:{number}")),
        "document_revision": digest(text),
        "source": f"report-{number}.md",
        "text": text,
        "title": title,
        "description": "",
        "topics": [],
        "entities": [],
        "published_time": (
            parse_time(published) if published else TemporalValue()
        ).model_dump(mode="json"),
        "updated_time": TemporalValue().model_dump(mode="json"),
        "extraction_status": "ready",
        "final_chunks": [],
        **kwargs,
    }


def relationship(source, target, kind="APP_RELATED_SUBJECT", **kwargs):
    return {
        "source_document": source["document_id"],
        "target_document": target["document_id"],
        "kind": kind,
        "explanation": "These sources discuss the same subject.",
        "certainty": "accepted",
        "evidence": [
            {
                "document_id": d["document_id"],
                "start": 0,
                "end": len(d["text"]),
                "quote": d["text"],
            }
            for d in (source, target)
        ],
        "generation_id": "generation-1",
        "document_revision": source["document_revision"],
        **kwargs,
    }


def store(documents, edges=(), status="ready", with_chunks=False):
    chunks, episodes, chunk_episodes = [], {}, {}
    for d in documents:
        if with_chunks:
            for index in range(2):
                chunk_id = str(uuid.uuid5(uuid.NAMESPACE_URL, d["source"] + str(index)))
                d["final_chunks"].append(chunk_id)
                chunks.append(
                    {
                        "chunk_id": chunk_id,
                        "source": d["source"],
                        "text": d["text"],
                        "document_id": d["document_id"],
                        "document_revision": d["document_revision"],
                        "char_start": 0,
                        "char_end": len(d["text"]),
                        "line_start": 1,
                        "line_end": d["text"].count("\n") + 1,
                    }
                )
        if status == "ready" and d["extraction_status"] == "ready":
            episode = "episode:" + d["document_id"]
            episodes[episode] = {
                "document_id": d["document_id"],
                "document_revision": d["document_revision"],
                "generation_id": "generation-1",
                "text_hash": digest(d["text"]),
                "chunk_ids": d["final_chunks"],
            }
            chunk_episodes.update({c: [episode] for c in d["final_chunks"]})
    catalog = {
        "schema_version": SCHEMA_VERSION,
        "generation_id": "generation-1",
        "status": status,
        "documents": documents,
        "chunks": chunks,
        "episodes": episodes,
        "chunk_episodes": chunk_episodes,
        "events": {},
        "mentions": [],
        "relationships": list(edges),
        "relationship_coverage": {
            "candidate_pairs": 10,
            "evaluated_pairs": 8,
            "context_exceeded_pairs": 2,
            "non_exhaustive": True,
            "candidate_limit_reached": True,
        },
    }
    return SimpleNamespace(
        settings=SimpleNamespace(
            graph_source_timezone="Asia/Bangkok", graph_query_timeout=0.05
        ),
        temporal_catalog=catalog,
        temporal_adapter=None,
        manifest={"temporal": {"generation_id": "generation-1"}},
        search=AsyncMock(return_value={"status": "ok", "chunks": []}),
    )


def add_event(fixture, doc, number, membership_support=None, **kwargs):
    event_id = f"generation-1:event-{number}"
    mention = {
        "document_id": doc["document_id"],
        "document_revision": doc["document_revision"],
        "event_id": event_id,
        "description": f"Incident {number} in this source",
        "event_time": parse_time(f"2026-09-{number + 1:02d}").model_dump(mode="json"),
        "observation_time": parse_time(f"2026-10-{number + 1:02d}").model_dump(
            mode="json"
        ),
        "chunk_id": doc["final_chunks"][0],
        "support_chunk_ids": doc["final_chunks"],
        "membership_support": membership_support or [doc["document_id"]],
        "evidence": {"start": 0, "end": len(doc["text"]), "quote": doc["text"]},
        **kwargs,
    }
    fixture.temporal_catalog["mentions"].append(mention)
    fixture.temporal_catalog["events"][event_id] = {"event_id": event_id}
    doc.setdefault("events", []).append(mention)
    return mention


class DocumentRetrievalTests(unittest.IsolatedAsyncioTestCase):
    async def test_sdk_graph_tools_accept_unused_date_strings_and_keep_real_cutoffs(
        self,
    ):
        a = document(0, title="Model Context Protocol MCP code execution")
        b = document(1, title="MCP guide")
        future = document(2, title="MCP update", published="2026-10-01")
        fixture = store([a, b, future], [relationship(a, b), relationship(a, future)])
        fixture.logger = MagicMock()

        async def invoke(tool, arguments):
            payload = json.dumps(arguments)
            context = ToolContext(
                context=fixture,
                tool_name=tool.name,
                tool_call_id="test",
                tool_arguments=payload,
            )
            return json.loads(await tool.on_invoke_tool(context, payload))

        for value in (None, "None", "null", "", "  ", " nOnE ", " NULL "):
            with self.subTest(known_by=value):
                found = await invoke(
                    search_document_graph,
                    {
                        "query": "Model Context Protocol MCP code execution",
                        "limit": 4,
                        "offset": 0,
                        "known_by": value,
                    },
                )
                self.assertEqual(found["status"], "ok")
                self.assertEqual(found["documents"][0]["document_id"], a["document_id"])
                self.assertEqual(found["interpreted_time_filters"], {})
                related = await invoke(
                    get_document_relationships,
                    {
                        "document_id": found["documents"][0]["document_id"],
                        "limit": 8,
                        "offset": 0,
                        "known_by": value,
                    },
                )
                self.assertEqual(related["status"], "ok")
                self.assertEqual(len(related["relationships"]), 2)

        for tool, arguments in (
            (search_document_graph, {"query": "MCP", "limit": 4, "offset": 0}),
            (
                get_document_relationships,
                {
                    "document_id": a["document_id"],
                    "limit": 8,
                    "offset": 0,
                },
            ),
        ):
            with self.subTest(tool=tool.name):
                historical = await invoke(tool, {**arguments, "known_by": "2026-09-02"})
                self.assertIn("known_by", historical["interpreted_time_filters"])
                ids = {d["document_id"] for d in historical["documents"]}
                self.assertNotIn(future["document_id"], ids)
                self.assertIn(b["document_id"], ids)
                invalid = await invoke(tool, {**arguments, "known_by": "2026-02-30"})
                self.assertEqual(invalid["status"], "error")
        # Only the two deliberately invalid dates should reach the error handler.
        self.assertEqual(fixture.logger.error.call_count, 2)

    async def test_event_card_keeps_separate_date_and_incident_supports(self):
        header, incident = "Observed: 2026-09-01", "Flood affected the village."
        text = header + "\n" + incident + "\n"
        anchor = {"start": len(header) + 1, "end": len(text) - 1, "quote": incident}
        date_support = {"start": 0, "end": len(header), "quote": header}
        a = document(
            0,
            title="Flood",
            text=text,
            published_time=parse_time("2026-09-01", origin="sidecar").model_dump(
                mode="json"
            ),
        )
        fixture = store([a], with_chunks=True)
        add_event(
            fixture,
            a,
            0,
            evidence=anchor,
            evidences=[anchor, date_support],
            event_time=parse_time("2026-09-01", origin="explicit_text").model_dump(
                mode="json"
            ),
            observation_time=TemporalValue().model_dump(mode="json"),
        )
        snapshot = json.dumps(fixture.temporal_catalog)
        service = DocumentRetrieval(fixture)
        result = await service.search("flood", known_by="2026-09-02")
        card = result["documents"][0]
        event = card["events"][0]
        self.assertEqual(
            event["support_offsets"],
            [
                {
                    "start": anchor["start"],
                    "end": anchor["end"],
                    "line_start": 2,
                    "line_end": 2,
                },
                {"start": 0, "end": len(header), "line_start": 1, "line_end": 1},
            ],
        )
        self.assertEqual(event["description"], incident)
        self.assertEqual(card["published_time"]["origin"], "sidecar")
        self.assertEqual(event["event_time"]["origin"], "explicit_text")
        self.assertEqual(event["observation_time"]["origin"], "unknown")
        related = await service.relationships(a["document_id"], known_by="2026-09-02")
        self.assertEqual(related["document"]["events"][0], event)
        self.assertEqual(json.dumps(fixture.temporal_catalog), snapshot)

        # Persisted per-document copies also validate every span, independently
        # of catalog-level mention validation and the legacy anchor-only shape.
        fixture.temporal_catalog["mentions"] = []
        a["events"][0]["evidences"][1] = dict(date_support, quote="invented header")
        invalid = await service.search("flood", known_by="2026-09-02")
        self.assertEqual(invalid["documents"][0]["events"], [])

    async def test_event_cards_show_multiple_scoped_dates_and_source_offsets(self):
        a = document(0, title="Flood", document_kind="update")
        fixture = store([a], with_chunks=True)
        for number in range(5):
            add_event(fixture, a, number)
        snapshot = json.dumps(fixture.temporal_catalog)
        service = DocumentRetrieval(fixture)
        result = await service.search("flood")
        card = result["documents"][0]
        self.assertEqual(card["document_kind"], "update")
        self.assertEqual(card["events_total"], 5)
        self.assertTrue(card["events_truncated"])
        self.assertEqual(len(card["events"]), 3)
        self.assertEqual(
            [e["event_id"] for e in card["events"]],
            [f"generation-1:event-{i}" for i in (0, 2, 4)],
        )
        for event, number in zip(card["events"], (0, 2, 4)):
            self.assertEqual(
                event["event_time"]["original"], f"2026-09-{number + 1:02d}"
            )
            self.assertEqual(
                event["observation_time"]["original"], f"2026-10-{number + 1:02d}"
            )
            self.assertEqual(
                event["support_offsets"],
                [{"start": 0, "end": len(a["text"]), "line_start": 1, "line_end": 2}],
            )
        adjacent = await service.relationships(a["document_id"])
        self.assertEqual(adjacent["document"]["events"], card["events"])
        self.assertEqual(json.dumps(fixture.temporal_catalog), snapshot)

    async def test_known_by_event_support_and_document_local_descriptions(self):
        a = document(0, title="Flood")
        hidden = document(1, published="2026-09-10")
        fixture = store([a, hidden], with_chunks=True)
        add_event(fixture, a, 0, description="LOCAL SUMMARY")
        add_event(
            fixture,
            a,
            1,
            membership_support=[a["document_id"], hidden["document_id"]],
            description="SECRET FUTURE EVENT",
        )
        add_event(fixture, hidden, 2, description="SECRET HIDDEN DESCRIPTION")
        service = DocumentRetrieval(fixture)
        snapshot = json.dumps(fixture.temporal_catalog)
        historical = await service.search("flood", known_by="2026-09-02")
        card = historical["documents"][0]
        self.assertEqual(card["events_total"], 1)
        self.assertFalse(card["events_truncated"])
        self.assertEqual(card["events"][0]["event_time"]["original"], "2026-09-01")
        self.assertEqual(card["events"][0]["description"], a["text"])
        self.assertNotIn("SECRET", json.dumps(historical))
        current = await service.search("flood")
        self.assertEqual(current["documents"][0]["events_total"], 2)
        # Observation dates are not publication dates; the September publication
        # cutoff does not silently become an incident/observation-time filter.
        self.assertEqual(
            card["events"][0]["observation_time"]["original"], "2026-10-01"
        )
        self.assertEqual(json.dumps(fixture.temporal_catalog), snapshot)

    async def test_persisted_document_events_are_scoped_and_revision_checked(self):
        a, hidden = document(0, title="Flood"), document(1, published="2026-09-10")
        fixture = store([a, hidden], with_chunks=True)
        add_event(fixture, a, 0)
        add_event(fixture, a, 1, membership_support=[hidden["document_id"]])
        add_event(fixture, a, 2, document_revision="stale")
        fixture.temporal_catalog["mentions"] = []
        result = await DocumentRetrieval(fixture).search("flood", known_by="2026-09-02")
        self.assertEqual(result["documents"][0]["events_total"], 1)
        self.assertEqual(
            result["documents"][0]["events"][0]["event_id"], "generation-1:event-0"
        )

    async def test_cards_rank_metadata_and_tokenize_punctuation_and_thai(self):
        docs = [
            document(0, title="Flood report"),
            document(1, topics=["น้ำท่วม"]),
            document(2, description="flood response guidance"),
            document(3),
        ]
        service = DocumentRetrieval(store(docs))
        result = await service.search("FLOOD?!")
        self.assertEqual(
            [d["document_id"] for d in result["documents"]],
            [docs[0]["document_id"], docs[2]["document_id"]],
        )
        self.assertEqual(
            result["documents"][0]["retrieval_reasons"][0]["fields"], ["title"]
        )
        self.assertNotIn(docs[0]["text"], json.dumps(result))
        self.assertTrue(all("text" not in d for d in result["documents"]))
        thai = await service.search("น้ำท่วม?")
        self.assertEqual(thai["documents"][0]["document_id"], docs[1]["document_id"])
        self.assertEqual((await service.search("?!..."))["documents"], [])

    async def test_qdrant_is_filtered_deduplicated_and_never_calls_models(self):
        docs = [document(0), document(1), document(2, published="2026-09-10")]
        fixture = store(docs, with_chunks=True)
        fixture.search.return_value = {
            "status": "ok",
            "chunks": [
                {"chunk_id": d["final_chunks"][i], "text": "DO NOT LEAK"}
                for d, i in ((docs[2], 0), (docs[1], 0), (docs[1], 1), (docs[0], 0))
            ],
        }
        result = await DocumentRetrieval(fixture).search("query", known_by="2026-09-02")
        self.assertEqual(
            [d["document_id"] for d in result["documents"]],
            [docs[1]["document_id"], docs[0]["document_id"]],
        )
        self.assertEqual(result["documents"][0]["retrieval_reasons"][0]["rank"], 1)
        args, kwargs = fixture.search.call_args
        self.assertEqual(args, ("query", 8))
        self.assertTrue(kwargs["bm25_only"])
        self.assertEqual(
            set(kwargs["chunk_ids"]),
            set(docs[0]["final_chunks"] + docs[1]["final_chunks"]),
        )
        self.assertNotIn("DO NOT LEAK", json.dumps(result))

    async def test_one_hop_subject_expansion_needs_no_incident(self):
        a, b, c = document(0, title="Flood"), document(1), document(2)
        edges = [relationship(a, b), relationship(b, c)]
        result = await DocumentRetrieval(store([a, b, c], edges)).search("flood")
        self.assertEqual(
            {d["document_id"] for d in result["documents"]},
            {a["document_id"], b["document_id"]},
        )
        reason = next(
            d for d in result["documents"] if d["document_id"] == b["document_id"]
        )["retrieval_reasons"][0]
        self.assertEqual(reason["via_document_id"], a["document_id"])
        self.assertEqual(
            result["relationships"][0]["explanation"], edges[0]["explanation"]
        )
        self.assertEqual(result["graph_status"], "catalog_only")
        self.assertEqual(result["relationship_coverage"]["context_exceeded_pairs"], 2)

    async def test_cutoff_precedes_expansion_and_withholds_hidden_metadata(self):
        a = document(0, title="Flood")
        hidden = document(
            1,
            title="SECRET HIDDEN TITLE",
            description="SECRET DESCRIPTION",
            published="2026-09-10",
        )
        b = document(2)
        edges = [
            relationship(a, hidden, explanation="SECRET EDGE"),
            relationship(hidden, b),
        ]
        fixture = store([a, hidden, b], edges)
        service = DocumentRetrieval(fixture)
        result = await service.search("flood", known_by="2026-09-02")
        self.assertEqual(
            [d["document_id"] for d in result["documents"]], [a["document_id"]]
        )
        self.assertNotIn("SECRET", json.dumps(result))
        self.assertEqual(result["relationships"], [])
        self.assertNotIn("candidate_pairs", result["relationship_coverage"])
        related = await service.relationships(a["document_id"], known_by="2026-09-02")
        self.assertEqual(related["relationships"], [])
        hidden_result = await service.relationships(
            hidden["document_id"], known_by="2026-09-02"
        )
        unknown_result = await service.relationships(
            str(uuid.uuid4()), known_by="2026-09-02"
        )
        self.assertEqual(hidden_result, unknown_result)

    async def test_hidden_support_is_withheld_even_between_visible_endpoints(self):
        a, b, hidden = document(0), document(1), document(2, published="2026-09-10")
        edge = relationship(a, b)
        edge["evidence"].extend(relationship(hidden, b)["evidence"][:1])
        fixture = store([a, b, hidden], [edge])
        visible = {d["document_id"]: d for d in (a, b)}
        # Exercise defense-in-depth independently of the stricter catalog loader.
        edges, _ = DocumentRetrieval._edges(fixture.temporal_catalog, visible)
        self.assertEqual(edges, [])

    async def test_unknown_and_later_updated_revisions_are_excluded(self):
        a = document(
            0,
            title="Flood",
            updated_time=parse_time("2026-09-10").model_dump(mode="json"),
        )
        b = document(1, title="Flood", published=None)
        c = document(2, title="Flood")
        result = await DocumentRetrieval(store([a, b, c])).search(
            "flood", known_by="2026-09-02"
        )
        self.assertEqual(
            [d["document_id"] for d in result["documents"]], [c["document_id"]]
        )

    async def test_search_and_relationship_paging_are_stable_and_bounded(self):
        docs = [
            document(
                i,
                title="Flood " + "X" * 600,
                description="flood " * 300,
                topics=["topic" * 25] * 20,
                entities=["entity" * 25] * 20,
            )
            for i in range(10)
        ]
        edges = [relationship(docs[0], d) for d in docs[1:]]
        fixture = store(docs, edges, with_chunks=True)
        for d in docs:
            for number in range(4):
                add_event(fixture, d, number)
        service = DocumentRetrieval(fixture)
        for operation in (
            lambda offset: service.search("flood", limit=8, offset=offset),
            lambda offset: service.relationships(docs[0]["document_id"], offset=offset),
        ):
            offset, ids = 0, []
            while True:
                page = await operation(offset)
                self.assertLessEqual(
                    len(json.dumps(page, ensure_ascii=False)), METADATA_BUDGET
                )
                items = (
                    page["relationships"] if "document" in page else page["documents"]
                )
                ids.extend(
                    (i.get("document_id") or i["target_document"]) for i in items
                )
                if page["next_offset"] is None:
                    break
                self.assertGreater(page["next_offset"], offset)
                offset = page["next_offset"]
                self.assertLess(offset, 20)
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(len(ids), 9 if "document" in page else 10)

    async def test_all_relationship_kinds_and_directions_preserve_certainty(self):
        kinds = (
            "APP_RELATED_SUBJECT",
            "APP_SAME_INCIDENT",
            "APP_ELABORATES",
            "APP_UPDATES",
            "APP_CORRECTS",
            "APP_CONTRADICTS",
        )
        docs = [document(i) for i in range(7)]
        edges = [
            relationship(d, docs[0], kind=k, certainty="uncertain")
            for d, k in zip(docs[1:], kinds)
        ]
        result = await DocumentRetrieval(store(docs, edges)).relationships(
            docs[0]["document_id"]
        )
        self.assertEqual({r["kind"] for r in result["relationships"]}, set(kinds))
        self.assertTrue(
            all(r["certainty"] == "uncertain" for r in result["relationships"])
        )
        self.assertEqual(len(result["documents"]), 6)

    async def test_long_evidence_quotes_keep_exact_offsets_and_truncation_flag(self):
        a, b = document(0, text="x" * 2000), document(1, text="y" * 2000)
        result = await DocumentRetrieval(
            store([a, b], [relationship(a, b)])
        ).relationships(a["document_id"])
        edge = result["relationships"][0]
        self.assertTrue(edge["evidence_truncated"])
        for evidence in edge["evidence"]:
            original = a if evidence["document_id"] == a["document_id"] else b
            self.assertEqual(
                evidence["quote"], original["text"][evidence["start"] : evidence["end"]]
            )
            self.assertEqual(evidence["original_end"], 2000)

    async def test_optional_fallback_keeps_unprocessed_cards_and_readable_sources(self):
        a = document(0, title="Flood", extraction_status="unprocessed")
        service = DocumentRetrieval(store([a], status="unavailable", with_chunks=True))
        result = await service.search("flood")
        self.assertEqual(result["status"], "degraded")
        self.assertFalse(result["graph_available"])
        self.assertEqual(result["documents"][0]["extraction_status"], "unprocessed")
        self.assertEqual(result["documents"][0]["description"], "")
        self.assertEqual((await service.read(a["document_id"]))["text"], a["text"])
        a["extraction_status"] = "context_exceeded"
        self.assertEqual(
            (await service.search("flood"))["documents"][0]["extraction_status"],
            "context_exceeded",
        )

    async def test_provider_failure_is_sanitized_and_cancellation_propagates(self):
        a, b = document(0, title="Flood"), document(1)
        fixture = store([a, b], [relationship(a, b)], with_chunks=True)
        fixture.temporal_adapter = SimpleNamespace(
            health=AsyncMock(side_effect=RuntimeError("SECRET")),
            verify_catalog=AsyncMock(),
        )
        fixture.search.side_effect = RuntimeError("SECRET")
        result = await DocumentRetrieval(fixture).search("flood")
        self.assertEqual(result["status"], "degraded")
        self.assertFalse(result["graph_available"])
        self.assertEqual(len(result["documents"]), 1)
        self.assertNotIn("SECRET", json.dumps(result))
        fixture.temporal_adapter.health.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await DocumentRetrieval(fixture).relationships(a["document_id"])

    async def test_read_pages_reassemble_exact_snapshot_with_line_offsets(self):
        text = "First line\nThai น้ำท่วม\n" + "long line " * 2000
        a = document(0, text=text)
        fixture = store([a])
        service = DocumentRetrieval(fixture)
        pages, offset = [], 0
        while True:
            page = await service.read(a["document_id"], offset=offset, max_chars=17)
            self.assertEqual(page["text"], text[page["char_start"] : page["char_end"]])
            self.assertEqual(page["document_revision"], digest(text))
            self.assertEqual(page["line_start"], text.count("\n", 0, offset) + 1)
            self.assertEqual(
                page["line_end"], text.count("\n", 0, page["char_end"] - 1) + 1
            )
            pages.append(page["text"])
            if page["next_offset"] is None:
                break
            offset = page["next_offset"]
        self.assertEqual("".join(pages), text)
        self.assertIsNone(
            (await service.read(a["document_id"], offset=len(text)))["next_offset"]
        )
        self.assertEqual(len((await service.read(a["document_id"]))["text"]), 12000)

    async def test_catalog_integrity_and_disk_fallback(self):
        a = document(0, title="Flood")
        fixture = store([a])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "sources.json"
            atomic_json(path, fixture.temporal_catalog)
            fixture.settings.state = root
            fixture.manifest["temporal"].update(
                catalog_path="sources.json", catalog_sha256=digest(path.read_text())
            )
            fixture.temporal_catalog = None
            fixture.collection_chunks = lambda _: []
            fixture.active = lambda: "collection"
            self.assertEqual(
                (await DocumentRetrieval(fixture).read(a["document_id"]))["text"],
                a["text"],
            )
            path.write_text("corrupt")
            with self.assertRaisesRegex(ValueError, "checksum"):
                await DocumentRetrieval(fixture).search("flood")
        fixture = store([document(0)])
        fixture.temporal_catalog["documents"][0]["text"] = "changed snapshot"
        with self.assertRaisesRegex(ValueError, "revision"):
            await DocumentRetrieval(fixture).read(a["document_id"])
        fixture = store([document(0)])
        fixture.manifest["temporal"]["generation_id"] = "another"
        with self.assertRaises(TemporalIntegrityError):
            await DocumentRetrieval(fixture).search("query")

    async def test_arguments_reject_paths_booleans_and_invalid_bounds(self):
        a = document(0)
        service = DocumentRetrieval(store([a]))
        calls = [
            lambda: service.search(None),
            lambda: service.search(" "),
            lambda: service.search("q" * 4001),
            lambda: service.search("q", limit=True),
            lambda: service.search("q", offset=1.5),
            lambda: service.search("q", known_by=42),
            lambda: service.search("q", known_by="2026"),
            lambda: service.search("q", known_by="invalid"),
            lambda: service.relationships("../../.env"),
            lambda: service.read("/etc/passwd"),
            lambda: service.relationships(a["document_id"], limit=9),
            lambda: service.read(a["document_id"], max_chars=12001),
            lambda: service.read(a["document_id"], offset=True),
            lambda: service.read(a["document_id"], offset=9999),
            lambda: service.read("unknown-id"),
        ]
        for call in calls:
            with self.subTest(call=call), self.assertRaises(ValueError):
                await call()


if __name__ == "__main__":
    unittest.main()

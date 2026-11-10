"""Actual local-model extraction, generation publication and source-backed queries.

No live corpus/state, Langfuse datasets, or container management. A uniquely owned
graph is retained for inspection and ownership-checked cleanup by the operator.
"""

import argparse
import asyncio
import json
import logging
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from agent_with_tools.config import Settings
from agent_with_tools.documents import atomic_json
from agent_with_tools.store import KnowledgeStore
from agent_with_tools.temporal_retrieval import TemporalRetrieval

FIXTURES = [
    (
        "01-initial.md",
        "2026-09-01",
        "On September 1, 2026, the River District flood began. The flood affected 30 households.",
    ),
    (
        "02-update.md",
        "2026-09-02",
        "An update on the River District flood that began September 1, 2026: on September 2, 80 households were affected.",
    ),
    (
        "03-outcome.md",
        "2026-09-04",
        "On September 4, 2026, the road closed by the September 1 River District flood reopened.",
    ),
    (
        "04-retrospective.md",
        "2026-10-01",
        "A retrospective of the September 1, 2026 River District flood. The road reopened September 4. An explicit correction: the initial September 1 estimate of 30 households should have been 35.",
    ),
]


async def run(args):
    s = Settings.load()
    report = {
        "kind": "actual-local-model smoke; author-created unreviewed fixtures",
        "model": s.model,
        "embedding_model": s.embedding_model,
        "deployment_revision": s.graph_deployment_revision,
        "structured_output": s.graph_structured_output,
        "quality_gate": "not established; smoke results are not held-out quality evaluation",
    }
    with tempfile.TemporaryDirectory(prefix="temporal-smoke-") as directory:
        root = Path(directory)
        articles = root / "articles"
        articles.mkdir()
        for name, date, text in FIXTURES[: args.documents]:
            (articles / name).write_text(text, encoding="utf-8")
            atomic_json(articles / (name + ".meta.json"), {"published_time": date})
        settings = replace(
            s,
            articles=articles,
            state=root / "state",
            temporal_mode="required",
            graph_event_enrichment=True,
            falkordb_host=args.host,
            falkordb_port=args.port,
            chunk_chars=1000,
            overlap_chars=0,
        )
        store = KnowledgeStore(settings, logging.getLogger("temporal-smoke"))
        started = time.perf_counter()
        try:
            manifest = await store.ingest()
            catalog, adapter = store.temporal_catalog, store.temporal_adapter
            if catalog is None or adapter is None:
                raise RuntimeError("Required temporal state was not published")
            report["build_seconds"] = time.perf_counter() - started
            report["temporal"] = manifest["temporal"]
            report["workspace"] = catalog["workspace"]
            report["dimension"] = adapter.dimension
            report["memberships"] = [
                {
                    k: m[k]
                    for k in (
                        "source",
                        "event_id",
                        "description",
                        "kind",
                        "scope",
                        "subject",
                        "incident_date",
                        "observation_date",
                    )
                }
                for m in catalog["mentions"]
            ]
            calls = adapter.llm_calls
            report["llm_calls"] = calls
            await store.ingest()
            adapter = store.temporal_adapter
            if adapter is None:
                raise RuntimeError("Required temporal state was lost during reuse")
            report["unchanged_startup_extraction_calls"] = adapter.llm_calls
            baseline = await store.search("River District flood September 1", 1)
            report["baseline"] = baseline
            event_ids = baseline["chunks"][0].get("events", [])
            if event_ids:
                retrieval = TemporalRetrieval(store)
                report["timeline"] = await retrieval.timeline(event_ids[0])
                report["historical"] = await retrieval.timeline(
                    event_ids[0], known_by="2026-09-03"
                )
                report["latest"] = await retrieval.search(
                    "River District flood",
                    event_id=event_ids[0],
                    view="latest",
                    limit=8,
                )
                report["query_extraction_calls"] = adapter.llm_calls
                report["required_document_recall_at_8"] = (
                    len({c["source"] for c in report["timeline"]["chunks"]})
                    / args.documents
                )
                report["forbidden_future_sources"] = sum(
                    c["source"] in {"03-outcome.md", "04-retrospective.md"}
                    for c in report["historical"]["chunks"]
                )
            else:
                report["failure"] = (
                    "Initial search had no accepted incident; timeline recall unavailable"
                )
            report["status"] = "completed"
        except Exception as error:  # noqa: BLE001 -- Persist a sanitized failure report for any backend/model error.
            report["status"] = "failed"
            report["error_type"] = type(error).__name__
            report["failed_builds"] = [
                json.loads(p.read_text())
                for p in settings.state.glob("generations/*/journal.json")
            ]
            # Upstream exceptions may contain source payloads or credentials.
        finally:
            await store.close()
            atomic_json(args.output, report)
    print(
        json.dumps(
            {
                k: v
                for k, v in report.items()
                if k not in {"baseline", "timeline", "historical", "latest"}
            },
            indent=2,
        )
    )
    return 0 if report["status"] == "completed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=6379)
    parser.add_argument("--documents", type=int, choices=(2, 4), default=4)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()

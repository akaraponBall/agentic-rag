"""Live graph ingestion/reuse benchmark in isolated, retained state.

Defaults to the configured articles, copied without modifying the originals.
Reports structural correctness and timings, not held-out answer quality.
"""

import argparse
import asyncio
import json
import logging
import shutil
import tempfile
from dataclasses import replace
from pathlib import Path
from time import perf_counter

from agent_with_tools.config import Settings
from agent_with_tools.document_retrieval import DocumentRetrieval
from agent_with_tools.documents import atomic_json, validate_catalog
from agent_with_tools.store import KnowledgeStore


async def run(args):
    original = Settings.load()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="graph-benchmark-", dir=args.output.parent))
    articles = root / "articles"
    shutil.copytree(args.articles or original.articles, articles)
    settings = replace(
        original,
        articles=articles,
        state=root / "state",
        temporal_mode="required",
        graph_event_enrichment=False,
    )
    report = {
        "kind": "isolated live graph benchmark",
        "state_dir": str(settings.state),
        "model": settings.model,
        "quality_claim": "not established; structural/live checks do not establish final-answer quality",
    }
    store = KnowledgeStore(settings, logging.getLogger("graph-benchmark"))
    try:
        started = perf_counter()
        manifest = await store.ingest()
        report["cold_seconds"] = perf_counter() - started
        catalog = store.temporal_catalog
        adapter = store.temporal_adapter
        if catalog is None or adapter is None:
            raise RuntimeError("Required graph state was not published")
        validate_catalog(catalog, store.collection_chunks(store.active()))
        report.update(
            documents=len(catalog["documents"]),
            relationships=len(catalog["relationships"]),
            graph_name=manifest["temporal"]["graph_name"],
            jobs=catalog["build_metrics"],
            model_metrics=catalog.get("model_metrics", {}),
            coverage={d["source"]: d["graph_coverage"] for d in catalog["documents"]},
            relationship_coverage=catalog["relationship_coverage"],
        )
        query = args.query
        baseline = await store.search(query, 8)
        before = adapter.llm_calls
        discovery = await DocumentRetrieval(store).search(query, 8)
        report["discovery_sources"] = [d["source"] for d in discovery["documents"]]
        report["query_model_calls"] = adapter.llm_calls - before
        started = perf_counter()
        await store.ingest()
        report["reuse_seconds"] = perf_counter() - started
        if store.temporal_adapter is None:
            raise RuntimeError("Graph reuse failed")
        report["reuse_model_calls"] = store.temporal_adapter.llm_calls
        report["baseline_identical_after_reuse"] = baseline == await store.search(
            query, 8
        )
        if (
            report["query_model_calls"]
            or report["reuse_model_calls"]
            or not report["baseline_identical_after_reuse"]
        ):
            raise AssertionError("Reuse/query isolation failed")
        report["status"] = "passed"
    except Exception as error:  # noqa: BLE001 -- Persist only sanitized diagnostics.
        report.update(
            status="failed",
            error_type=type(error).__name__,
            journals=[
                json.loads(p.read_text())
                for p in settings.state.glob("generations/*/journal.json")
            ],
        )
    finally:
        await store.close()
        atomic_json(args.output, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "passed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--articles", type=Path)
    parser.add_argument("--query", default="MCP tools")
    parser.add_argument("--output", type=Path, required=True)
    raise SystemExit(asyncio.run(run(parser.parse_args())))


if __name__ == "__main__":
    main()

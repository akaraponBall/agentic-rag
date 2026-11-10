"""Retrieval-only actual-model evaluation; isolated state, no Cloud upload.

Frozen author-created labels are in corpus.json. They require human review before
quality claims. This measures retrieval, not agent tool selection or final answers.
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


def measure(result, case, source_text):
    sources = {c["source"] for c in result["chunks"]}
    required = set(case["required_sources"])
    citations = all(
        source_text[c["source"]][c["char_start"] : c["char_end"]] == c["text"]
        for c in result["chunks"]
    )
    return {
        "required_document_recall_at_8": len(sources & required) / len(required),
        "forbidden_source_count": len(sources & set(case["forbidden_sources"])),
        "citation_resolvability": citations,
        "returned_passages": len(result["chunks"]),
        "returned_text_characters": sum(len(c["text"]) for c in result["chunks"]),
        "status": result["status"],
    }


async def run(args):
    corpus = json.loads(Path(__file__).with_name("corpus.json").read_text())
    report = {
        "kind": "retrieval-only actual-model evaluation",
        "ground_truth": corpus["ground_truth"],
        "quality_claim": "not established; human review and final-answer audits remain required",
        "cases": [],
    }
    settings = Settings.load()
    report.update(
        model=settings.model,
        embedding_model=settings.embedding_model,
        deployment_revision=settings.graph_deployment_revision,
        structured_output=settings.graph_structured_output,
        graph_output_tokens=settings.graph_llm_max_tokens,
    )
    with tempfile.TemporaryDirectory(prefix="temporal-evaluation-") as directory:
        root = Path(directory)
        articles = root / "articles"
        articles.mkdir()
        for doc in corpus["documents"]:
            (articles / doc["source"]).write_text(doc["text"], encoding="utf-8")
            atomic_json(articles / (doc["source"] + ".meta.json"), doc["metadata"])
        settings = replace(
            settings,
            articles=articles,
            state=root / "state",
            temporal_mode="required",
            graph_event_enrichment=True,
            falkordb_host=args.host,
            falkordb_port=args.port,
        )
        store = KnowledgeStore(settings, logging.getLogger("temporal-evaluation"))
        started = time.perf_counter()
        try:
            manifest = await store.ingest()
            catalog, adapter = store.temporal_catalog, store.temporal_adapter
            if catalog is None or adapter is None:
                raise RuntimeError("Required temporal state was not published")
            report["build_seconds"] = time.perf_counter() - started
            report["temporal"] = manifest["temporal"]
            report["workspace"] = catalog["workspace"]
            report["extraction_calls"] = adapter.llm_calls
            texts = {d["source"]: d["text"] for d in corpus["documents"]}
            for case in corpus["cases"]:
                baseline = await store.search(case["question"], 8)
                bounded = []
                for chunk in baseline["chunks"]:
                    if (
                        sum(len(c["text"]) for c in bounded) + len(chunk["text"])
                        <= 16000
                    ):
                        bounded.append(chunk)
                baseline["chunks"] = bounded
                start = time.perf_counter()
                temporal = await TemporalRetrieval(store).search(
                    case["question"],
                    known_by=case["known_by"],
                    event_start=case["event_start"],
                    event_end=case["event_end"],
                    view="latest" if case["question_type"] == "latest" else "relevance",
                    limit=8,
                )
                report["cases"].append(
                    {
                        "id": case["id"],
                        "split": case["split"],
                        "baseline": measure(baseline, case, texts),
                        "temporal": measure(temporal, case, texts),
                        "temporal_seconds": time.perf_counter() - start,
                    }
                )
            report["status"] = "completed"
        except Exception as error:  # noqa: BLE001 -- Persist a sanitized failure report for any backend/model error.
            report.update(
                status="failed",
                error_type=type(error).__name__,
                elapsed_seconds=time.perf_counter() - started,
                failed_builds=[
                    json.loads(p.read_text())
                    for p in settings.state.glob("generations/*/journal.json")
                ],
            )
        finally:
            await store.close()
            atomic_json(args.output, report)
    print(json.dumps({k: v for k, v in report.items() if k != "cases"}, indent=2))
    return 0 if report["status"] == "completed" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=6379)
    parser.add_argument("--output", type=Path, required=True)
    raise SystemExit(asyncio.run(run(parser.parse_args())))


if __name__ == "__main__":
    main()

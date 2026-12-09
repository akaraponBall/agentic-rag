"""Reproduce: uv run python -m evaluations.compare_lexical --output /tmp/lexical.json"""

import argparse
import json
import tempfile
import time
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from fastembed import SparseTextEmbedding
from qdrant_client import QdrantClient, models

from agent_with_tools.plugins.articles.lexical import BilingualBM25, lexical_identity


def compare(dataset, cache):
    results = {}
    for name, encoder in [
        ("legacy", SparseTextEmbedding("Qdrant/bm25", cache_dir=str(cache))),
        ("bilingual", BilingualBM25(cache)),
    ]:
        with closing(QdrantClient(":memory:")) as client:
            client.create_collection(
                "evaluation",
                vectors_config={},
                sparse_vectors_config={
                    "bm25": models.SparseVectorParams(modifier=models.Modifier.IDF)
                },
            )
            started = time.perf_counter()
            vectors = list(encoder.embed([d["text"] for d in dataset["documents"]]))
            client.upsert(
                "evaluation",
                [
                    models.PointStruct(
                        id=i,
                        payload={"source": doc["id"]},
                        vector={
                            "bm25": models.SparseVector(
                                indices=vec.indices.tolist(), values=vec.values.tolist()
                            )
                        },
                    )
                    for i, (doc, vec) in enumerate(
                        zip(dataset["documents"], vectors, strict=True)
                    )
                ],
            )
            indexing_seconds = time.perf_counter() - started
            cases = []
            for case in dataset["queries"]:
                started = time.perf_counter()
                vec = next(iter(encoder.query_embed(case["query"])))
                hits = client.query_points(
                    "evaluation",
                    using="bm25",
                    query=models.SparseVector(
                        indices=vec.indices.tolist(), values=vec.values.tolist()
                    ),
                    limit=8,
                    score_threshold=0.000001,
                ).points
                ranked = [p.payload["source"] for p in hits]
                relevant = set(case["relevant"])
                rank = next(
                    (i for i, key in enumerate(ranked, 1) if key in relevant), None
                )
                cases.append(
                    case
                    | {
                        "results": ranked,
                        "scores": [p.score for p in hits],
                        "reciprocal_rank": 1 / rank if rank else 0,
                        "recall_at_1": len(relevant & set(ranked[:1])) / len(relevant)
                        if relevant
                        else None,
                        "recall_at_4": len(relevant & set(ranked[:4])) / len(relevant)
                        if relevant
                        else None,
                        "query_ms": (time.perf_counter() - started) * 1000,
                    }
                )
            groups = defaultdict(list)
            for case in cases:
                groups[case["group"]].append(case)
                if case["relevant"] and case["group"] != "cross_language":
                    groups["answerable"].append(case)
                    groups[case["split"]].append(case)
            summary = {}
            for group, rows in groups.items():
                answerable = [r for r in rows if r["relevant"]]
                summary[group] = {
                    "count": len(rows),
                    "mrr_at_8": sum(r["reciprocal_rank"] for r in answerable)
                    / len(answerable)
                    if answerable
                    else None,
                    "recall_at_1": sum(r["recall_at_1"] for r in answerable)
                    / len(answerable)
                    if answerable
                    else None,
                    "recall_at_4": sum(r["recall_at_4"] for r in answerable)
                    / len(answerable)
                    if answerable
                    else None,
                    "empty_result_rate": sum(not r["results"] for r in rows)
                    / len(rows),
                }
            results[name] = {
                "identity": lexical_identity(name, "english"),
                "summary": summary,
                "indexing_seconds": indexing_seconds,
                "cases": cases,
            }
    return results


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset", type=Path, default=Path(__file__).with_name("lexical_en_th.json")
    )
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = compare(
        json.loads(args.dataset.read_text()),
        Path(tempfile.gettempdir()) / "agentic-rag-bm25-test-cache",
    )
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps({k: v["summary"] for k, v in result.items()}, indent=2))


if __name__ == "__main__":
    main()

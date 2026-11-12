"""Offline source checks only; does not initialize stores, models or evaluation."""

import collections
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def require(value, message):
    if not value:
        raise ValueError(message)


def validate():
    sys.path.insert(0, str(ROOT))
    from agent_with_tools.temporal_models import Sidecar

    manifest = json.loads((HERE / "corpus_manifest.json").read_text())
    documents = manifest["documents"]
    require(len(documents) == 24, "Expected 24 new documents")
    records = {d["source"]: d for d in documents}
    require(len(records) == 24, "Duplicate source")
    actual = {p.relative_to(ROOT / "articles").as_posix()
              for p in (ROOT / "articles/connected_temporal").glob("*.md")}
    require(actual == set(records), "Connected source inventory drift")
    texts = {}
    for source, record in records.items():
        path = ROOT / "articles" / source
        sidecar_path = Path(str(path) + ".meta.json")
        require(hashlib.sha256(path.read_bytes()).hexdigest() == record["sha256"], f"Source hash: {source}")
        require(hashlib.sha256(sidecar_path.read_bytes()).hexdigest() == record["sidecar_sha256"], f"Sidecar hash: {source}")
        metadata = Sidecar.model_validate_json(sidecar_path.read_text())
        require(metadata.published_time == record["published_time"], f"Publication: {source}")
        require(metadata.document_kind == record["document_kind"], f"Kind: {source}")
        require(metadata.timezone == "Asia/Bangkok", f"Timezone: {source}")
        require(metadata.source_url.startswith("urn:synthetic:connected-temporal-v1:"), f"Synthetic origin: {source}")
        require(not metadata.event_hints, f"Unexpected injected event hints: {source}")
        published = datetime.fromisoformat(metadata.published_time)
        require(published.utcoffset() is not None, f"Missing offset: {source}")
        text = path.read_text(encoding="utf-8-sig")
        texts[source] = text
        require("All organizations, products, people and events in this document are synthetic." in text, f"Missing fiction label: {source}")
        require(f"Published: {metadata.published_time}" in text, f"Publication body/sidecar mismatch: {source}")
        require(len(text.encode("utf-8")) < 12000, f"Source exceeds default graph-section budget: {source}")
    counts = dict(collections.Counter(d["family"] for d in documents))
    require(counts == manifest["family_counts"], "Family counts")
    split_counts = dict(collections.Counter(d["split_group"] for d in documents))
    require(split_counts == manifest["split_group_counts"], "Split-group counts")
    require(len(split_counts) == 4 and set(split_counts.values()) == {6}, "Keep related histories and distractors grouped")
    relations = manifest["expected_relationships"]
    require(len(relations) == 16, "Expected 16 source-supported positive relation annotations")
    for relation in relations:
        source, target = relation["source"], relation["target"]
        require(source != target and source in records and target in records, "Invalid relationship endpoints")
        require({s["source"] for s in relation["support"]} == {source, target}, "Endpoint support mismatch")
        for span in relation["support"]:
            text = texts[span["source"]]
            start, end = span["start"], span["end"]
            require(0 <= start < end <= len(text), "Span bounds")
            require(text[start:end] == span["quote"], "Exact source span mismatch")
        require(datetime.fromisoformat(records[source]["published_time"]) >= datetime.fromisoformat(records[target]["published_time"]), "Relationship publication direction")
        require(relation["graph_presence"] is None, "Expected labels must remain independent of graph audit")
    require(len(manifest["rejected_relationships"]) == 4, "Expected four distractor pairs")
    for negative in manifest["rejected_relationships"]:
        require(negative["left"] in records and negative["right"] in records, "Unknown negative endpoint")
        require(negative["reject"] and negative["reason"], "Unexplained negative label")
    old = json.loads((ROOT / "docs/evaluation/main_agent_dataset.json").read_text())
    for source, digest in old["article_sha256"].items():
        require(hashlib.sha256((ROOT / source).read_bytes()).hexdigest() == digest, f"Original article changed: {source}")
    print("PASS: 24 synthetic originals, 24 validated sidecars, 16 two-sided exact-span relationships, four distractor pairs; all 16 original articles unchanged.")
    print("Source validation only; no retrieval, model, graph-benefit or answer-quality test.")


if __name__ == "__main__":
    validate()

"""Prepare stable A/B answer-review packets without retrieval-arm metadata.

Packets contain source-grounded references, candidate answers, and only validated
original source text that was returned during that candidate's turn. The separate
mapping file must not be supplied to the judge. Unpaired questions are skipped.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from .comparison_metrics import (
    merge_ranges,
    original_evidence,
    source_name,
    tool_payload,
)

Json = dict[str, Any]
MAPPING_SALT = "main-agent-judge-v1"


def candidate_mapping(case_id: str) -> dict[str, str]:
    """Assign labels by question ID, independent of completion order or run size."""
    swap = hashlib.sha256(f"{MAPPING_SALT}:{case_id}".encode()).digest()[0] & 1
    return {"A": "graph" if swap else "baseline", "B": "baseline" if swap else "graph"}


def evidence_packet(record: Json, texts: dict[str, str]) -> list[Json]:
    """Union validated source spans; never expose summaries or invented context."""
    ranges: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for event in record.get("tool_events", []):
        for item in original_evidence(tool_payload(event.get("result", {}))):
            source = source_name(item["source"])
            original = texts.get(source)
            start, end = item.get("char_start"), item.get("char_end")
            if (
                original is not None
                and type(start) is int
                and type(end) is int
                and 0 <= start < end <= len(original)
                and original[start:end] == item["text"]
            ):
                ranges[source].append((start, end))
    evidence = []
    for source in sorted(ranges):
        original = texts[source]
        for start, end in merge_ranges(ranges[source]):
            evidence.append(
                {
                    "source": source,
                    "char_start": start,
                    "char_end": end,
                    "line_start": original.count("\n", 0, start) + 1,
                    "line_end": original.count("\n", 0, end - 1) + 1,
                    "text": original[start:end],
                }
            )
    return evidence


def prepare_packets(
    dataset: Json, records: list[Json], texts: dict[str, str]
) -> tuple[list[Json], dict[str, dict[str, str]]]:
    paired: dict[str, dict[str, Json]] = defaultdict(dict)
    for record in records:
        case_id, arm = record["id"], record["arm"]
        if arm not in {"baseline", "graph"}:
            raise ValueError(f"Unknown comparison arm for {case_id}")
        if arm in paired[case_id]:
            raise ValueError(f"Duplicate result: {case_id} {arm}")
        paired[case_id][arm] = record
    packets, mapping = [], {}
    for case in dataset["cases"]:
        case_id = case["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]+", case_id):
            raise ValueError("Question ID must be safe as a filename")
        if {"baseline", "graph"} - paired[case_id].keys():
            continue
        assignment = candidate_mapping(case_id)
        candidates = {}
        for label, arm in assignment.items():
            record = paired[case_id][arm]
            candidates[label] = {
                "answer": record.get("answer") or "",
                "original_evidence": evidence_packet(record, texts),
            }
        packets.append(
            {
                "id": case_id,
                "question": case["question"],
                "reference_answer": case["reference_answer"],
                "required_facts": case["required_facts"],
                "reference_sources": case["sources"],
                "equivalent_sources": dataset.get("equivalent_sources", {}),
                "candidates": candidates,
            }
        )
        mapping[case_id] = assignment
    return packets, mapping


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mapping", type=Path, required=True)
    parser.add_argument("--articles", type=Path, default=Path("articles"))
    args = parser.parse_args()
    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    records = [
        json.loads(line)
        for line in args.run.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    texts = {
        path.relative_to(args.articles).as_posix(): path.read_text(encoding="utf-8")
        for path in args.articles.rglob("*")
        if path.is_file() and path.suffix.lower() in {".md", ".markdown", ".txt"}
    }
    packets, mapping = prepare_packets(dataset, records, texts)
    args.output.mkdir(parents=True, exist_ok=True)
    for packet in packets:
        path = args.output / f"{packet['id']}.json"
        path.write_text(
            json.dumps(packet, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    args.mapping.parent.mkdir(parents=True, exist_ok=True)
    args.mapping.write_text(
        json.dumps(mapping, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"Prepared {len(packets)} paired question packets; skipped {len(dataset['cases']) - len(packets)} unpaired questions."
    )


if __name__ == "__main__":
    main()

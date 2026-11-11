"""Deterministic evidence/latency diagnostics, separate from answer judgments.

Document recall measures source presence, not semantic relevance. Literal quote
coverage is a deliberately strict proxy, not a semantic fact-coverage score.
Citation checks establish source/range provenance, never claim entailment.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import statistics
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

Json = dict[str, Any]
BRACKET = re.compile(r"\[([^\[\]\n]+)\]")
SOURCE_CITATION = re.compile(
    r"\s*([^;,\[\]\n]+?\.(?:md|markdown|txt))\s*,\s*lines?\s*"
    r"(\d+\s*(?:[-–—]\s*\d+)?(?:\s*[&,]\s*\d+\s*(?:[-–—]\s*\d+)?)*)\s*",
    re.IGNORECASE,
)


def citation_references(answer: str) -> Iterator[tuple[str, int, int, str, str]]:
    """Yield each source/range within square brackets, including compound cites.

    A semicolon separates source references; ampersands or commas separate line
    ranges for one source. Singular lines and ranges are separate observations.
    Bare source attributions remain outside this deliberately bounded parser.
    """
    for bracket in BRACKET.finditer(answer):
        for reference in bracket[1].split(";"):
            match = SOURCE_CITATION.fullmatch(reference)
            if match is None:
                continue
            for interval in re.split(r"[&,]", match[2]):
                bounds = re.split(r"[-–—]", interval)
                first, last = int(bounds[0]), int(bounds[-1])
                yield source_name(match[1]), first, last, bracket[0], reference.strip()


def source_name(value: str) -> str:
    """Normalize repository-relative source paths without changing basenames."""
    return value.removeprefix("./").removeprefix("articles/")


def merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Merge overlapping/adjacent half-open intervals."""
    merged: list[tuple[int, int]] = []
    for start, end in sorted(ranges):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def covered(start: int, end: int, ranges: list[tuple[int, int]]) -> bool:
    return any(left <= start and end <= right for left, right in ranges)


def tool_payload(value: Any) -> Json:
    """Accept decoded result dictionaries or their JSON transport representation."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    return value if isinstance(value, dict) else {}


def original_evidence(payload: Json) -> list[Json]:
    """Do not mistake graph index cards or relationships for original passages."""
    evidence = []
    if isinstance(payload.get("source"), str) and isinstance(payload.get("text"), str):
        evidence.append(payload)
    for chunk in payload.get("chunks", []):
        if (
            isinstance(chunk, dict)
            and isinstance(chunk.get("source"), str)
            and isinstance(chunk.get("text"), str)
        ):
            evidence.append(chunk)
    return evidence


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def case_metrics(
    record: Json,
    case: Json,
    source_texts: dict[str, str],
    equivalent_sources: dict[str, list[str]] | None = None,
) -> Json:
    char_ranges: dict[str, list[tuple[int, int]]] = defaultdict(list)
    line_ranges: dict[str, list[tuple[int, int]]] = defaultdict(list)
    discovered: set[str] = set()
    edges: set[str] = set()
    tools = record.get("tool_events", record.get("tools", []))
    counts: Counter[str] = Counter()
    invalid_spans = 0
    returned_chars = 0
    evidence_items = 0
    tool_errors = 0
    degraded = 0
    for tool in tools:
        counts[tool.get("name", "unknown")] += 1
        payload = tool_payload(tool.get("result", tool.get("output", {})))
        tool_errors += payload.get("status") == "error"
        degraded += payload.get("status") == "degraded"
        for document in payload.get("documents", []):
            if isinstance(document, dict) and isinstance(document.get("source"), str):
                discovered.add(source_name(document["source"]))
        for edge in payload.get("relationships", []):
            edges.add(json.dumps(edge, sort_keys=True, ensure_ascii=False))
        for item in original_evidence(payload):
            evidence_items += 1
            name, text = source_name(item["source"]), item["text"]
            returned_chars += len(text)
            start, end = item.get("char_start"), item.get("char_end")
            original = source_texts.get(name)
            valid = (
                original is not None
                and type(start) is int
                and type(end) is int
                and 0 <= start <= end <= len(original)
                and original[start:end] == text
            )
            if not valid:
                invalid_spans += 1
                continue
            char_ranges[name].append((start, end))
            # Calculate source line coverage from validated offsets rather than
            # trusting supplied metadata. Partial boundary lines remain partial
            # text; this check alone cannot establish support for a whole claim.
            first = original.count("\n", 0, start) + 1
            last = original.count("\n", 0, max(start, end - 1)) + 1
            # Passage metadata permits the logical terminal empty line when a
            # source ends in a newline. Admit it only for a span reaching EOF;
            # an earlier newline boundary must not expose an unread next line.
            if end == len(original) and original.endswith("\n"):
                last += 1
            if end > start:
                line_ranges[name].append((first, last + 1))
    char_ranges = {name: merge_ranges(ranges) for name, ranges in char_ranges.items()}
    line_ranges = {name: merge_ranges(ranges) for name, ranges in line_ranges.items()}
    references = case.get("sources", [])
    required = {source_name(s["file"]) for s in references}
    retrieved = set(char_ranges)
    alternatives = {
        source_name(name): {source_name(name), *(source_name(a) for a in aliases)}
        for name, aliases in (equivalent_sources or {}).items()
    }
    groups = {name: alternatives.get(name, {name}) for name in required}
    matched = {name for name, group in groups.items() if group & retrieved}
    metadata_matched = {name for name, group in groups.items() if group & discovered}
    accepted_sources = set().union(*groups.values()) if groups else set()
    quote_details = []
    for reference in references:
        name = source_name(reference["file"])
        quotes = reference.get("quotes", [])
        if "quote" in reference:
            quotes = [*quotes, reference["quote"]]
        for quote in quotes:
            occurrences = []
            for accepted in groups.get(name, {name}):
                original = source_texts.get(accepted, "")
                start = original.find(quote)
                while quote and start >= 0:
                    occurrences.append((accepted, start, start + len(quote)))
                    start = original.find(quote, start + 1)
            quote_details.append(
                {
                    "source": name,
                    "quote": quote,
                    "valid_reference_quote": bool(occurrences),
                    "covered": any(
                        covered(start, end, char_ranges.get(accepted, []))
                        for accepted, start, end in occurrences
                    ),
                }
            )
    citation_details = []
    answer = record.get("answer", record.get("final_output", "")) or ""
    for name, first, last, citation, reference in citation_references(answer):
        original = source_texts.get(name)
        resolvable = (
            original is not None and 1 <= first <= last <= original.count("\n") + 1
        )
        citation_details.append(
            {
                "citation": citation,
                "reference": reference,
                "source": name,
                "first_line": first,
                "last_line": last,
                "source_range_resolves": resolvable,
                "range_seen_in_tool_evidence": resolvable
                and covered(first, last + 1, line_ranges.get(name, [])),
            }
        )
    return {
        "id": record["id"],
        "arm": record["arm"],
        "status": record.get("status"),
        "response_seconds": record.get(
            "response_seconds", record.get("duration_seconds")
        ),
        "required_source_count": len(required),
        "required_sources_retrieved": sorted(matched),
        "required_source_recall": ratio(len(matched), len(required)),
        "retrieved_source_count": len(retrieved),
        "retrieved_sources": sorted(retrieved),
        "required_source_precision_proxy": ratio(
            len(accepted_sources & retrieved), len(retrieved)
        ),
        "discovered_metadata_source_count": len(discovered),
        "discovered_metadata_sources": sorted(discovered),
        "required_source_metadata_recall": ratio(len(metadata_matched), len(required)),
        "strict_reference_quote_coverage": ratio(
            sum(1 for q in quote_details if q["covered"]), len(quote_details)
        ),
        "reference_quotes": quote_details,
        "evidence_items_returned": evidence_items,
        "invalid_source_span_count": invalid_spans,
        "returned_source_characters_including_repeats": returned_chars,
        "unique_source_characters": sum(
            end - start for ranges in char_ranges.values() for start, end in ranges
        ),
        "unique_relationship_payloads_seen": len(edges),
        "tool_calls": dict(counts),
        "tool_error_count": tool_errors,
        "degraded_tool_result_count": degraded,
        "recognized_citation_count": len(citation_details),
        "citation_source_range_resolvability": ratio(
            sum(1 for c in citation_details if c["source_range_resolves"]),
            len(citation_details),
        ),
        "citation_range_seen_rate": ratio(
            sum(1 for c in citation_details if c["range_seen_in_tool_evidence"]),
            len(citation_details),
        ),
        "citations": citation_details,
    }


def distribution(values: list[float]) -> Json:
    """p90 uses the nearest-rank convention, not interpolated quantiles."""
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "mean": statistics.mean(ordered) if ordered else None,
        "median": statistics.median(ordered) if ordered else None,
        "p90_nearest_rank": ordered[math.ceil(0.9 * len(ordered)) - 1]
        if ordered
        else None,
        "min": min(ordered) if ordered else None,
        "max": max(ordered) if ordered else None,
    }


def summarize(metrics: list[Json]) -> Json:
    by_arm: dict[str, list[Json]] = defaultdict(list)
    by_case: dict[str, dict[str, Json]] = defaultdict(dict)
    for row in metrics:
        if row["arm"] in by_case[row["id"]]:
            raise ValueError(f"Duplicate result: {row['id']} {row['arm']}")
        by_arm[row["arm"]].append(row)
        by_case[row["id"]][row["arm"]] = row
    summaries = {}
    average_fields = (
        "required_source_recall",
        "required_source_precision_proxy",
        "strict_reference_quote_coverage",
        "unique_source_characters",
        "citation_source_range_resolvability",
        "citation_range_seen_rate",
    )
    for arm, rows in by_arm.items():
        summary = {
            "attempts": len(rows),
            "completed": sum(row["status"] == "completed" for row in rows),
            "response_seconds_all_attempts": distribution(
                [
                    r["response_seconds"]
                    for r in rows
                    if r["response_seconds"] is not None
                ]
            ),
            "response_seconds_completed": distribution(
                [
                    r["response_seconds"]
                    for r in rows
                    if r["status"] == "completed" and r["response_seconds"] is not None
                ]
            ),
        }
        for field in average_fields:
            values = [row[field] for row in rows if row[field] is not None]
            summary[f"mean_{field}"] = statistics.mean(values) if values else None
            summary[f"n_{field}"] = len(values)
        summaries[arm] = summary
    deltas = []
    latency_deltas: list[float] = []
    for case_id, arms in by_case.items():
        if {"baseline", "graph"} <= arms.keys():
            baseline, graph = arms["baseline"], arms["graph"]
            if (
                baseline["response_seconds"] is not None
                and graph["response_seconds"] is not None
            ):
                delta = float(graph["response_seconds"]) - float(
                    baseline["response_seconds"]
                )
                latency_deltas.append(delta)
                deltas.append(
                    {
                        "id": case_id,
                        "graph_minus_baseline_seconds": delta,
                        "both_completed": baseline["status"]
                        == graph["status"]
                        == "completed",
                    }
                )
    return {
        "by_arm": summaries,
        "paired_latency": deltas,
        "paired_latency_delta_seconds": distribution(latency_deltas),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True, help="JSONL result records")
    parser.add_argument("--articles", type=Path, default=Path("articles"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = json.loads(args.dataset.read_text(encoding="utf-8"))
    cases = data if isinstance(data, list) else data["cases"]
    lookup = {case["id"]: case for case in cases}
    texts = {
        path.relative_to(args.articles).as_posix(): path.read_text(encoding="utf-8")
        for path in args.articles.rglob("*")
        if path.is_file() and path.suffix.lower() in {".md", ".markdown", ".txt"}
    }
    records = [
        json.loads(line)
        for line in args.run.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    metrics = [
        case_metrics(
            record,
            lookup[record["id"]],
            texts,
            data.get("equivalent_sources", {}) if isinstance(data, dict) else {},
        )
        for record in records
    ]
    result = {
        "definitions": {
            "required_source_recall": "Fraction of reference source files with validated original text retrieved; not semantic relevance.",
            "required_source_precision_proxy": "Fraction of retrieved source files named by references; alternative relevant sources can be penalized.",
            "strict_reference_quote_coverage": "Fraction of literal support quotes entirely covered by validated retrieved source spans; strict proxy, not semantic fact coverage.",
            "citation_source_range_resolvability": "Recognized square-bracket filename/line references whose named file and logical line bounds exist; semicolon-separated sources, ampersand/comma-separated ranges and singular lines count separately; not entailment. Bare attributions are outside this parser.",
            "citation_range_seen_rate": "Recognized citation line ranges covered by validated tool source spans, with partial boundary lines counted and a terminal empty line admitted only when evidence reaches EOF; not entailment.",
            "response_seconds": "Harness request-to-final-output wall time; startup excluded; failed attempts retained separately.",
            "p90": "Nearest-rank p90, ceil(0.90*n)-th sorted observation.",
        },
        "case_metrics": metrics,
        "summary": summarize(metrics),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

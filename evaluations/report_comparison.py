"""Validate blinded judgments and generate an auditable local comparison report."""

from __future__ import annotations

import argparse
import html
import json
import statistics
from collections import Counter
from pathlib import Path
from typing import Any, TypedDict

Json = dict[str, Any]
DIMENSIONS = ("correctness", "completeness", "grounding", "relevance_calibration")
ARMS = ("baseline", "graph")
NAMES = {"baseline": "Qdrant + BM25", "graph": "Qdrant + BM25 + graph", "tie": "Tie"}


class CandidateScore(TypedDict):
    scores: dict[str, int]
    total: int
    required_fact_coverage: list[str]
    rationale: str
    retrieval_adequacy: str
    blinded_label: str


class ScoredCase(TypedDict):
    id: str
    category: str
    winner: str
    rationale: str
    candidates: dict[str, CandidateScore]
    content_only_totals: dict[str, int]
    content_only_winner: str


def unique_by_id(rows: list[Json], name: str) -> dict[str, Json]:
    result = {}
    for row in rows:
        if row["id"] in result:
            raise ValueError(f"Duplicate {name} ID: {row['id']}")
        result[row["id"]] = row
    return result


def paired_rows(rows: list[Json], name: str) -> dict[str, dict[str, Json]]:
    result: dict[str, dict[str, Json]] = {}
    for row in rows:
        case_id, arm = row["id"], row["arm"]
        if arm not in ARMS:
            raise ValueError(f"Unknown {name} arm: {arm}")
        if arm in result.setdefault(case_id, {}):
            raise ValueError(f"Duplicate {name} pair: {case_id} {arm}")
        result[case_id][arm] = row
    if any(set(arms) != set(ARMS) for arms in result.values()):
        raise ValueError(f"Unpaired {name} question")
    return result


def build_scores(
    dataset: Json, records: list[Json], metrics: Json, judgments: Json, mapping: Json
) -> Json:
    """Refuse incomplete or inconsistent judgments instead of silently scoring."""
    cases = unique_by_id(dataset["cases"], "dataset")
    if len(cases) != 20:
        raise ValueError("The comparison requires exactly 20 frozen questions")
    judged = unique_by_id(judgments["cases"], "judgment")
    runs = paired_rows(records, "run")
    measured = paired_rows(metrics["case_metrics"], "metric")
    for name, values in (
        ("judgments", judged),
        ("runs", runs),
        ("metrics", measured),
        ("mapping", mapping),
    ):
        if set(values) != set(cases):
            raise ValueError(f"{name} IDs must exactly match the 20 dataset IDs")
    unblinded: list[ScoredCase] = []
    for case_id, case in cases.items():
        judgment = judged[case_id]
        if set(judgment["candidates"]) != {"A", "B"}:
            raise ValueError(f"Expected A/B candidates for {case_id}")
        assignment = mapping[case_id]
        if set(assignment) != {"A", "B"} or set(assignment.values()) != set(ARMS):
            raise ValueError(f"Invalid A/B mapping for {case_id}")
        totals = {}
        arm_scores: dict[str, CandidateScore] = {}
        for label in ("A", "B"):
            candidate = judgment["candidates"][label]
            scores = candidate["scores"]
            if set(scores) != set(DIMENSIONS):
                raise ValueError(f"Invalid score dimensions for {case_id} {label}")
            if any(
                type(value) is not int or not 0 <= value <= 4
                for value in scores.values()
            ):
                raise ValueError(f"Scores must be integers 0..4 for {case_id} {label}")
            total = sum(scores.values())
            if candidate["total"] != total:
                raise ValueError(f"Score sum mismatch for {case_id} {label}")
            coverage = candidate["required_fact_coverage"]
            if len(coverage) != len(case["required_facts"]) or any(
                value not in {"supported", "partial", "missing"} for value in coverage
            ):
                raise ValueError(
                    f"Invalid required-fact coverage for {case_id} {label}"
                )
            arm = assignment[label]
            if (
                runs[case_id][arm]["status"] != "completed"
                and not runs[case_id][arm].get("answer")
                and total != 0
            ):
                raise ValueError(
                    f"Failed turn without answer must score zero: {case_id} {label}"
                )
            totals[label] = total
            arm_scores[arm] = {
                "scores": scores,
                "total": total,
                "required_fact_coverage": coverage,
                "rationale": candidate["rationale"],
                "retrieval_adequacy": candidate["retrieval_adequacy"],
                "blinded_label": label,
            }
        expected_winner = (
            "tie"
            if totals["A"] == totals["B"]
            else max(totals, key=lambda label: totals[label])
        )
        if judgment["winner"] != expected_winner:
            raise ValueError(f"Winner does not follow total score: {case_id}")
        content_totals = {
            arm: sum(
                value
                for dimension, value in candidate["scores"].items()
                if dimension != "grounding"
            )
            for arm, candidate in arm_scores.items()
        }
        content_winner = (
            "tie"
            if content_totals["baseline"] == content_totals["graph"]
            else max(content_totals, key=lambda arm: content_totals[arm])
        )
        unblinded.append(
            {
                "id": case_id,
                "category": case["category"],
                "winner": "tie"
                if expected_winner == "tie"
                else assignment[expected_winner],
                "rationale": judgment["rationale"],
                "candidates": arm_scores,
                "content_only_totals": content_totals,
                "content_only_winner": content_winner,
            }
        )
    wins = Counter(row["winner"] for row in unblinded)
    content_wins = Counter(row["content_only_winner"] for row in unblinded)
    summary = {
        "question_count": 20,
        "wins": {arm: wins[arm] for arm in (*ARMS, "tie")},
        "content_only_sensitivity": {
            "status": "secondary post-hoc diagnostic; does not alter primary winner",
            "dimensions": [
                dimension for dimension in DIMENSIONS if dimension != "grounding"
            ],
            "wins": {arm: content_wins[arm] for arm in (*ARMS, "tie")},
        },
        "by_arm": {},
    }
    category_results = {}
    for category in dict.fromkeys(case["category"] for case in cases.values()):
        selected = [row for row in unblinded if row["category"] == category]
        category_counts = Counter(row["winner"] for row in selected)
        category_results[category] = {
            "question_count": len(selected),
            "wins": {arm: category_counts[arm] for arm in (*ARMS, "tie")},
        }
    summary["category_wins"] = category_results
    usage_groups = {}
    graph_used_ids = {
        case_id
        for case_id in cases
        if any(
            event["name"] in {"search_document_graph", "get_document_relationships"}
            for event in runs[case_id]["graph"].get("tool_events", [])
        )
    }
    for group in ("used", "unused"):
        selected = [
            row
            for row in unblinded
            if (row["id"] in graph_used_ids) == (group == "used")
        ]
        group_counts = Counter(row["winner"] for row in selected)
        usage_groups[group] = {
            "question_count": len(selected),
            "case_ids": [row["id"] for row in selected],
            "wins": {arm: group_counts[arm] for arm in (*ARMS, "tie")},
        }
    summary["graph_discovery_usage_groups"] = usage_groups
    for arm in ARMS:
        arm_runs = [runs[case_id][arm] for case_id in cases]
        tool_counts: Counter[str] = Counter(
            event["name"] for row in arm_runs for event in row.get("tool_events", [])
        )
        summary["by_arm"][arm] = {
            "mean_answer_score_of_16": statistics.mean(
                row["candidates"][arm]["total"] for row in unblinded
            ),
            "score_by_dimension": {
                dimension: statistics.mean(
                    row["candidates"][arm]["scores"][dimension] for row in unblinded
                )
                for dimension in DIMENSIONS
            },
            "completed": sum(row["status"] == "completed" for row in arm_runs),
            "model_calls": sum(row.get("model_calls", 0) for row in arm_runs),
            "tool_calls": sum(row.get("tool_calls", 0) for row in arm_runs),
            "usage": {
                key: sum(row.get("usage", {}).get(key, 0) for row in arm_runs)
                for key in ("input_tokens", "output_tokens", "total_tokens")
            },
            "tools_executed": dict(tool_counts),
            "turns_using_graph_discovery_or_relationship_tools": sum(
                any(
                    event["name"]
                    in {"search_document_graph", "get_document_relationships"}
                    for event in row.get("tool_events", [])
                )
                for row in arm_runs
            ),
            "turns_using_graph_arm_extra_tools": sum(
                any(
                    event["name"] not in {"search_articles", "read_article_chunk"}
                    for event in row.get("tool_events", [])
                )
                for row in arm_runs
            ),
        }
    summary["overall_winner"] = (
        "tie"
        if wins["baseline"] == wins["graph"]
        else max(ARMS, key=lambda arm: wins[arm])
    )
    return {"rubric": judgments.get("rubric"), "summary": summary, "cases": unblinded}


def cell(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def number(value: float | None, digits: int = 2) -> str:
    return "n/a" if value is None else f"{value:.{digits}f}"


def percentage(value: float | None) -> str:
    return "n/a" if value is None else f"{value * 100:.1f}%"


def write_charts(directory: Path, scores: Json, records: list[Json]) -> None:
    wins = scores["summary"]["wins"]
    runs = paired_rows(records, "run")
    values = [
        {
            "id": row["id"],
            **{arm: runs[row["id"]][arm]["duration_seconds"] for arm in ARMS},
        }
        for row in scores["cases"]
    ]
    chart_data = {
        "wins": wins,
        "paired_response_seconds": values,
        "latency_includes_failed_attempts": True,
    }
    (directory / "chart_data.json").write_text(
        json.dumps(chart_data, indent=2) + "\n", encoding="utf-8"
    )
    labels = [("baseline", "#2563eb"), ("graph", "#c2410c"), ("tie", "#475569")]
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="210" viewBox="0 0 800 210" role="img" aria-labelledby="title"><title id="title">Answer-quality wins across 20 questions; ties award no win</title><rect width="800" height="210" fill="white"/>'
    ]
    for index, (key, color) in enumerate(labels):
        y = 30 + index * 55
        svg.append(
            f'<text x="12" y="{y + 20}" font-family="sans-serif" font-size="15" fill="#0f172a">{html.escape(NAMES[key])}</text><rect x="250" y="{y}" width="{wins[key] * 22}" height="28" fill="{color}"/><text x="{260 + wins[key] * 22}" y="{y + 20}" font-family="sans-serif" font-size="15" fill="#0f172a">{wins[key]}</text>'
        )
    svg.append(
        '<text x="250" y="198" font-family="sans-serif" font-size="13" fill="#334155">Question count (common zero baseline; maximum 20)</text></svg>'
    )
    (directory / "wins.svg").write_text("".join(svg), encoding="utf-8")
    maximum = max(value[arm] for value in values for arm in ARMS) * 1.08 or 1
    scale = 650 / maximum
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="930" height="740" viewBox="0 0 930 740" role="img" aria-labelledby="title"><title id="title">Request-to-complete-answer seconds by question; lower is faster</title><rect width="930" height="740" fill="white"/><text x="90" y="25" font-family="sans-serif" font-size="15" fill="#2563eb">Blue: Qdrant + BM25</text><text x="350" y="25" font-family="sans-serif" font-size="15" fill="#c2410c">Orange: plus graph</text>'
    ]
    for tick in range(6):
        x = 90 + 650 * tick / 5
        svg.append(
            f'<line x1="{x}" x2="{x}" y1="45" y2="685" stroke="#e2e8f0"/><text x="{x}" y="710" text-anchor="middle" font-family="sans-serif" font-size="13" fill="#334155">{maximum * tick / 5:.0f}</text>'
        )
    for index, value in enumerate(values):
        y = 60 + index * 32
        left, right = (90 + value[arm] * scale for arm in ARMS)
        svg.append(
            f'<text x="20" y="{y + 5}" font-family="sans-serif" font-size="14" fill="#0f172a">{html.escape(value["id"])}</text><line x1="{left}" x2="{right}" y1="{y}" y2="{y}" stroke="#94a3b8"/>'
        )
        for arm, color, offset in (
            ("baseline", "#2563eb", -4),
            ("graph", "#c2410c", 4),
        ):
            x = 90 + value[arm] * scale
            svg.append(f'<circle cx="{x}" cy="{y + offset}" r="4" fill="{color}"/>')
        svg.append(
            f'<text x="760" y="{y + 5}" font-family="sans-serif" font-size="12" fill="#334155">{value["baseline"]:.1f}s / {value["graph"]:.1f}s</text>'
        )
    svg.append(
        '<text x="350" y="735" font-family="sans-serif" font-size="14" fill="#334155">Response time (seconds, startup excluded)</text></svg>'
    )
    (directory / "latency.svg").write_text("".join(svg), encoding="utf-8")


def write_report(
    dataset: Json, records: list[Json], metrics: Json, scores: Json, output: Path
) -> None:
    directory = output.parent
    directory.mkdir(parents=True, exist_ok=True)
    runs = paired_rows(records, "run")
    measured = paired_rows(metrics["case_metrics"], "metric")
    summary, means = scores["summary"], metrics["summary"]["by_arm"]
    wins = summary["wins"]
    winner = summary["overall_winner"]
    report = [
        "# Main-agent answer quality with and without graph tools",
        "",
        f"On this frozen 20-question diagnostic set, **{NAMES['graph']} won {wins['graph']} questions**, **{NAMES['baseline']} won {wins['baseline']}**, and **{wins['tie']} tied**. "
        + (
            "The configurations tied on question wins."
            if winner == "tie"
            else f"The winner by the predefined question-win rule is **{NAMES[winner]}**."
        ),
        "",
        "One win point goes to the higher answer-rubric total for each question; ties award neither arm a win. Speed does not break quality ties. These observations compare the complete configurations, including discovery and reading tools; they do not isolate the causal value of graph edges.",
        "",
        "![Answer-quality wins](wins.svg)",
        "",
        "## Quality, retrieval and efficiency",
        "",
        "| Metric | Qdrant + BM25 | Qdrant + BM25 + graph |",
        "|---|---:|---:|",
    ]
    quality = summary["by_arm"]
    rows = [
        ("Question wins / 20", str(wins["baseline"]), str(wins["graph"])),
        (
            "Mean answer score / 16",
            *(number(quality[arm]["mean_answer_score_of_16"]) for arm in ARMS),
        ),
        *[
            (
                f"Mean {dimension.replace('_', ' ')} / 4",
                *(
                    number(quality[arm]["score_by_dimension"][dimension])
                    for arm in ARMS
                ),
            )
            for dimension in DIMENSIONS
        ],
        (
            "Completed final answers / 20",
            *(str(quality[arm]["completed"]) for arm in ARMS),
        ),
        (
            "Mean required-source recall",
            *(percentage(means[arm]["mean_required_source_recall"]) for arm in ARMS),
        ),
        (
            "Mean strict reference-quote coverage",
            *(
                percentage(means[arm]["mean_strict_reference_quote_coverage"])
                for arm in ARMS
            ),
        ),
        (
            "Mean response seconds, all attempts",
            *(
                number(means[arm]["response_seconds_all_attempts"]["mean"])
                for arm in ARMS
            ),
        ),
        (
            "Median response seconds, all attempts",
            *(
                number(means[arm]["response_seconds_all_attempts"]["median"])
                for arm in ARMS
            ),
        ),
        (
            "p90 response seconds, nearest rank",
            *(
                number(means[arm]["response_seconds_all_attempts"]["p90_nearest_rank"])
                for arm in ARMS
            ),
        ),
        ("Model calls, total", *(str(quality[arm]["model_calls"]) for arm in ARMS)),
        ("Tool calls, total", *(str(quality[arm]["tool_calls"]) for arm in ARMS)),
        (
            "Input tokens, total",
            *(str(quality[arm]["usage"]["input_tokens"]) for arm in ARMS),
        ),
        (
            "Output tokens, total",
            *(str(quality[arm]["usage"]["output_tokens"]) for arm in ARMS),
        ),
        (
            "Turns using graph discovery/relationship tools",
            *(
                str(quality[arm]["turns_using_graph_discovery_or_relationship_tools"])
                for arm in ARMS
            ),
        ),
    ]
    report.extend(f"| {label} | {left} | {right} |" for label, left, right in rows)
    report.extend(
        [
            "",
            "### Question categories",
            "",
            "| Category | Questions | Baseline wins | Graph wins | Ties |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for category, result in summary["category_wins"].items():
        count = result["wins"]
        report.append(
            f"| {cell(category)} | {result['question_count']} | {count['baseline']} | {count['graph']} | {count['tie']} |"
        )
    report.extend(
        [
            "",
            "### Observed graph-tool use",
            "",
            "These groups are defined after execution by whether the graph-arm agent actually called `search_document_graph` or `get_document_relationships`. They are diagnostic selections, not randomized groups: question difficulty and agent choices can affect both tool use and outcomes. A win with no graph discovery call is not evidence that graph traversal caused the improvement.",
            "",
            "| Graph discovery/relationship tools | Questions | Baseline wins | Graph wins | Ties |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for group, result in summary["graph_discovery_usage_groups"].items():
        count = result["wins"]
        report.append(
            f"| {group.title()} | {result['question_count']} | {count['baseline']} | {count['graph']} | {count['tie']} |"
        )
    report.extend(
        [
            "",
            "Required-source recall counts reference documents with validated original text returned, not semantic relevance. Literal quote coverage is a strict diagnostic proxy: alternative passages can answer correctly without matching a reference quote. Means use 20 questions per arm; absence of recognized citations is missing, rather than perfect, citation validity.",
            "",
            (
                "**Secondary post-hoc sensitivity check:** excluding grounding and comparing only correctness + completeness + relevance/calibration (maximum 12), "
                f"the baseline wins {summary['content_only_sensitivity']['wins']['baseline']}, the graph configuration wins {summary['content_only_sensitivity']['wins']['graph']}, and {summary['content_only_sensitivity']['wins']['tie']} questions tie. "
                "This diagnostic distinguishes content dimensions from evidence/citation compliance; it does not replace or change the predefined primary answer-quality winner. Grounding includes source support as well as citation usability, so differences are not necessarily formatting alone."
            ),
            "",
            f"The mean paired response-time difference (graph minus baseline) was **{number(metrics['summary']['paired_latency_delta_seconds']['mean'])} seconds**. Positive values mean the graph configuration took longer. Full attempt and completed-only distributions are retained in [metrics.json](metrics.json).",
            "",
            "![Paired response times](latency.svg)",
            "",
            "## Per-question decisions",
            "",
            "Answer dimensions are correctness, completeness, grounding, and relevance/calibration, each 0–4 (maximum 16). The reference facts and source quotations were frozen before execution. Candidate A/B labels were shuffled deterministically before judging; final decisions were reviewed against original evidence.",
            "",
            "| Question | Category | Baseline score / 16 | Graph score / 16 | Winner | Baseline seconds | Graph seconds | Blinded labels | Judgment |",
            "|---|---|---:|---:|---|---:|---:|---|---|",
        ]
    )
    for row in scores["cases"]:
        case_id = row["id"]
        label_map = {
            candidate["blinded_label"]: NAMES[arm]
            for arm, candidate in row["candidates"].items()
        }
        legend = f"A = {label_map['A']}; B = {label_map['B']}"
        report.append(
            f"| [{case_id}](questions.md#{case_id.lower()}) | {cell(row['category'])} | {row['candidates']['baseline']['total']} | {row['candidates']['graph']['total']} | {NAMES[row['winner']]} | {number(runs[case_id]['baseline']['duration_seconds'])} | {number(runs[case_id]['graph']['duration_seconds'])} | {legend} | {cell(row['rationale'])} |"
        )
    report.extend(["", "## Evidence and individual score dimensions", ""])
    for row in scores["cases"]:
        case_id = row["id"]
        label_map = {
            candidate["blinded_label"]: NAMES[arm]
            for arm, candidate in row["candidates"].items()
        }
        report.extend(
            [
                f"### {case_id}",
                "",
                f"**Blinded labels:** A = {label_map['A']}; B = {label_map['B']}.",
                "",
                f"**Decision:** {NAMES[row['winner']]}. {row['rationale']}",
                "",
            ]
        )
        for arm in ARMS:
            candidate = row["candidates"][arm]
            metric = measured[case_id][arm]
            dimensions = ", ".join(
                f"{name.replace('_', ' ')} {candidate['scores'][name]}/4"
                for name in DIMENSIONS
            )
            report.extend(
                [
                    f"**{NAMES[arm]}:** {dimensions}. {candidate['rationale']}",
                    "",
                    f"Retrieval judgment: {candidate['retrieval_adequacy']}",
                    "",
                    f"Required-fact coverage in dataset order: {', '.join(candidate['required_fact_coverage'])}. Source recall {percentage(metric['required_source_recall'])}; strict quote coverage {percentage(metric['strict_reference_quote_coverage'])}; {metric['unique_source_characters']} unique source characters; {metric['invalid_source_span_count']} invalid original-text spans.",
                    "",
                ]
            )
    report.extend(
        [
            "## Test process and reproducibility",
            "",
            "The evaluation reused the existing published graph and copied vector snapshot without ingestion. Both arms used the production model, system prompt and configured budgets, with fresh conversations, sequential turns and alternating first-arm order. Model/tool work and complete answer generation are inside the response timer; snapshot preparation and startup are outside it. No web/MCP tools or external tracing were used. Failures were retained without best-of-N selection.",
            "",
            "[Protocol and scoring anchors](protocol.md), [runner audit](runner_audit.md), [validation record](validation.md), [runtime source provenance](runtime_provenance.json), [frozen questions and references](questions.md), [complete delivered answers](answers.md), [machine-readable dataset](main_agent_dataset.json), [raw run records](run/results.jsonl), [safe run metadata](run/metadata.json), [blinded judgments](blinded_judgments.json), [A/B mapping](judge_mapping.json), [unblinded scores](scores.json), [deterministic metrics](metrics.json), and [chart source values](chart_data.json) retain the evidence trail.",
            "",
            "Dataset article hashes use raw file bytes. Run metadata source hashes use normalized UTF-8 text to compare against the indexed source snapshot. A CRLF/LF difference can therefore produce different hashes without changed source content; raw dataset hashes were checked before running.",
            "",
            "## Interpretation and recommendation",
            "",
            "Use the observed question-win result as evidence for this corpus, model, existing graph and tool-selection policy. Inspect the source-specific decisions above before changing the default configuration. The graph arm adds document discovery and bounded whole-document reads as well as relationship traversal; this comparison cannot attribute improvements specifically to saved edges.",
            "",
            "The 20 author-created questions are a diagnostic sample, with one response per arm. Small win or latency differences can reflect model variation, shared-server load, caching or evaluator judgment. The assistant authored the dataset and reviewed the scores, so this is not independent human validation. A/B blinding removes explicit configuration metadata but wording can still suggest tool choices. Existing graph relationship coverage is partial and incident enrichment is disabled.",
            "",
            "Before making a general quality claim, repeat the frozen set with multiple independent runs and human review, add real user questions, and compare graph discovery with relationship expansion disabled while retaining the same reading interface. That ablation is needed to isolate whether saved relationships add value beyond document discovery and broader source reads.",
            "",
        ]
    )
    output.write_text("\n".join(report), encoding="utf-8")
    questions = [
        "# Frozen evaluation questions and reference answers",
        "",
        "These references and exact source quotations were fixed before agent runs. See [dataset notes](dataset_notes.md) and [the machine-readable frozen dataset](main_agent_dataset.json).",
        "",
    ]
    answers = [
        "# Complete delivered answers",
        "",
        "Answers below are reproduced from recorded turns. Run status and timing are operational metadata, not part of the agent's answer. See [raw tool evidence](run/results.jsonl) and [judgments](report.md).",
        "",
    ]
    for case in dataset["cases"]:
        case_id = case["id"]
        questions.extend(
            [
                f"## {case_id}",
                "",
                f"**{case['category']} / {case['difficulty']}**",
                "",
                case["question"],
                "",
                "**Reference answer:** " + case["reference_answer"],
                "",
                "Required facts:",
                "",
            ]
        )
        questions.extend(f"- {fact}" for fact in case["required_facts"])
        questions.extend(["", "Source support:", ""])
        for source in case["sources"]:
            questions.append(f"- [{source['file']}](<../../{source['file']}>)")
            questions.extend(f"  - {quote}" for quote in source["quotes"])
        questions.append("")
        answers.extend([f"## {case_id}", "", case["question"], ""])
        for arm in ARMS:
            record = runs[case_id][arm]
            answers.extend(
                [
                    f"### {NAMES[arm]}",
                    "",
                    f"Status: {record['status']}; response time: {record['duration_seconds']:.3f}s.",
                    "",
                    record.get("answer") or "*No final answer was delivered.*",
                    "",
                ]
            )
    (directory / "questions.md").write_text("\n".join(questions), encoding="utf-8")
    (directory / "answers.md").write_text("\n".join(answers), encoding="utf-8")
    (directory / "scores.json").write_text(
        json.dumps(scores, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    write_charts(directory, scores, records)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("dataset", "run", "metrics", "judgments", "mapping", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    load = lambda path: json.loads(path.read_text(encoding="utf-8"))
    dataset, metrics, judgments, mapping = (
        load(path)
        for path in (args.dataset, args.metrics, args.judgments, args.mapping)
    )
    records = [
        json.loads(line)
        for line in args.run.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    scores = build_scores(dataset, records, metrics, judgments, mapping)
    write_report(dataset, records, metrics, scores, args.output)
    print(json.dumps(scores["summary"], indent=2))


if __name__ == "__main__":
    main()

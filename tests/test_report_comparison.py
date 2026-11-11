"""Reject inconsistent comparison decisions rather than publishing bad scores."""

import unittest
from copy import deepcopy

from evaluations.report_comparison import build_scores


def inputs():
    cases = [
        {"id": f"Q{i:02}", "category": "simple", "required_facts": ["fact"]}
        for i in range(1, 21)
    ]
    rows = [
        {"id": case["id"], "arm": arm, "status": "completed"}
        for case in cases
        for arm in ("baseline", "graph")
    ]
    candidate = {
        "scores": {
            "correctness": 4,
            "completeness": 4,
            "grounding": 4,
            "relevance_calibration": 4,
        },
        "total": 16,
        "required_fact_coverage": ["supported"],
        "rationale": "r",
        "retrieval_adequacy": "r",
    }
    judgments = {
        "cases": [
            {
                "id": case["id"],
                "candidates": {"A": deepcopy(candidate), "B": deepcopy(candidate)},
                "winner": "tie",
                "rationale": "r",
            }
            for case in cases
        ]
    }
    mapping = {case["id"]: {"A": "baseline", "B": "graph"} for case in cases}
    return {"cases": cases}, rows, {"case_metrics": rows}, judgments, mapping


class ReportComparisonTests(unittest.TestCase):
    def test_unblinding_and_equal_scores_award_no_win_points(self):
        dataset, rows, metrics, judgments, mapping = inputs()
        judgments["cases"][0]["candidates"]["B"]["scores"]["grounding"] = 3
        judgments["cases"][0]["candidates"]["B"]["total"] = 15
        judgments["cases"][0]["winner"] = "A"
        mapping["Q01"] = {"A": "graph", "B": "baseline"}
        next(row for row in rows if row["id"] == "Q01" and row["arm"] == "graph")[
            "tool_events"
        ] = [{"name": "search_document_graph"}]
        result = build_scores(dataset, rows, metrics, judgments, mapping)
        self.assertEqual(
            result["summary"]["wins"], {"baseline": 0, "graph": 1, "tie": 19}
        )
        self.assertEqual(result["cases"][0]["candidates"]["graph"]["total"], 16)
        self.assertEqual(
            result["summary"]["category_wins"]["simple"]["wins"],
            {"baseline": 0, "graph": 1, "tie": 19},
        )
        self.assertEqual(
            result["summary"]["graph_discovery_usage_groups"]["used"],
            {
                "question_count": 1,
                "case_ids": ["Q01"],
                "wins": {"baseline": 0, "graph": 1, "tie": 0},
            },
        )
        self.assertEqual(
            result["summary"]["graph_discovery_usage_groups"]["unused"][
                "question_count"
            ],
            19,
        )
        self.assertEqual(
            result["summary"]["content_only_sensitivity"]["wins"],
            {"baseline": 0, "graph": 0, "tie": 20},
        )

    def test_rejects_missing_pairs_bad_score_sums_and_winner_disagreement(self):
        dataset, rows, metrics, judgments, mapping = inputs()
        with self.assertRaisesRegex(ValueError, "Unpaired"):
            build_scores(dataset, rows[:-1], metrics, judgments, mapping)
        bad = deepcopy(judgments)
        bad["cases"][0]["candidates"]["A"]["scores"]["correctness"] = True
        with self.assertRaisesRegex(ValueError, "integers 0..4"):
            build_scores(dataset, rows, metrics, bad, mapping)
        bad = deepcopy(judgments)
        bad["cases"][0]["candidates"]["A"]["total"] = 15
        with self.assertRaisesRegex(ValueError, "sum mismatch"):
            build_scores(dataset, rows, metrics, bad, mapping)
        bad = deepcopy(judgments)
        bad["cases"][0]["winner"] = "A"
        with self.assertRaisesRegex(ValueError, "Winner"):
            build_scores(dataset, rows, metrics, bad, mapping)
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            build_scores(dataset, [*rows, rows[0]], metrics, judgments, mapping)


if __name__ == "__main__":
    unittest.main()

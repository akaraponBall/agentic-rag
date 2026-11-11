"""Evidence provenance and paired diagnostic arithmetic for live evaluations."""

import unittest

from evaluations.comparison_metrics import case_metrics, distribution, summarize


class ComparisonMetricsTests(unittest.TestCase):
    def test_compound_sources_multiple_ranges_and_singular_lines(self):
        row = {
            "id": "q",
            "arm": "baseline",
            "answer": "[a.md, lines 1-2 & 3-4; b.md, line2] [b.md, line 1] [b.md, lines 2-9]",
        }
        result = case_metrics(
            row, {"sources": []}, {"a.md": "1\n2\n3\n4", "b.md": "1\n2"}
        )
        self.assertEqual(result["recognized_citation_count"], 5)
        self.assertEqual(
            [
                (item["source"], item["first_line"], item["last_line"])
                for item in result["citations"]
            ],
            [
                ("a.md", 1, 2),
                ("a.md", 3, 4),
                ("b.md", 2, 2),
                ("b.md", 1, 1),
                ("b.md", 2, 9),
            ],
        )
        self.assertEqual(result["citation_source_range_resolvability"], 0.8)
        self.assertEqual(result["citation_range_seen_rate"], 0)

    def test_logical_terminal_empty_line_is_valid_only_seen_with_eof_evidence(self):
        text = "one\ntwo\n"
        row = {
            "id": "q",
            "arm": "baseline",
            "answer": "Supported [a.md, lines 1-3]. Beyond EOF [a.md, lines 1-4].",
            "tool_events": [
                {
                    "name": "search_articles",
                    "result": {
                        "chunks": [
                            {
                                "source": "a.md",
                                "text": text,
                                "char_start": 0,
                                "char_end": len(text),
                            }
                        ]
                    },
                }
            ],
        }
        result = case_metrics(row, {"sources": []}, {"a.md": text})
        self.assertTrue(result["citations"][0]["source_range_resolves"])
        self.assertTrue(result["citations"][0]["range_seen_in_tool_evidence"])
        self.assertFalse(result["citations"][1]["source_range_resolves"])
        self.assertFalse(result["citations"][1]["range_seen_in_tool_evidence"])
        row["tool_events"][0]["result"]["chunks"][0].update(text=text[:4], char_end=4)
        result = case_metrics(row, {"sources": []}, {"a.md": text})
        self.assertTrue(result["citations"][0]["source_range_resolves"])
        self.assertFalse(result["citations"][0]["range_seen_in_tool_evidence"])

    def test_metadata_is_not_evidence_and_invalid_spans_do_not_count(self):
        row = {
            "id": "q",
            "arm": "graph",
            "status": "completed",
            "answer": "Claim [a.md, lines 1-1]",
            "tool_events": [
                {
                    "name": "search_document_graph",
                    "result": {
                        "documents": [{"source": "a.md", "description": "right fact"}]
                    },
                },
                {
                    "name": "search_articles",
                    "result": {
                        "chunks": [
                            {
                                "source": "a.md",
                                "text": "wrong",
                                "char_start": 0,
                                "char_end": 5,
                            }
                        ]
                    },
                },
            ],
        }
        case = {"sources": [{"file": "articles/a.md", "quotes": ["right fact"]}]}
        result = case_metrics(row, case, {"a.md": "right fact\n"})
        self.assertEqual(result["required_source_recall"], 0)
        self.assertEqual(result["required_source_metadata_recall"], 1)
        self.assertEqual(result["invalid_source_span_count"], 1)
        self.assertEqual(result["strict_reference_quote_coverage"], 0)
        self.assertEqual(result["citation_source_range_resolvability"], 1)
        self.assertEqual(result["citation_range_seen_rate"], 0)

    def test_overlap_dedup_quote_spanning_adjacent_passages_and_alias(self):
        text = "one\ntwo\nthree\n"
        row = {
            "id": "q",
            "arm": "graph",
            "answer": "Claim [alias.md, lines 1-3]. Bad [missing.md, lines 1-2]",
            "tool_events": [
                {
                    "name": "read_document",
                    "result": {
                        "source": "alias.md",
                        "text": text[:8],
                        "char_start": 0,
                        "char_end": 8,
                    },
                },
                {
                    "name": "read_document",
                    "result": {
                        "source": "alias.md",
                        "text": text[4:],
                        "char_start": 4,
                        "char_end": len(text),
                    },
                },
            ],
        }
        case = {"sources": [{"file": "a.md", "quotes": ["two\nthree"]}]}
        result = case_metrics(
            row, case, {"a.md": text, "alias.md": text}, {"a.md": ["alias.md"]}
        )
        self.assertEqual(result["required_source_recall"], 1)
        self.assertEqual(result["required_source_precision_proxy"], 1)
        self.assertEqual(result["strict_reference_quote_coverage"], 1)
        self.assertEqual(result["unique_source_characters"], len(text))
        self.assertEqual(
            result["returned_source_characters_including_repeats"], len(text) + 4
        )
        self.assertEqual(result["citation_source_range_resolvability"], 0.5)
        self.assertEqual(result["citation_range_seen_rate"], 0.5)

    def test_empty_citations_and_invalid_reference_are_not_perfect_scores(self):
        result = case_metrics(
            {"id": "q", "arm": "baseline", "answer": "Uncited"},
            {"sources": [{"file": "a.md", "quotes": ["absent"]}]},
            {"a.md": "real"},
        )
        self.assertIsNone(result["citation_source_range_resolvability"])
        self.assertFalse(result["reference_quotes"][0]["valid_reference_quote"])
        self.assertEqual(result["strict_reference_quote_coverage"], 0)

    def test_latency_failed_attempts_paired_and_nearest_rank_p90(self):
        metrics = []
        for case_id, arm, status, seconds in [
            ("a", "baseline", "completed", 2),
            ("a", "graph", "completed", 3),
            ("b", "baseline", "failed", 10),
            ("b", "graph", "completed", 5),
        ]:
            metrics.append(
                case_metrics(
                    {
                        "id": case_id,
                        "arm": arm,
                        "status": status,
                        "duration_seconds": seconds,
                    },
                    {"sources": []},
                    {},
                )
            )
        result = summarize(metrics)
        self.assertEqual(
            result["by_arm"]["baseline"]["response_seconds_all_attempts"]["mean"], 6
        )
        self.assertEqual(
            result["by_arm"]["baseline"]["response_seconds_completed"]["mean"], 2
        )
        self.assertEqual(result["paired_latency_delta_seconds"]["mean"], -2)
        self.assertFalse(result["paired_latency"][1]["both_completed"])
        self.assertEqual(distribution(list(range(1, 21)))["p90_nearest_rank"], 18)
        with self.assertRaisesRegex(ValueError, "Duplicate result"):
            summarize([metrics[0], metrics[0]])


if __name__ == "__main__":
    unittest.main()

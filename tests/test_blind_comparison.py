"""Stable blinding and original-evidence boundaries for answer review."""

import json
import unittest

from evaluations.blind_comparison import candidate_mapping, prepare_packets


class BlindComparisonTests(unittest.TestCase):
    def test_stable_mapping_skips_unpaired_and_excludes_operational_metadata(self):
        dataset = {
            "cases": [
                {
                    "id": name,
                    "question": "Why?",
                    "reference_answer": "Fact",
                    "required_facts": ["Fact"],
                    "sources": [],
                }
                for name in ("Q01", "Q02")
            ]
        }
        rows = [
            {
                "id": "Q01",
                "arm": arm,
                "answer": answer,
                "duration_seconds": 12,
                "model_api": "responses",
                "tool_events": [
                    {
                        "name": "search_document_graph",
                        "arguments": {"query": "secret"},
                        "result": {
                            "documents": [{"description": "metadata-only-secret"}]
                        },
                    }
                ],
            }
            for arm, answer in (("baseline", "first"), ("graph", "second"))
        ]
        packets, mapping = prepare_packets(dataset, rows, {})
        reversed_packets, reversed_mapping = prepare_packets(
            dataset, list(reversed(rows)), {}
        )
        self.assertEqual(packets, reversed_packets)
        self.assertEqual(mapping, reversed_mapping)
        self.assertEqual(mapping["Q01"], candidate_mapping("Q01"))
        self.assertEqual(set(mapping["Q01"].values()), {"baseline", "graph"})
        self.assertEqual(len(packets), 1)
        serialized = json.dumps(packets)
        for forbidden in (
            "baseline",
            "graph",
            "duration_seconds",
            "model_api",
            "metadata-only-secret",
            "search_document",
            "arguments",
        ):
            self.assertNotIn(forbidden, serialized)
        more_rows = [*rows, {"id": "Q02", "arm": "baseline", "answer": "third"}]
        self.assertEqual(prepare_packets(dataset, more_rows, {}), (packets, mapping))

    def test_original_spans_merge_without_unretrieved_gaps_or_forged_text(self):
        text = "one\ntwo\nthree\nfour\n"
        row = {"id": "Q01", "arm": "baseline", "answer": "a", "tool_events": []}
        for start, end, override in [
            (0, 4, None),
            (2, 8, None),
            (14, 19, None),
            (8, 14, "forged"),
        ]:
            row["tool_events"].append(
                {
                    "name": "search_articles",
                    "result": {
                        "chunks": [
                            {
                                "source": "a.md",
                                "text": override if override else text[start:end],
                                "char_start": start,
                                "char_end": end,
                            }
                        ]
                    },
                }
            )
        dataset = {
            "cases": [
                {
                    "id": "Q01",
                    "question": "q",
                    "reference_answer": "r",
                    "required_facts": [],
                    "sources": [],
                }
            ]
        }
        packets, mapping = prepare_packets(
            dataset, [row, {"id": "Q01", "arm": "graph", "answer": "b"}], {"a.md": text}
        )
        label = next(
            label for label, arm in mapping["Q01"].items() if arm == "baseline"
        )
        spans = packets[0]["candidates"][label]["original_evidence"]
        self.assertEqual(
            [(span["char_start"], span["char_end"]) for span in spans],
            [(0, 8), (14, 19)],
        )
        self.assertEqual(spans[0]["text"], "one\ntwo\n")
        self.assertEqual(spans[0]["line_start"], 1)
        self.assertEqual(spans[0]["line_end"], 2)
        self.assertNotIn("three", json.dumps(spans))


if __name__ == "__main__":
    unittest.main()

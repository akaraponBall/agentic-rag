"""Validate local dataset artifacts only; no application, models, or stores loaded."""

import collections
import hashlib
import json
import re
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EXPECTED_CATEGORIES = {
    "direct_lookup": 3,
    "related_source_discovery": 6,
    "qualification_and_limitations": 5,
    "bounded_chain": 3,
    "distractors_and_unsupported_connections": 3,
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def validate():
    data = json.loads((HERE / "dataset.json").read_text(encoding="utf-8"))
    corpus = data["corpus"]
    actual_files = {p.relative_to(ROOT).as_posix() for p in (ROOT / "articles").glob("*.md")}
    require(set(corpus) == actual_files, "Corpus file inventory changed")
    texts = {}
    for file, record in corpus.items():
        path = ROOT / file
        text = path.read_text(encoding="utf-8-sig")
        texts[file] = text
        require(sha256(path.read_bytes()) == record["raw_sha256"], f"Raw hash: {file}")
        require(sha256(text.encode("utf-8")) == record["document_revision"], f"Revision: {file}")
    canonical = json.dumps(corpus, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    require(sha256(canonical.encode("utf-8")) == data["corpus_manifest_sha256"], "Manifest hash")

    evidence = data["evidence"]
    for eid, span in evidence.items():
        text = texts[span["file"]]
        start, end = span["start_char"], span["end_char"]
        require(0 <= start < end <= len(text), f"Span bounds: {eid}")
        require(text[start:end] == span["quote"], f"Quote: {eid}")
        require(text[:start].count("\n") + 1 == span["start_line"], f"Start line: {eid}")
        require(text[:end].count("\n") + 1 == span["end_line"], f"End line: {eid}")
        body_start = text.index("\n---", 4) + len("\n---") if text.startswith("---\n") else 0
        require(start >= body_start, f"Frontmatter used as evidence: {eid}")

    families = {file: file for file in corpus}
    for group in data["equivalent_source_groups"]:
        for file in group["files"]:
            families[file] = group["id"]
    cases = data["cases"]
    require(data["case_count"] == len(cases) == 20, "Case count")
    require([c["id"] for c in cases] == [f"R{i:02}" for i in range(1, 21)], "Case IDs")
    counts = dict(collections.Counter(c["category"] for c in cases))
    require(counts == data["category_counts"] == EXPECTED_CATEGORIES, "Category counts")
    languages = dict(collections.Counter(c["language"] for c in cases))
    require(languages == data["language_counts"], "Language counts")
    old = json.loads((ROOT / "docs/evaluation/main_agent_dataset.json").read_text())
    old_questions = {c["question"] for c in old["cases"]}
    seen_questions = set()
    used_evidence = set()
    for case in cases:
        cid = case["id"]
        question = case["question"]
        require(question not in seen_questions | old_questions, f"Duplicate question: {cid}")
        seen_questions.add(question)
        require(len(case["permitted_seed_information"]["named_source_files"]) <= 1, f"Seed: {cid}")
        required_sources = set(case["required_sources"])
        require(len(required_sources) == len(case["required_sources"]), f"Duplicate source: {cid}")
        contributions = {s["file"] for s in case["source_contributions"]}
        require(required_sources == contributions, f"Contributions: {cid}")
        required_families = {families[f] for f in required_sources}
        facts = case["required_facts"]
        require(bool(facts), f"Missing facts: {cid}")
        require([f["id"] for f in facts] == [f"{cid}-F{i}" for i in range(1, len(facts) + 1)], f"Fact IDs: {cid}")
        fact_sources = set()
        for fact in facts:
            require(bool(fact["evidence_ids"]), f"Unsupported fact: {fact['id']}")
            for eid in fact["evidence_ids"]:
                require(eid in evidence, f"Missing evidence: {eid}")
                fact_sources.add(evidence[eid]["file"])
                used_evidence.add(eid)
        require(fact_sources == required_sources, f"Source fact coverage: {cid}")
        connections = case["required_connections"]
        require([c["id"] for c in connections] == [f"{cid}-C{i}" for i in range(1, len(connections) + 1)], f"Connection IDs: {cid}")
        neighbors = collections.defaultdict(set)
        for connection in connections:
            left, right = connection["source_pair"]
            require(left in required_sources and right in required_sources, f"Endpoint source: {cid}")
            require(families[left] != families[right], f"Duplicate-family hop: {cid}")
            endpoints = connection["endpoint_evidence"]
            require([s["file"] for s in endpoints] == [left, right], f"Endpoint order: {cid}")
            for endpoint in endpoints:
                require(bool(endpoint["evidence_ids"]), f"Unsupported endpoint: {cid}")
                for eid in endpoint["evidence_ids"]:
                    require(evidence[eid]["file"] == endpoint["file"], f"Wrong endpoint evidence: {cid}")
                    used_evidence.add(eid)
            neighbors[left].add(right)
            neighbors[right].add(left)
        category = case["category"]
        if category == "direct_lookup":
            require(len(required_families) == 1 and not connections, f"Control structure: {cid}")
        else:
            require(len(required_families) >= 2 and connections, f"Relationship structure: {cid}")
        if category == "bounded_chain":
            require(len(required_families) == 3 and len(connections) == 2, f"Chain size: {cid}")
            reached, pending = set(), [case["required_sources"][0]]
            while pending:
                source = pending.pop()
                if source not in reached:
                    reached.add(source)
                    pending.extend(neighbors[source] - reached)
            require(reached == required_sources, f"Disconnected chain: {cid}")
        require(case["graph_diagnostics"] == {"status": "not_audited", "edge_presence": None, "extractive_coverage": None}, f"Unexpected graph audit: {cid}")
        require(case["split"] == "review_candidate_unassigned", f"Unexpected split: {cid}")
    require(used_evidence == set(evidence), "Unused evidence inventory entries")
    for path in HERE.glob("*.md"):
        for target in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8")):
            if not target.startswith(("https://", "http://", "#")):
                require((path.parent / target.split("#")[0]).exists(), f"Broken link in {path.name}: {target}")
    checksum_path = HERE / "SHA256SUMS"
    for line in checksum_path.read_text().splitlines():
        expected, file = line.split("  ", 1)
        require(sha256((HERE / file).read_bytes()) == expected, f"Artifact hash: {file}")
    print(f"PASS: {len(cases)} cases; {len(evidence)} exact body spans; {len(corpus)} source hashes/revisions; 3 connected three-source chains; local links and artifact checksums.")
    print("Static checks only. Source entailment, unique contribution, natural-language seed disclosure and difficulty require independent review. No model, retrieval, graph audit or evaluation run.")


if __name__ == "__main__":
    validate()

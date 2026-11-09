"""Prepare coherent source/graph generations before the manifest publication point."""

import asyncio
import json
import posixpath
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from .documents import (
    SCHEMA_VERSION,
    atomic_json,
    canonical,
    digest,
    load_catalog,
    validate_catalog,
)
from .temporal import TemporalAdapter, TemporalModelError, safe_failure
from .temporal_models import (
    DocumentExtraction,
    MatchDecision,
    RelationshipExtraction,
    Span,
    TemporalValue,
    parse_time,
)

POLICY_VERSION = 2


def source_span(evidence_id, evidence_windows, chunk):
    """Resolve a window-local evidence ID without capturing loop state."""
    if not 0 <= evidence_id < len(evidence_windows):
        raise TemporalModelError(
            "invalid_evidence_id",
            diagnostics={
                "evidence_id": evidence_id,
                "evidence_count": len(evidence_windows),
            },
        )
    relative = Span.model_validate(evidence_windows[evidence_id])
    relative.validate_text(chunk["text"])
    return relative.model_copy(
        update={
            "start": relative.start + chunk["char_start"],
            "end": relative.end + chunk["char_start"],
        }
    )


def endpoint_identity(value):
    url = urlsplit(value)
    host = url.hostname or ""
    if ":" in host:
        host = "[" + host + "]"
    if url.port:
        host += ":" + str(url.port)
    return urlunsplit((url.scheme, host, url.path, "", ""))


def graph_identity(settings, records, chunks, dimension):
    return digest(
        canonical(
            {
                "documents": records,
                "chunks": chunks,
                "dimension": dimension,
                "endpoint": endpoint_identity(settings.endpoint),
                "model": settings.model,
                "embedding_endpoint": endpoint_identity(settings.embedding_endpoint),
                "embedding_model": settings.embedding_model,
                "deployment_revision": settings.graph_deployment_revision,
                "format": settings.graph_structured_output,
                "timezone": settings.graph_source_timezone,
                "tokens": settings.graph_llm_max_tokens,
                "context": settings.context_tokens,
                "reasoning_effort": settings.reasoning_effort,
                "graphiti": "0.31.2",
                "schema": SCHEMA_VERSION,
                "policy": POLICY_VERSION,
                "namespace": settings.graph_namespace,
                "implementation": {
                    filename: digest(Path(__file__).with_name(filename).read_text())
                    for filename in (
                        "temporal.py",
                        "temporal_models.py",
                        "temporal_ingestion.py",
                        "documents.py",
                    )
                },
            }
        )
    )


def grounded_time(value, zone, evidence=()):
    if value:
        try:
            parsed = parse_time(value, zone, evidence=evidence)
            # A well-formed model date is not by itself temporal evidence.
            # Recognize literal ISO and explicit English/Thai calendar forms;
            # unsupported normalization and relative dates remain unknown.
            if evidence:
                from .temporal_models import explicit_date_candidates

                supported = [
                    parse_time(candidate, zone)
                    for span in evidence
                    for candidate in explicit_date_candidates(span.quote)
                ]
                if not any(
                    x.lower == parsed.lower and x.upper == parsed.upper
                    for x in supported
                ):
                    return TemporalValue(timezone=zone).model_dump(mode="json")
            return parsed.model_dump(mode="json")
        except (ValueError, OverflowError):
            pass
    return TemporalValue(timezone=zone).model_dump(mode="json")


def document_windows(text):
    """Evidence selectors only: extraction always receives the entire document."""
    spans = []
    if len(text) <= 16000:
        spans.append({"start": 0, "end": len(text), "quote": text})
    offset = 0
    for line in text.splitlines(keepends=True):
        for start in range(0, len(line), 2000):
            quote = line[start : start + 2000]
            if quote.strip():
                spans.append(
                    {
                        "start": offset + start,
                        "end": offset + start + len(quote),
                        "quote": quote,
                    }
                )
        offset += len(line)
    return spans


def candidate_pairs(documents, limit=12):
    """Inverted index shortlist; no publication-date exclusion or all-pairs LLM pass."""
    from collections import defaultdict

    postings = defaultdict(set)
    terms = {}
    for doc in documents:
        labels = doc["topics"] + doc["entities"]
        tokens = set(
            re.findall(
                r"[\w-]+",
                " ".join(labels + [doc["title"], doc["description"]]).casefold(),
            )
        )
        tokens |= {x.casefold() for x in labels}
        terms[doc["document_id"]] = tokens
        for token in tokens:
            postings[token].add(doc["document_id"])
    bounded_postings = {token: sorted(ids)[:200] for token, ids in postings.items()}
    pairs = set()
    truncated = any(len(ids) > 200 for ids in postings.values())
    for doc in documents:
        identifier = doc["document_id"]
        scores: dict[str, float] = defaultdict(float)
        for token in terms[identifier]:
            # Extremely common tags do not produce a quadratic candidate scan.
            neighbors = bounded_postings[token]
            for neighbor in neighbors:
                if neighbor != identifier:
                    scores[neighbor] += 1 / len(postings[token])
        ranked = sorted(scores, key=lambda x: (-scores[x], x))
        truncated |= len(ranked) > limit
        pairs.update(tuple(sorted((identifier, other))) for other in ranked[:limit])
    return sorted(pairs), truncated


async def build_relationships(adapter, catalog, windows):
    ready = [d for d in catalog["documents"] if d["extraction_status"] == "ready"]
    docs = {d["document_id"]: d for d in ready}
    pairs, truncated = candidate_pairs(ready)
    catalog["relationship_coverage"] = {
        "candidate_pairs": len(pairs),
        "evaluated_pairs": 0,
        "context_exceeded_pairs": 0,
        "non_exhaustive": True,
        "candidate_limit_reached": truncated,
    }
    catalog["relationships"] = []
    if truncated:
        catalog["warnings"].append(
            "Relationship candidate budget reached; some document connections remain unexplored."
        )
    for left_id, right_id in pairs:
        catalog["build_stage"] = "relationship_matching"
        left, right = docs[left_id], docs[right_id]
        data = {
            side: {
                "document_id": doc["document_id"],
                "title": doc["title"],
                "description": doc["description"],
                "published_time": doc["published_time"],
                "evidence_windows": [
                    {"evidence_id": i, "quote": span["quote"]}
                    for i, span in enumerate(windows[doc["document_id"]])
                ],
            }
            for side, doc in (("left", left), ("right", right))
        }
        pending = []
        evaluated = False
        for attempt in range(2):
            try:
                extracted = await adapter.extract(
                    RelationshipExtraction,
                    "Identify supported DOCUMENT-to-DOCUMENT relationships. Return no relationships when unsupported. "
                    "Choose APP_RELATED_SUBJECT for substantive shared subject, APP_SAME_INCIDENT for the same specific incident, "
                    "APP_ELABORATES for added explanation, APP_UPDATES for actual reported developments, "
                    "APP_CORRECTS for explicit correction, APP_CONTRADICTS for incompatible claims about the same matter. "
                    "source is left or right: source elaborates/updates/corrects target. "
                    "Publication order alone proves none of these semantic relationships. Shared location alone does not establish incident identity. "
                    "Explain the connection and select supporting evidence_windows IDs in BOTH documents. "
                    "Mark ambiguous connections uncertain. Do not conflate distinct incidents or scopes."
                    " Copy left_evidence_id/right_evidence_id from the explicit evidence_id fields on the respective side. "
                    "Never return start/end character offsets as evidence IDs. "
                    + (
                        "Your previous response used a nonexistent evidence ID. Recheck BOTH lists and return only supported relationships, or an empty list."
                        if attempt
                        else ""
                    ),
                    data,
                )
                pending = []
                for relation in extracted.relationships:
                    evidence = []
                    for doc, evidence_id in (
                        (left, relation.left_evidence_id),
                        (right, relation.right_evidence_id),
                    ):
                        try:
                            span = source_span(
                                evidence_id,
                                windows[doc["document_id"]],
                                {"text": doc["text"], "char_start": 0},
                            )
                        except TemporalModelError as error:
                            error.diagnostics.update(
                                {
                                    "document_id": doc["document_id"],
                                    "left_document_id": left_id,
                                    "right_document_id": right_id,
                                    "attempt": attempt + 1,
                                }
                            )
                            raise
                        evidence.append(
                            {"document_id": doc["document_id"], **span.model_dump()}
                        )
                    pending.append((relation, evidence))
                evaluated = True
                break
            except TemporalModelError as error:
                if error.code == "context_budget":
                    catalog["relationship_coverage"]["context_exceeded_pairs"] += 1
                    pending = []
                    break
                if error.code != "invalid_evidence_id" or attempt:
                    raise
        catalog["relationship_coverage"]["evaluated_pairs"] += int(evaluated)
        for relation, evidence in pending:
            source, target = (
                (left, right) if relation.source == "left" else (right, left)
            )
            catalog["relationships"].append(
                {
                    "kind": relation.kind,
                    "source_document": source["document_id"],
                    "target_document": target["document_id"],
                    "explanation": relation.explanation,
                    "certainty": relation.certainty,
                    "evidence": evidence,
                    "generation_id": catalog["generation_id"],
                    "document_revision": source["document_revision"],
                }
            )
    if catalog["relationship_coverage"]["context_exceeded_pairs"]:
        catalog["warnings"].append(
            "Some relationship comparisons exceeded context; their complete sources were not truncated."
        )


async def build_catalog(adapter, catalog, settings):
    """Understand complete documents, then reconcile events and document links."""
    mentions: list[dict[str, Any]] = []
    windows = {}
    for doc in catalog["documents"]:
        catalog["build_stage"] = "metadata_extraction"
        zone = doc["sidecar"].get("timezone") or settings.graph_source_timezone
        evidence_windows = document_windows(doc["text"])
        windows[doc["document_id"]] = evidence_windows
        data = {
            "document_text": doc["text"],
            "sidecar": doc["sidecar"],
            "evidence_windows": [
                {"evidence_id": i, "quote": span["quote"]}
                for i, span in enumerate(evidence_windows)
            ],
        }
        instruction = (
            "Read this COMPLETE document and create a distinctive index card: title, description, topics, entities, document_kind. "
            "Extract explicitly supported publication metadata and bounded incident/development mentions. "
            "Copy evidence_id fields from the provided evidence_windows, never start/end character offsets. "
            f"Every evidence ID must be between 0 and {len(evidence_windows) - 1} inclusive. "
            "Use null for publication_evidence_id when unsupported and omit unsupported mentions. "
            "For each mention, evidence_id describes the incident; evidence_ids can add separate supporting headers/dates. "
            "Do not turn broad topics into incidents. Retain release branch, jurisdiction, and location scope. "
            "incident_date identifies the incident; observation_date describes a development. "
            "Only extract valid_from/valid_until for explicitly established world-state intervals, never proposals. "
            "Use ISO dates only if supported, otherwise null or empty. A retrospective publication is not a new incident. "
            "Publication evidence must be a publication header, never a sidecar or event date."
        )
        cache_key = graph_identity(
            settings, [{k: doc[k] for k in ("source", "text", "sidecar")}], [], 0
        )
        cache_path = settings.state / "document_cache" / (cache_key + ".json")
        try:
            for attempt in range(2):
                catalog["build_stage"] = "metadata_extraction"
                if attempt == 0 and cache_path.exists():
                    extracted = DocumentExtraction.model_validate_json(
                        cache_path.read_text(encoding="utf-8")
                    )
                else:
                    repair = (
                        " Your previous extraction selected a nonexistent evidence ID. "
                        "Recheck publication_evidence_id, every mention evidence_id, and every additional evidence_ids entry. "
                        "Return only IDs explicitly listed in evidence_windows; do not copy character offsets."
                        if attempt
                        else ""
                    )
                    extracted = await adapter.extract(
                        DocumentExtraction, instruction + repair, data
                    )
                catalog["build_stage"] = "metadata_provenance"
                # Validate the complete response before changing document metadata,
                # appending mentions or caching anything from this attempt.
                selectors = [
                    ("publication_evidence_id", extracted.publication_evidence_id)
                ]
                for mention in extracted.mentions:
                    selectors.append(("mention_evidence_id", mention.evidence_id))
                    selectors.extend(
                        ("mention_additional_evidence_id", value)
                        for value in mention.evidence_ids
                    )
                try:
                    for field, evidence_id in selectors:
                        if evidence_id is not None:
                            source_span(
                                evidence_id,
                                evidence_windows,
                                {"text": doc["text"], "char_start": 0},
                            )
                    break
                except TemporalModelError as error:
                    error.diagnostics.update(
                        {
                            "document_id": doc["document_id"],
                            "evidence_field": field,
                            "attempt": attempt + 1,
                        }
                    )
                    if error.code != "invalid_evidence_id" or attempt:
                        raise
        except TemporalModelError as error:
            if error.code != "context_budget":
                raise
            doc["extraction_status"] = "context_exceeded"
            catalog["warnings"].append(
                "Document "
                + doc["document_id"]
                + " exceeds the complete-document extraction context; Qdrant remains available."
            )
            continue
        catalog["build_stage"] = "metadata_provenance"
        whole = {"text": doc["text"], "char_start": 0}
        if extracted.publication_evidence_id is not None:
            span = source_span(
                extracted.publication_evidence_id, evidence_windows, whole
            )
            if doc["published_time"]["origin"] != "sidecar":
                doc["published_time"] = grounded_time(
                    extracted.published_time, zone, [span]
                )
                doc["metadata_evidence"]["published_time"] = [span.model_dump()]
        doc.update(
            title=doc["title"] or extracted.title,
            description=extracted.description,
            topics=extracted.topics,
            entities=extracted.entities,
            extraction_status="ready",
        )
        if doc["document_kind"] == "other":
            doc["document_kind"] = extracted.document_kind
        for mention in extracted.mentions:
            span = source_span(mention.evidence_id, evidence_windows, whole)
            supports = [
                source_span(i, evidence_windows, whole)
                for i in dict.fromkeys([mention.evidence_id, *mention.evidence_ids])
            ]
            supporting = [
                c
                for c in catalog["chunks"]
                if c["source"] == doc["source"]
                and any(
                    c["char_start"] < support.end and c["char_end"] > support.start
                    for support in supports
                )
            ]
            if not supporting:
                raise ValueError("Document mention has no retrieval evidence")
            mentions.append(
                {
                    **mention.model_dump(),
                    "evidence": span.model_dump(),
                    "evidences": [support.model_dump() for support in supports],
                    "mention_id": catalog["generation_id"] + ":" + uuid.uuid4().hex,
                    "document_id": doc["document_id"],
                    "document_revision": doc["document_revision"],
                    "chunk_id": next(
                        c["chunk_id"]
                        for c in supporting
                        if c["char_start"] < span.end and c["char_end"] > span.start
                    ),
                    "support_chunk_ids": [c["chunk_id"] for c in supporting],
                    "source": doc["source"],
                    "event_time": grounded_time(mention.incident_date, zone, supports),
                    "valid_start": grounded_time(mention.valid_from, zone, supports),
                    "valid_end": grounded_time(mention.valid_until, zone, supports),
                    "observation_time": grounded_time(
                        mention.observation_date,
                        zone,
                        supports,
                    ),
                }
            )
        atomic_json(cache_path, extracted.model_dump(mode="json"))
    # Deterministic corpus-wide reconciliation, independent of filename ingestion
    # order. Graphiti Entity merges never authorize membership.
    representatives = {}
    catalog["build_stage"] = "event_matching"
    publication = {
        d["document_id"]: d["published_time"]["upper"] for d in catalog["documents"]
    }
    for mention in sorted(
        mentions,
        key=lambda m: (
            m["incident_date"],
            publication[m["document_id"]] is None,
            publication[m["document_id"]] or "",
            m["source"],
            m["evidence"]["start"],
        ),
    ):
        candidates = list(representatives.items())[:20]
        if len(representatives) > 20:
            catalog["warnings"].append(
                "Event candidate budget exhausted; some relationships remain unresolved."
            )
        accepted = None
        membership_support = [mention["document_id"]]
        for event_id, other in candidates:
            # Hard scope boundaries protect against accidental semantic merging.
            if (
                mention["scope"]
                and other["scope"]
                and mention["scope"].casefold() != other["scope"].casefold()
            ):
                continue
            left, right = (
                TemporalValue.model_validate(mention["event_time"]),
                TemporalValue.model_validate(other["event_time"]),
            )
            if (
                left.lower is not None
                and right.lower is not None
                and left.upper is not None
                and right.upper is not None
                and (left.upper <= right.lower or right.upper <= left.lower)
                and left.lower != right.lower
            ):
                continue
            # Send validated source support once, without nested temporal evidence copies.
            keys = (
                "mention_id",
                "document_id",
                "description",
                "kind",
                "location",
                "subject",
                "scope",
                "incident_date",
                "observation_date",
                "evidence",
                "evidences",
            )
            try:
                decision = await adapter.extract(
                    MatchDecision,
                    "Decide whether these source mentions describe the same specific incident or release. "
                    "A shared city, agency, topic, or publication date is insufficient. "
                    "Require positive identity evidence; otherwise uncertain. Return the supplied mention IDs verbatim to reference their validated source spans. "
                    "Retain scope and distinguish repeated incidents. Do not infer updates/corrections from sequence.",
                    {
                        side: {
                            k: value[k]
                            for k in keys
                            if k in value
                            and (k != "evidence" or "evidences" not in value)
                        }
                        for side, value in (("left", mention), ("right", other))
                    },
                )
            except TemporalModelError as error:
                if error.code != "context_budget":
                    raise
                catalog["event_matching_context_exceeded"] = (
                    catalog.get("event_matching_context_exceeded", 0) + 1
                )
                decision = MatchDecision(
                    decision="uncertain",
                    left_mention_id=mention["mention_id"],
                    right_mention_id=other["mention_id"],
                    explanation="Comparison exceeds context; identity unresolved",
                )
            if (
                decision.left_mention_id != mention["mention_id"]
                or decision.right_mention_id != other["mention_id"]
            ):
                raise ValueError("Event match invented source mention IDs")
            if decision.decision == "same_event":
                accepted = event_id
                membership_support.append(other["document_id"])
                break
            if (
                decision.decision == "uncertain"
                and len(catalog.setdefault("uncertain_links", [])) < 20
            ):
                catalog["uncertain_links"].append(
                    {
                        "mention_id": mention["mention_id"],
                        "candidate_event_id": event_id,
                        "support_documents": [
                            mention["document_id"],
                            other["document_id"],
                        ],
                    }
                )
        if accepted is None:
            accepted = catalog["generation_id"] + ":" + uuid.uuid4().hex
            representatives[accepted] = mention
            catalog["events"][accepted] = {"event_id": accepted}
        mention["event_id"] = accepted
        mention["membership_support"] = membership_support
        catalog["mentions"].append(mention)
    if catalog.get("event_matching_context_exceeded"):
        catalog["warnings"].append(
            "Some incident identity comparisons exceeded context; those memberships remain unresolved."
        )
    for doc in catalog["documents"]:
        doc["events"] = [
            m for m in catalog["mentions"] if m["document_id"] == doc["document_id"]
        ]
    await build_relationships(adapter, catalog, windows)
    for doc in catalog["documents"]:
        if doc["extraction_status"] != "ready":
            continue
        catalog["build_stage"] = "document_registration"
        published = TemporalValue.model_validate(doc["published_time"])
        reference = published.lower or datetime.now(UTC)
        episode = await adapter.add_episode(doc, reference, [], doc["source"])
        catalog["episodes"][episode] = {
            "generation_id": catalog["generation_id"],
            "document_id": doc["document_id"],
            "document_revision": doc["document_revision"],
            "chunk_ids": doc["final_chunks"],
            "text_hash": digest(doc["text"]),
            "synthetic_reference": published.lower is None,
            "reference_time": reference.isoformat(),
        }
        for chunk_id in doc["final_chunks"]:
            catalog["chunk_episodes"][chunk_id] = [episode]
    catalog["status"] = "ready"
    # A deliberately narrow explicit source-reference syntax. Sequence is never
    # promoted to a correction/update. Other prose remains original evidence.
    by_source = {d["source"]: d for d in catalog["documents"]}
    for doc in catalog["documents"]:
        for match in re.finditer(
            r"(?im)^(Updates|Corrects|Summarizes):\s*\[[^\]\n]+\]\(([^)\n]+)\)[^\n]*",
            doc["text"],
        ):
            target = posixpath.normpath(
                posixpath.join(posixpath.dirname(doc["source"]), match[2])
            )
            if target in by_source and target != doc["source"]:
                catalog.setdefault("relationships", []).append(
                    {
                        "kind": "APP_" + match[1].upper(),
                        "source_document": doc["document_id"],
                        "target_document": by_source[target]["document_id"],
                        "evidence": [
                            {
                                "document_id": doc["document_id"],
                                **Span(
                                    start=match.start(), end=match.end(), quote=match[0]
                                ).model_dump(),
                            }
                        ],
                        "explanation": "Explicit source reference: " + match[1],
                        "certainty": "accepted",
                        "generation_id": catalog["generation_id"],
                        "document_revision": doc["document_revision"],
                    }
                )
    catalog["build_stage"] = "verification"
    validate_catalog(catalog, catalog["chunks"])
    await adapter.publish_records(catalog)
    await adapter.verify_catalog(catalog)
    await adapter.health()
    catalog.pop("build_stage", None)


async def prepare_generation(store, manifest, previous, records, workspace):
    s = store.settings
    chunks = store.collection_chunks(manifest["collection"])
    # Qdrant may be reused for a graph-only change. Its actual final IDs are the
    # source of truth, including adaptive embedding splits.
    for doc in records:
        doc["final_chunks"] = [
            c["chunk_id"] for c in chunks if c["source"] == doc["source"]
        ]
    dimension = (
        store.qdrant.get_collection(manifest["collection"])
        .config.params.vectors["dense"]
        .size
    )
    identity = graph_identity(s, records, chunks, dimension)
    factory = store.temporal_factory or TemporalAdapter
    old = (previous or {}).get("temporal", {})
    adapter = None
    if old.get("status") == "ready" and old.get("graph_fingerprint") == identity:
        try:
            catalog = load_catalog(s.state, old, chunks)
            adapter = factory(
                s, old["graph_name"], workspace, catalog["generation_id"], dimension
            )
            async with asyncio.timeout(s.graph_query_timeout):
                await adapter.open()
                health = await adapter.health()
                await adapter.verify_catalog(catalog)
                if health["episodes"] != len(catalog["episodes"]):
                    raise ValueError("Graph readiness episode count mismatch")
            return old | {"mode": s.temporal_mode}, catalog, adapter, True
        except Exception:  # noqa: BLE001 -- Any provider/reuse failure must close clients before rebuilding.
            if adapter:
                await adapter.close()
            adapter = None
    generation = uuid.uuid4().hex
    name = f"{s.graph_namespace}_{workspace.replace('-', '')}_{generation}"
    directory = s.state / "generations" / generation
    journal = {
        "workspace": workspace,
        "generation_id": generation,
        "graph_name": name,
        "status": "building",
    }
    atomic_json(directory / "journal.json", journal)
    catalog: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generation_id": generation,
        "workspace": workspace,
        "status": "unavailable",
        "documents": records,
        "chunks": chunks,
        "episodes": {},
        "chunk_episodes": {},
        "events": {},
        "mentions": [],
        "warnings": [],
    }
    # Preserve a clean immutable fallback before any model output is applied.
    fallback = json.loads(canonical(catalog))
    validate_catalog(catalog, chunks)
    try:
        adapter = factory(s, name, workspace, generation, dimension)
        async with asyncio.timeout(s.graph_build_timeout):
            await adapter.open()
            await adapter.initialize()
            await build_catalog(adapter, catalog, s)
    except BaseException as error:
        if adapter:
            await adapter.close()
        adapter = None
        atomic_json(
            directory / "journal.json",
            journal
            | {
                "status": "failed",
                "error_type": type(error).__name__,
                "error_code": getattr(error, "code", None),
                "model_diagnostics": error.diagnostics
                if isinstance(error, TemporalModelError)
                else {},
                "stage": catalog.get("build_stage", "connection_or_initialization"),
            },
        )
        if not isinstance(error, Exception) or s.temporal_mode == "required":
            if isinstance(error, Exception):
                raise RuntimeError(
                    f"{safe_failure(error)} Build stage: "
                    f"{catalog.get('build_stage', 'connection_or_initialization')}. "
                    f"Inspect generations/{generation}/journal.json in RAG_STATE_DIR."
                ) from None
            raise
        store.logger.warning(
            safe_failure(error),
            extra={
                "event": "temporal_build_failed",
                "data": {"error_type": type(error).__name__},
            },
        )
        catalog = fallback
    path = directory / "sources.json"
    atomic_json(path, catalog)
    status = catalog["status"]
    temporal = {
        "mode": s.temporal_mode,
        "status": status,
        "generation_id": generation,
        "graph_name": name if status == "ready" else None,
        "group_id": name if status == "ready" else None,
        "graph_fingerprint": identity if status == "ready" else None,
        "catalog_path": path.relative_to(s.state).as_posix(),
        "catalog_sha256": digest(path.read_text(encoding="utf-8")),
        "episodes": len(catalog["episodes"]),
        "schema_version": SCHEMA_VERSION,
        "retrieval_policy_version": POLICY_VERSION,
    }
    atomic_json(directory / "journal.json", journal | {"status": status})
    return temporal, catalog, adapter, False

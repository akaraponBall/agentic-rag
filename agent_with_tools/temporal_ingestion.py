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
    MatchDecision,
    Span,
    TemporalValue,
    WindowExtraction,
    parse_time,
)

POLICY_VERSION = 1


def source_span(evidence_id, evidence_windows, chunk):
    """Resolve a window-local evidence ID without capturing loop state."""
    if not 0 <= evidence_id < len(evidence_windows):
        raise ValueError("Extraction invented an evidence span ID")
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


async def build_catalog(adapter, catalog, settings):
    """One pass over final chunks, followed by corpus-wide event reconciliation."""
    docs = {d["source"]: d for d in catalog["documents"]}
    mentions = []
    for chunk in catalog["chunks"]:
        catalog["build_stage"] = "metadata_extraction"
        doc = docs[chunk["source"]]
        evidence_windows = [
            {"start": 0, "end": len(chunk["text"]), "quote": chunk["text"]}
        ]
        offset = 0
        for line in chunk["text"].splitlines(keepends=True):
            if line.strip():
                evidence_windows.append(
                    {"start": offset, "end": offset + len(line), "quote": line}
                )
            offset += len(line)
        extracted = await adapter.extract(
            WindowExtraction,
            "Extract explicitly supported publication metadata and bounded incident/development mentions. "
            "Select exact supporting span indices from evidence_windows; do not generate offsets or quotes. "
            "Do not turn broad topics into incidents. Retain release branch, jurisdiction, and location scope. "
            "incident_date is the identity date of the incident; observation_date is the described development date. "
            "Only extract valid_from/valid_until for explicitly established world-state intervals; proposed actions are not completed states. "
            "Use ISO dates only if established; use empty strings or null for unknown values. "
            "A retrospective publication date is not the event date.",
            {
                "window_text": chunk["text"],
                "sidecar": doc["sidecar"],
                "evidence_windows": evidence_windows,
                "evidence_instruction": "Return the zero-based index of a supporting evidence_windows span as evidence_id. Publication evidence must be a publication header in window_text, never a sidecar date or an event date. Use null when absent.",
            },
        )
        catalog["build_stage"] = "metadata_provenance"

        if extracted.publication_evidence_id is not None:
            span = source_span(
                extracted.publication_evidence_id, evidence_windows, chunk
            )
            span.validate_text(doc["text"])
            if doc["published_time"]["origin"] != "sidecar":
                date = grounded_time(
                    extracted.published_time, settings.graph_source_timezone, [span]
                )
                prior = doc["published_time"]
                if (
                    prior["precision"] == "unknown"
                    or prior["original"] == date["original"]
                ):
                    doc["published_time"] = date
                    doc["metadata_evidence"]["published_time"] = [span.model_dump()]
                else:
                    # Conflicting publication headers remain unknown.
                    doc["published_time"] = TemporalValue().model_dump(mode="json")
        for mention in extracted.mentions:
            span = source_span(mention.evidence_id, evidence_windows, chunk)
            span.validate_text(doc["text"])
            if any(
                m["document_id"] == doc["document_id"]
                and m["evidence"] == span.model_dump()
                for m in mentions
            ):
                continue
            mentions.append(
                {
                    **mention.model_dump(),
                    "evidence": span.model_dump(),
                    "mention_id": catalog["generation_id"] + ":" + uuid.uuid4().hex,
                    "document_id": doc["document_id"],
                    "document_revision": doc["document_revision"],
                    "chunk_id": chunk["chunk_id"],
                    "source": doc["source"],
                    "event_time": grounded_time(
                        mention.incident_date, settings.graph_source_timezone, [span]
                    ),
                    "valid_start": grounded_time(
                        mention.valid_from, settings.graph_source_timezone, [span]
                    ),
                    "valid_end": grounded_time(
                        mention.valid_until, settings.graph_source_timezone, [span]
                    ),
                    "observation_time": grounded_time(
                        mention.observation_date, settings.graph_source_timezone, [span]
                    ),
                }
            )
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
            decision = await adapter.extract(
                MatchDecision,
                "Decide whether these source mentions describe the same specific incident or release. "
                "A shared city, agency, topic, or publication date is insufficient. "
                "Require positive identity evidence; otherwise uncertain. Return the supplied mention IDs verbatim to reference their validated source spans. "
                "Retain scope and distinguish repeated incidents. Do not infer updates/corrections from sequence.",
                {"left": mention, "right": other},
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
    previous = {}
    for chunk in catalog["chunks"]:
        catalog["build_stage"] = "episode_ingestion"
        doc = docs[chunk["source"]]
        memberships = [
            m["event_id"]
            for m in catalog["mentions"]
            if m["chunk_id"] == chunk["chunk_id"]
        ]
        prior = list(
            dict.fromkeys(e for event in memberships for e in previous.get(event, []))
        )[-4:]
        published = TemporalValue.model_validate(doc["published_time"])
        reference = published.lower or datetime.now(UTC)
        episode = await adapter.add_episode(
            chunk,
            reference,
            prior,
            canonical(
                {
                    "source": doc["source"],
                    "published_time": doc["published_time"],
                    "title": doc["title"],
                }
            ),
        )
        if episode in catalog["episodes"]:
            raise ValueError("Graph reused an episode ID within fresh generation")
        catalog["episodes"][episode] = {
            "generation_id": catalog["generation_id"],
            "document_id": doc["document_id"],
            "document_revision": doc["document_revision"],
            "chunk_id": chunk["chunk_id"],
            "text_hash": digest(chunk["text"]),
            "char_start": chunk["char_start"],
            "char_end": chunk["char_end"],
            "synthetic_reference": published.lower is None,
            "reference_time": reference.isoformat(),
        }
        catalog["chunk_episodes"][chunk["chunk_id"]] = [episode]
        for event in memberships:
            previous.setdefault(event, []).append(episode)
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
                        "evidence": Span(
                            start=match.start(), end=match.end(), quote=match[0]
                        ).model_dump(),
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

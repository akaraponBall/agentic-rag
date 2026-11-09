"""Immutable source snapshots, strict sidecars, and final-chunk integrity."""

import hashlib
import json
import os
import uuid
from pathlib import Path

from .temporal_models import Sidecar, TemporalValue, parse_time

SCHEMA_VERSION = 2


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as stream:
        stream.write(canonical(value))
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)
    descriptor = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def workspace_id(state):
    path = state / "workspace.json"
    if not path.exists():
        atomic_json(path, {"id": str(uuid.uuid4()), "state_root": str(state.resolve())})
    record = json.loads(path.read_text())
    uuid.UUID(record["id"])
    if record["state_root"] != str(state.resolve()):
        raise ValueError(
            "Copied temporal state requires a new workspace identity; see temporal recovery guide"
        )
    return record["id"]


def source_records(settings, documents, workspace):
    records = []
    for source, text in documents:
        path = settings.articles / (source + ".meta.json")
        metadata = (
            Sidecar.model_validate_json(path.read_text(encoding="utf-8"))
            if path.exists()
            else Sidecar()
        )
        zone = metadata.timezone or settings.graph_source_timezone
        # Validate even a sidecar with a timezone but no dates.
        from zoneinfo import ZoneInfo

        ZoneInfo(zone)
        dates = {}
        for field in ("published_time", "updated_time"):
            value = getattr(metadata, field)
            dates[field] = (
                parse_time(value, zone, "sidecar")
                if value
                else TemporalValue(timezone=zone)
            ).model_dump(mode="json")
        published_lower = TemporalValue.model_validate(dates["published_time"]).lower
        updated_upper = TemporalValue.model_validate(dates["updated_time"]).upper
        if (
            published_lower is not None
            and updated_upper is not None
            and updated_upper < published_lower
        ):
            raise ValueError(f"Sidecar update precedes publication: {source}")
        records.append(
            {
                "document_id": str(uuid.uuid5(uuid.UUID(workspace), source)),
                "document_revision": digest(text),
                "source": source,
                "text": text,
                "sidecar": metadata.model_dump(mode="json"),
                "title": metadata.title,
                "source_url": metadata.source_url,
                "document_kind": metadata.document_kind,
                "metadata_origin": "sidecar" if path.exists() else "unknown",
                "metadata_evidence": {},
                "final_chunks": [],
                "description": "",
                "topics": [],
                "entities": [],
                "extraction_status": "unprocessed",
                **dates,
            }
        )
    return records


def validate_catalog(catalog, chunks):
    if catalog.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("Unsupported temporal catalog schema")
    expected = {c["chunk_id"]: c for c in chunks}
    seen = set()
    documents = {d["document_id"]: d for d in catalog["documents"]}
    for doc in documents.values():
        if digest(doc["text"]) != doc["document_revision"]:
            raise ValueError("Source snapshot revision mismatch")
        for chunk_id in doc["final_chunks"]:
            chunk = expected.get(chunk_id)
            if (
                chunk is None
                or chunk["source"] != doc["source"]
                or chunk.get("document_id") != doc["document_id"]
                or chunk.get("document_revision") != doc["document_revision"]
                or chunk["text"] != doc["text"][chunk["char_start"] : chunk["char_end"]]
            ):
                raise ValueError("Final chunk does not match source snapshot")
            for key, offset in (("line_start", "char_start"), ("line_end", "char_end")):
                if chunk[key] != doc["text"].count("\n", 0, chunk[offset]) + 1:
                    raise ValueError("Final chunk line mismatch")
            seen.add(chunk_id)
    if seen != set(expected):
        raise ValueError("Incomplete final chunk catalog")
    if catalog.get("status") == "ready":
        ready = {
            d["document_id"]: d
            for d in documents.values()
            if d["extraction_status"] == "ready"
        }
        if {s["document_id"] for s in catalog["episodes"].values()} != set(
            ready
        ) or len(catalog["episodes"]) != len(ready):
            raise ValueError("Incomplete document graph coverage")
        expected_chunks = {c for d in ready.values() for c in d["final_chunks"]}
        if set(catalog["chunk_episodes"]) != expected_chunks:
            raise ValueError("Incomplete document reverse mapping")
        for episode, support in catalog["episodes"].items():
            doc = ready[support["document_id"]]
            if (
                support["generation_id"] != catalog["generation_id"]
                or support["document_revision"] != doc["document_revision"]
                or support["text_hash"] != digest(doc["text"])
                or support["chunk_ids"] != doc["final_chunks"]
                or any(
                    catalog["chunk_episodes"].get(c) != [episode]
                    for c in doc["final_chunks"]
                )
            ):
                raise ValueError("Invalid document graph provenance")
        from .temporal_models import RELATION_KINDS, Span

        for relation in catalog.get("relationships", []):
            source = documents.get(relation["source_document"])
            target = documents.get(relation["target_document"])
            if (
                source is None
                or target is None
                or source == target
                or relation["kind"] not in RELATION_KINDS
                or relation["certainty"] not in {"accepted", "uncertain"}
                or relation["generation_id"] != catalog["generation_id"]
                or relation["document_revision"] != source["document_revision"]
                or not relation["evidence"]
            ):
                raise ValueError("Invalid document relationship")
            for evidence in relation["evidence"]:
                if evidence["document_id"] not in {
                    source["document_id"],
                    target["document_id"],
                }:
                    raise ValueError(
                        "Relationship evidence belongs to another document"
                    )
                Span.model_validate(
                    {k: evidence[k] for k in ("start", "end", "quote")}
                ).validate_text(documents[evidence["document_id"]]["text"])
        for mention in catalog["mentions"]:
            from .temporal_models import Span

            supports = mention.get("evidences", [mention["evidence"]])
            for support in supports:
                Span.model_validate(support).validate_text(
                    documents[mention["document_id"]]["text"]
                )
            if mention["evidence"] not in supports:
                raise ValueError("Missing primary event support")
            if (
                mention["event_id"] not in catalog["events"]
                or mention["chunk_id"] not in expected
            ):
                raise ValueError("Dangling event membership")
            for chunk_id in mention.get("support_chunk_ids", [mention["chunk_id"]]):
                window = expected[chunk_id]
                if window["source"] != documents[mention["document_id"]][
                    "source"
                ] or not any(
                    window["char_start"] < support["end"]
                    and window["char_end"] > support["start"]
                    for support in supports
                ):
                    raise ValueError("Event mention has invalid supporting chunks")


def load_catalog(state, temporal, chunks):
    path = (state / temporal["catalog_path"]).resolve()
    if not path.is_relative_to(state.resolve()):
        raise ValueError("Temporal catalog path escapes state root")
    content = path.read_text(encoding="utf-8")
    if digest(content) != temporal["catalog_sha256"]:
        raise ValueError("Temporal catalog checksum mismatch")
    catalog = json.loads(content)
    validate_catalog(catalog, chunks)
    return catalog

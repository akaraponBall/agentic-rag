"""Immutable source snapshots, strict sidecars, and final-chunk integrity."""

import hashlib
import json
import os
import uuid
from pathlib import Path

from .temporal_models import Sidecar, TemporalValue, parse_time

SCHEMA_VERSION = 1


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
        if set(catalog["chunk_episodes"]) != seen or any(
            not e for e in catalog["chunk_episodes"].values()
        ):
            raise ValueError("Incomplete episode coverage")
        for chunk_id, episodes in catalog["chunk_episodes"].items():
            if any(
                e not in catalog["episodes"]
                or catalog["episodes"][e]["chunk_id"] != chunk_id
                for e in episodes
            ):
                raise ValueError("Dangling reverse episode mapping")
        for episode, support in catalog["episodes"].items():
            chunk = expected.get(support["chunk_id"])
            if (
                chunk is None
                or support["generation_id"] != catalog["generation_id"]
                or digest(chunk["text"]) != support["text_hash"]
            ):
                raise ValueError("Invalid episode provenance")
            doc = documents[support["document_id"]]
            if (
                support["document_revision"] != doc["document_revision"]
                or episode not in catalog["chunk_episodes"][chunk["chunk_id"]]
            ):
                raise ValueError("Invalid episode revision or reverse mapping")
        for mention in catalog["mentions"]:
            from .temporal_models import Span

            Span.model_validate(mention["evidence"]).validate_text(
                documents[mention["document_id"]]["text"]
            )
            if (
                mention["event_id"] not in catalog["events"]
                or mention["chunk_id"] not in expected
            ):
                raise ValueError("Dangling event membership")
            window = expected[mention["chunk_id"]]
            if (
                not window["char_start"]
                <= mention["evidence"]["start"]
                < mention["evidence"]["end"]
                <= window["char_end"]
            ):
                raise ValueError("Event mention lies outside its supporting chunk")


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

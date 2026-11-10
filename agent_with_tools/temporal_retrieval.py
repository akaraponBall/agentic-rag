"""Bounded event expansion and conservative, source-first historical retrieval."""

import asyncio
import base64
import json
import time

from .documents import canonical, digest, load_catalog
from .temporal import TemporalIntegrityError, safe_failure
from .temporal_models import TemporalValue, parse_time


def query_filters(
    settings, event_start=None, event_end=None, valid_at=None, known_by=None
):
    """Parse date bounds, accepting common model spellings for an unused bound."""
    zone = settings.graph_source_timezone
    result = {}
    for key, value in (
        ("event_start", event_start),
        ("event_end", event_end),
        ("valid_at", valid_at),
        ("known_by", known_by),
    ):
        if value is not None:
            if not isinstance(value, str):
                raise ValueError(
                    f"{key} must be a date or timestamp string, or null when unused"
                )
            if value.strip().casefold() in {
                "",
                "none",
                "null",
            }:
                # Local tool callers sometimes serialize None as a string. Only
                # these explicit no-value forms are aliases; malformed dates
                # must still fail rather than silently broaden retrieval.
                continue
            parsed = parse_time(value, zone)
            if parsed.precision not in {"instant", "day"}:
                raise ValueError(
                    "Query bounds require YYYY-MM-DD or a timestamp with offset"
                )
            result[key] = parsed
    if (
        result.get("event_start")
        and result.get("event_end")
        and result["event_start"].lower >= result["event_end"].lower
    ):
        raise ValueError("event_start must precede event_end")
    return result


def publication_visible(document, filters):
    cutoff = filters.get("known_by")
    if cutoff is None:
        return True
    value = TemporalValue.model_validate(document["published_time"])
    if value.lower is None or value.upper is None:
        return False
    updated = TemporalValue.model_validate(document.get("updated_time", {}))
    if updated.upper is not None and updated.upper > value.upper:
        # Only the current revision is retained; a later update cannot be
        # presented as wording definitely available at its original publication.
        value = updated
    if cutoff.precision == "day":
        return (
            value.upper < cutoff.upper
            if value.precision == "instant"
            else value.upper <= cutoff.upper
        )
    return value.upper <= cutoff.lower


def eligible_mention(mention, filters):
    value = TemporalValue.model_validate(mention["event_time"])
    if "event_start" in filters or "event_end" in filters:
        if value.lower is None:
            return False
        if "event_start" in filters and (
            value.upper <= filters["event_start"].lower
            if value.precision != "instant"
            else value.lower < filters["event_start"].lower
        ):
            return False
        if "event_end" in filters and value.lower >= filters["event_end"].lower:
            return False
    if "valid_at" in filters:
        if mention.get("assertion_kind") != "state":
            return False
        start = TemporalValue.model_validate(mention.get("valid_start", {}))
        end = TemporalValue.model_validate(mention.get("valid_end", {}))
        instant = filters["valid_at"].lower
        if start.upper is None or start.upper > instant:
            return False
        # Conservative at partial end boundaries; exact ends are half-open.
        if end.lower is not None and instant >= end.lower:
            return False
    return True


def timeline_page(entries, page, limit):
    if len(entries) <= limit:
        return entries if page == 0 else [], False
    # First page preserves both endpoints and evenly distributed stages. Later
    # pages walk the remaining stable order, without repeats.
    positions = (
        sorted({round(i * (len(entries) - 1) / (limit - 1)) for i in range(limit)})
        if limit > 1
        else [0]
    )
    first = [entries[i] for i in positions]
    remaining = [e for i, e in enumerate(entries) if i not in positions]
    if page == 0:
        return first, bool(remaining)
    start = (page - 1) * limit
    return remaining[start : start + limit], start + limit < len(remaining)


class TemporalRetrieval:
    def __init__(self, store):
        self.store = store
        self.settings = store.settings

    def catalog(self):
        temporal = self.store.manifest.get("temporal")
        if not temporal:
            raise ValueError("Temporal retrieval is disabled")
        catalog = load_catalog(
            self.settings.state,
            temporal,
            self.store.collection_chunks(self.store.active()),
        )
        if catalog["generation_id"] != temporal["generation_id"]:
            raise TemporalIntegrityError("Catalog belongs to another generation")
        return catalog

    async def search(
        self,
        query,
        seed_chunk_id=None,
        event_id=None,
        event_start=None,
        event_end=None,
        valid_at=None,
        known_by=None,
        view="relevance",
        limit=4,
    ):
        if (
            not query.strip()
            or len(query) > 4000
            or not 1 <= limit <= 8
            or view not in {"relevance", "latest"}
        ):
            raise ValueError(
                "Require query 1..4000 characters, limit 1..8, view relevance or latest"
            )
        filters = query_filters(
            self.settings, event_start, event_end, valid_at, known_by
        )
        return await self.run(query, seed_chunk_id, event_id, filters, view, limit)

    async def timeline(
        self,
        event_id,
        order_by="event",
        event_start=None,
        event_end=None,
        known_by=None,
        limit=8,
        cursor=None,
    ):
        if not 1 <= limit <= 8 or order_by not in {"event", "publication"}:
            raise ValueError("Require limit 1..8 and order_by event or publication")
        filters = query_filters(
            self.settings, event_start, event_end, known_by=known_by
        )
        return await self.run(
            "", None, event_id, filters, "timeline", limit, order_by, cursor
        )

    async def run(
        self, query, seed, event_id, filters, view, limit, order_by="event", cursor=None
    ):
        started = time.perf_counter()
        catalog = self.catalog()  # Corruption is an error, never apparent emptiness.
        generation = catalog["generation_id"]
        docs = {d["document_id"]: d for d in catalog["documents"]}
        chunks = {c["chunk_id"]: c for c in catalog["chunks"]}
        if seed and seed not in chunks:
            raise ValueError(
                "Stale or invalid seed chunk ID; search the active generation again"
            )
        if event_id is not None and event_id not in catalog["events"]:
            raise ValueError(
                "Stale or invalid event ID; search the active generation again"
            )
        if (
            event_id
            and seed
            and not any(
                seed in m.get("support_chunk_ids", [m["chunk_id"]])
                and m["event_id"] == event_id
                for m in catalog["mentions"]
            )
        ):
            raise ValueError("Seed and event selectors are incompatible")
        identity = digest(
            canonical(
                [
                    generation,
                    event_id,
                    view,
                    order_by,
                    limit,
                    {k: v.model_dump(mode="json") for k, v in filters.items()},
                ]
            )
        )
        page = 0
        if cursor:
            try:
                payload = json.loads(base64.urlsafe_b64decode(cursor.encode()))
                if (
                    payload["identity"] != identity
                    or type(payload["page"]) is not int
                    or not 1 <= payload["page"] <= len(catalog["mentions"])
                ):
                    raise ValueError()
                page = payload["page"]
            except (ValueError, TypeError, KeyError):
                raise ValueError(
                    "Stale or invalid timeline cursor or changed filters"
                ) from None
        visible_docs = {
            d for d, doc in docs.items() if publication_visible(doc, filters)
        }
        visible = [
            m
            for m in catalog["mentions"]
            if m["document_id"] in visible_docs
            and all(
                d in visible_docs
                for d in m.get("membership_support", [m["document_id"]])
            )
            and eligible_mention(m, filters)
        ]
        response = {
            "status": "empty",
            "generation_id": generation,
            "temporal_available": False,
            "retrieval": "event memberships + original Qdrant passages",
            "interpreted_time_filters": {
                k: v.model_dump(mode="json") for k, v in filters.items()
            },
            "events": [],
            "relationships": [],
            "facts": [],
            "entries": [],
            "chunks": [],
            "coverage": {
                "candidate": 0,
                "scanned": len(catalog["mentions"]),
                "eligible": len(visible),
                "returned": 0,
                "excluded_unknown_dates": sum(
                    d["published_time"]["precision"] == "unknown" for d in docs.values()
                )
                if "known_by" in filters
                else 0,
                "unknown_event_dates": sum(
                    m["event_time"]["precision"] == "unknown" for m in visible
                ),
                "truncated": False,
                "non_exhaustive": True,
            },
            "warnings": [
                "Timeline and latest mean evidence in indexed sources; completeness and current external validity are unverified."
            ],
            "next_cursor": None,
        }
        if not getattr(self.settings, "graph_event_enrichment", True):
            response["status"] = "degraded"
            response["warnings"].append(
                "Incident enrichment is disabled; use document graph discovery and original passage search. Empty incident results do not establish absence."
            )
            return response
        if "valid_at" in filters:
            response["warnings"].append(
                "Only explicitly supported state intervals qualify; an undocumented end does not prove continued validity."
            )
        if "known_by" in filters:
            response["warnings"].append(
                "A later documented update excludes the current revision when earlier wording is unavailable."
            )
        revisions = [d["document_revision"] for d in docs.values()]
        if len(set(revisions)) != len(revisions):
            response["warnings"].append(
                "Identical source revisions are present; duplicates are not independent corroboration."
            )
        if response["coverage"]["excluded_unknown_dates"]:
            response["warnings"].append(
                "Unknown publication dates excluded under known_by."
            )
        adapter = self.store.temporal_adapter
        try:
            if adapter is None or catalog["status"] != "ready":
                raise RuntimeError("Temporal generation unavailable")
            async with asyncio.timeout(self.settings.graph_query_timeout):
                await adapter.health()
                await adapter.verify_catalog(catalog)
                response["temporal_available"] = True
                ranked_ids = [seed] if seed else []
                selected_events = (
                    {event_id}
                    if event_id
                    else {
                        m["event_id"]
                        for m in visible
                        if seed in m.get("support_chunk_ids", [m["chunk_id"]])
                    }
                    if seed
                    else set()
                )
                if not event_id and not seed:
                    # Temporal visibility is applied before Qdrant candidate limits.
                    admissible_chunks = list(
                        dict.fromkeys(
                            c
                            for m in visible
                            for c in m.get("support_chunk_ids", [m["chunk_id"]])
                        )
                    )
                    if admissible_chunks:
                        result = await self.store.search(
                            query, 8, chunk_ids=admissible_chunks
                        )
                        ranked_ids = [c["chunk_id"] for c in result["chunks"]]
                        top_seed = ranked_ids[0] if ranked_ids else None
                        selected_events.update(
                            m["event_id"]
                            for m in visible
                            if top_seed in m.get("support_chunk_ids", [m["chunk_id"]])
                        )
                        if result["status"] == "degraded":
                            response["warnings"].append(result["warning"])
                    # Graph facts are discovery leads; their current wording is
                    # never returned to a historical caller.
                    try:
                        episodes = await adapter.discover(query)
                        dropped = sum(e not in catalog["episodes"] for e in episodes)
                        if dropped:
                            response["coverage"]["dropped_provenance"] = dropped
                            response["warnings"].append(
                                "Unmapped graph supports were withheld; source coverage may be incomplete."
                            )
                        ids = {
                            chunk_id
                            for e in episodes
                            if e in catalog["episodes"]
                            for chunk_id in catalog["episodes"][e]["chunk_ids"]
                        }
                        discovered_events = {
                            m["event_id"]
                            for m in visible
                            if any(
                                c in ids
                                for c in m.get("support_chunk_ids", [m["chunk_id"]])
                            )
                        }
                        if not selected_events and len(discovered_events) == 1:
                            selected_events = discovered_events
                        elif discovered_events - selected_events:
                            response["warnings"].append(
                                "Additional incident candidates match; no expansion through unrelated graph entities was used. Select an event ID to disambiguate."
                            )
                    except Exception as error:
                        from openai import APIConnectionError

                        if not isinstance(error, APIConnectionError):
                            raise
                        response["warnings"].append(
                            "Graph semantic branch unavailable; accepted source memberships remain usable."
                        )
                if len(selected_events) > 1 and not event_id:
                    response["warnings"].append(
                        "The seed describes multiple incidents. Select one returned event ID before requesting a combined timeline."
                    )
                if len(selected_events) > 20:
                    response["coverage"].update(
                        truncated=True, truncation_reason="candidate event budget"
                    )
                selected_events = set(sorted(selected_events)[:20])
                eligible = [m for m in visible if m["event_id"] in selected_events]
                response["coverage"]["candidate"] = len(eligible)

                # Keep event-specific windows, never whole-document neighbors
                # that might describe another incident.
                def key(m):
                    value = (
                        docs[m["document_id"]]["published_time"]
                        if order_by == "publication"
                        else m["observation_time"]
                    )
                    return (
                        value["lower"] is None,
                        value["lower"] or "",
                        m["source"],
                        m["evidence"]["start"],
                    )

                # Prefer the supporting passage that matched the question, including later chunks.
                eligible = [
                    m
                    | {
                        "chunk_id": next(
                            (
                                c
                                for c in ranked_ids
                                if c in m.get("support_chunk_ids", [m["chunk_id"]])
                            ),
                            m["chunk_id"],
                        )
                    }
                    for m in eligible
                ]
                eligible.sort(key=key)
                if view == "latest":
                    # Publication alone cannot promote retrospective observations.
                    eligible.sort(
                        key=lambda m: (
                            m["observation_time"]["lower"] is not None,
                            m["observation_time"]["lower"] or "",
                            m["source"],
                        ),
                        reverse=True,
                    )
                if view == "timeline":
                    chosen, more = timeline_page(eligible, page, limit)
                    if more:
                        response["next_cursor"] = base64.urlsafe_b64encode(
                            canonical({"identity": identity, "page": page + 1}).encode()
                        ).decode()
                        response["coverage"].update(
                            truncated=True, truncation_reason="timeline continues"
                        )
                else:
                    if view == "relevance" and ranked_ids:
                        eligible.sort(
                            key=lambda m: (
                                ranked_ids.index(m["chunk_id"])
                                if m["chunk_id"] in ranked_ids
                                else len(ranked_ids)
                            )
                        )
                    # One window per document first; then extra developments.
                    seen = set()
                    diversified, extra = [], []
                    for m in eligible:
                        (extra if m["document_id"] in seen else diversified).append(m)
                        seen.add(m["document_id"])
                    chosen = (diversified + extra)[:limit]
                    if len(eligible) > len(chosen):
                        response["coverage"].update(
                            truncated=True, truncation_reason="passage limit"
                        )
                text_chars = 0
                returned = set()
                for mention in chosen:
                    chunk = chunks[mention["chunk_id"]]
                    if chunk["chunk_id"] not in returned:
                        if (
                            text_chars + len(chunk["text"]) > 16000
                            or len(returned) >= 8
                        ):
                            response["coverage"].update(
                                truncated=True,
                                truncation_reason="passage character budget; supporting stage omitted",
                            )
                            continue
                        records = self.store.qdrant.retrieve(
                            self.store.active(),
                            ids=[chunk["chunk_id"]],
                            with_payload=True,
                        )
                        if len(records) != 1 or self.store.result(records[0]) != chunk:
                            raise TemporalIntegrityError(
                                "Qdrant hydration differs from catalog"
                            )
                        response["chunks"].append(
                            chunk | {"retrieval_reason": "accepted event membership"}
                        )
                        returned.add(chunk["chunk_id"])
                        text_chars += len(chunk["text"])
                    entry = {
                        k: mention[k]
                        for k in (
                            "mention_id",
                            "event_id",
                            "chunk_id",
                            "description",
                            "event_time",
                            "observation_time",
                        )
                    }
                    entry["document_id"] = mention["document_id"]
                    entry["document_revision"] = mention["document_revision"]
                    support_ids = mention.get(
                        "support_chunk_ids", [mention["chunk_id"]]
                    )
                    entry["support_chunk_ids"] = list(
                        dict.fromkeys([mention["chunk_id"], *support_ids])
                    )[:8]
                    entry["support_chunk_ids_total"] = len(support_ids)
                    entry["support_chunk_ids_truncated"] = len(support_ids) > 8
                    entry["evidence_requires_document_read"] = len(support_ids) > 1
                    entry["support_offsets"] = [
                        {k: span[k] for k in ("start", "end")}
                        for span in mention.get("evidences", [mention["evidence"]])
                    ]
                    # Full-document support quotes can dwarf a timeline page.
                    # Keep exact dates/provenance and offsets; originals remain readable by document ID.
                    for name in ("event_time", "observation_time"):
                        entry[name] = {
                            k: v for k, v in entry[name].items() if k != "evidence"
                        }
                    entry["published_time"] = {
                        k: v
                        for k, v in docs[mention["document_id"]][
                            "published_time"
                        ].items()
                        if k != "evidence"
                    }
                    entry["document_kind"] = docs[mention["document_id"]][
                        "document_kind"
                    ]
                    if "known_by" in filters:
                        entry["description"] = mention["evidence"]["quote"][:500]
                    response["entries"].append(entry)
                for event in sorted(selected_events):
                    member = next(
                        (
                            m
                            for m in chosen
                            if m["event_id"] == event and m["chunk_id"] in returned
                        ),
                        None,
                    )
                    if member:
                        response["events"].append(
                            {
                                "event_id": event,
                                "description": member["evidence"]["quote"][:500]
                                if "known_by" in filters
                                else member["description"],
                                "certainty": "accepted",
                            }
                        )
                for link in catalog.get("uncertain_links", []):
                    if link["candidate_event_id"] in selected_events and all(
                        d in visible_docs for d in link["support_documents"]
                    ):
                        response["warnings"].append(
                            "Uncertain incident links exist; they were not used for document expansion."
                        )
                        break
                for link in catalog.get("relationships", [])[:20]:
                    if (
                        link["certainty"] != "accepted"
                        or link["source_document"] not in visible_docs
                        or link["target_document"] not in visible_docs
                    ):
                        continue
                    left = next(
                        (
                            c
                            for c in response["chunks"]
                            if c["source"] == docs[link["source_document"]]["source"]
                            and any(
                                evidence["document_id"] == link["source_document"]
                                and c["char_start"] < evidence["end"]
                                and c["char_end"] > evidence["start"]
                                for evidence in link["evidence"]
                            )
                        ),
                        None,
                    )
                    right = next(
                        (
                            c
                            for c in response["chunks"]
                            if c["source"] == docs[link["target_document"]]["source"]
                        ),
                        None,
                    )
                    if left and right:
                        response["relationships"].append(
                            {
                                "kind": link["kind"],
                                "derived": True,
                                "support_chunk_ids": [
                                    left["chunk_id"],
                                    right["chunk_id"],
                                ],
                            }
                        )
                response["status"] = "ok" if returned else "empty"
                if not returned:
                    response["warnings"].append(
                        "No supported event evidence matched. Ordinary search may still contain useful passage evidence; this is not proof of absence."
                    )
                response["coverage"]["returned"] = len(returned)
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 -- Cross-provider boundary returns sanitized failures, never raw payloads.
            response["temporal_available"] = False
            response.update(
                events=[],
                entries=[],
                chunks=[],
                facts=[],
                relationships=[],
                next_cursor=None,
            )
            response["status"] = (
                "degraded" if self.settings.temporal_mode == "optional" else "error"
            )
            response["warnings"].append(safe_failure(error))
            if self.settings.temporal_mode == "optional":
                # Do not imply failed graph work successfully applied constraints.
                leads = (
                    [c for c in chunks.values() if c["chunk_id"] == seed]
                    if seed
                    else []
                )
                if not leads and query:
                    leads = (await self.store.search(query, limit, bm25_only=True))[
                        "chunks"
                    ]
                response["chunks"] = leads[:limit]
                response["retrieval"] = (
                    "unfiltered Qdrant search leads; temporal constraints NOT applied"
                )
                response["warnings"].append(
                    "Use ordinary search for leads; temporal conclusions are unavailable."
                )

        # Count every metadata string, including IDs, cursors and source fields,
        # separately from text bodies. Withhold dependent entries, never slice text.
        def metadata_size():
            value = {
                **response,
                "chunks": [
                    {k: v for k, v in c.items() if k != "text"}
                    for c in response["chunks"]
                ],
            }
            return len(canonical(value))

        while metadata_size() > 8000 and response["entries"]:
            response["entries"].pop()
            response["coverage"].update(
                truncated=True,
                truncation_reason="metadata character budget; stage omitted",
            )
        while metadata_size() > 8000 and response["events"]:
            response["events"].pop()
        while metadata_size() > 8000 and response["relationships"]:
            response["relationships"].pop()
        while metadata_size() > 8000 and response["chunks"]:
            removed = response["chunks"].pop()["chunk_id"]
            response["entries"] = [
                e for e in response["entries"] if e["chunk_id"] != removed
            ]
            response["relationships"] = [
                r
                for r in response["relationships"]
                if removed not in r["support_chunk_ids"]
            ]
            response["coverage"].update(
                truncated=True,
                truncation_reason="metadata budget; supporting stage omitted",
            )
        if sum(len(c["text"]) for c in response["chunks"]) > 16000:
            response["chunks"] = []
            response["entries"] = []
            response["events"] = []
            response["status"] = "degraded"
            response["coverage"].update(
                truncated=True, truncation_reason="passage character budget"
            )
        response["coverage"]["returned"] = len(response["chunks"])
        self.store.logger.info(
            "Temporal retrieval completed.",
            extra={
                "event": "temporal_retrieval",
                "data": {
                    "status": response["status"],
                    "returned": len(response["chunks"]),
                    "duration_seconds": time.perf_counter() - started,
                    "truncated": response["coverage"]["truncated"],
                },
            },
        )
        return response

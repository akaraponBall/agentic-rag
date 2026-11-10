"""Document index cards and paged immutable sources, without query-time models.

All public operations are async and return JSON-compatible dictionaries. Search
and relationships share a 16,000-character serialized metadata budget; offsets
advance by returned documents/edges. Read offsets are source character offsets.
"""

import asyncio
import json
import math
import re
import unicodedata

from .documents import canonical, validate_catalog
from .temporal import TemporalIntegrityError
from .temporal_models import Span
from .temporal_retrieval import (
    TemporalRetrieval,
    publication_visible,
    query_filters,
)

METADATA_BUDGET = 16000
CARD_BUDGET = 4800
EXPANSION_LIMIT = 32
EDGE_LIMIT = 64
KINDS = {
    "APP_RELATED_SUBJECT",
    "SAME_INCIDENT",
    "ELABORATES",
    "UPDATES",
    "CORRECTS",
    "CONTRADICTS",
    "APP_SAME_INCIDENT",
    "APP_ELABORATES",
    "APP_UPDATES",
    "APP_CORRECTS",
    "APP_CONTRADICTS",
    "APP_SUMMARIZES",
}
TERMS = re.compile(r"[\u0e01-\u0e3a\u0e40-\u0e4e]+|[^\W_]+")


def _integer(value, name, minimum, maximum=None):
    if (
        type(value) is not int
        or value < minimum
        or (maximum is not None and value > maximum)
    ):
        bounds = f"{minimum}..{maximum}" if maximum is not None else f">= {minimum}"
        raise ValueError(f"{name} must be an integer {bounds}")


def _identifier(value):
    # IDs are selectors into a validated catalog, never filesystem paths.
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_:-]{1,200}", value):
        raise ValueError("Require a document ID returned by document search")


def _short(value, budget):
    """Bound serialized strings too, including heavily escaped source metadata."""
    value = value if isinstance(value, str) else ""
    if len(json.dumps(value, ensure_ascii=False)) <= budget:
        return value
    result = value[: budget - 3]
    while len(json.dumps(result + "…", ensure_ascii=False)) > budget:
        result = result[: max(0, len(result) - max(1, len(result) // 8))]
    return result + "…"


def _labels(value):
    if not isinstance(value, list):
        return []
    return [
        _short(
            item.get("name", item.get("label", "")) if isinstance(item, dict) else item,
            100,
        )
        for item in value[:12]
    ]


def _tokens(value):
    terms = []
    for term in TERMS.findall(unicodedata.normalize("NFC", value).casefold()):
        if "\u0e01" <= term[0] <= "\u0e4e":
            # newmm uses the packaged dictionary; no embedding/resource download.
            from pythainlp.tokenize import word_tokenize

            terms.extend(word_tokenize(term, engine="newmm", keep_whitespace=False))
        else:
            terms.append(term)
    return set(terms)


def _time_card(value):
    if not isinstance(value, dict):
        return {"precision": "unknown"}
    return {
        key: _short(value[key], 100) if value[key] is not None else None
        for key in ("original", "lower", "upper", "precision", "timezone", "origin")
        if key in value
    }


def _event(mention, document, documents, historical):
    """Project only document-local evidence with visible membership supports."""
    if mention.get("document_id") != document["document_id"] or any(
        support not in documents
        for support in mention.get("membership_support", [document["document_id"]])
    ):
        return None
    if (
        mention.get("document_revision", document["document_revision"])
        != document["document_revision"]
    ):
        return None
    try:
        anchor = Span.model_validate(mention["evidence"])
        raw_supports = mention.get("evidences", [mention["evidence"]])
        if not isinstance(raw_supports, list) or not raw_supports:
            return None
        supports = [Span.model_validate(value) for value in raw_supports]
        for support in supports:
            support.validate_text(document["text"])
        if anchor not in supports:
            return None
    except (KeyError, TypeError, ValueError):
        return None
    description = anchor.quote if historical else mention.get("description", "")
    return {
        "event_id": _short(mention.get("event_id"), 120),
        "description": _short(description, 240),
        "event_time": _time_card(mention.get("event_time")),
        "observation_time": _time_card(mention.get("observation_time")),
        "support_offsets": [
            {
                "start": support.start,
                "end": support.end,
                "line_start": document["text"].count("\n", 0, support.start) + 1,
                "line_end": document["text"].count("\n", 0, support.end - 1) + 1,
            }
            for support in supports
        ],
        "metadata_truncated": _short(description, 240) != description,
    }


def _card(document, reasons=()):
    title = document.get("title") or document["source"]
    description = document.get("description") or ""
    topics, entities = document.get("topics", []), document.get("entities", [])
    events = document.get("events", [])
    # Preserve endpoints and a middle stage when a document has many incidents.
    event_positions = (
        sorted({round(i * (len(events) - 1) / 2) for i in range(3)})
        if len(events) > 3
        else range(len(events))
    )
    result = {
        "document_id": document["document_id"],
        "document_revision": document["document_revision"],
        "source": _short(document["source"], 400),
        "title": _short(title, 300),
        "description": _short(description, 800),
        "topics": _labels(topics),
        "entities": _labels(entities),
        "document_kind": _short(document.get("document_kind", "other"), 80),
        "published_time": _time_card(document.get("published_time")),
        "updated_time": _time_card(document.get("updated_time")),
        "events": [events[i] for i in event_positions],
        "events_total": len(events),
        "events_truncated": len(events) > 3,
        "extraction_status": _short(document.get("extraction_status", "unknown"), 80),
        "graph_coverage": document.get("graph_coverage", {}),
        "total_chars": len(document["text"]),
        "retrieval_reasons": list(reasons)[:4],
    }
    result["metadata_truncated"] = (
        result["source"] != document["source"]
        or result["title"] != title
        or result["description"] != description
        or result["topics"] != topics
        or result["entities"] != entities
        or result["events_truncated"]
        or any(e["metadata_truncated"] for e in result["events"])
    )
    # A whole card must fit beside an edge and an adjacent card, so pagination
    # always advances even for verbose metadata and multi-incident documents.
    while len(json.dumps(result, ensure_ascii=False)) > CARD_BUDGET:
        result["metadata_truncated"] = True
        if result["topics"] or result["entities"]:
            field = (
                "topics"
                if len(result["topics"]) > len(result["entities"])
                else "entities"
            )
            labels = result[field]
            if isinstance(labels, list):
                labels.pop()
        elif len(result["description"]) > 100:
            result["description"] = _short(result["description"], 100)
        elif result["events"]:
            result["events"].pop()
            result["events_truncated"] = True
        else:
            break
    return result


class DocumentRetrieval:
    def __init__(self, store):
        self.store = store
        self.settings = store.settings

    def _catalog(self):
        catalog = getattr(self.store, "temporal_catalog", None)
        if catalog is None:
            return TemporalRetrieval(self.store).catalog()
        # Cached snapshots must satisfy the same source/chunk contracts as disk.
        chunks = (
            self.store.collection_chunks(self.store.active())
            if callable(getattr(self.store, "collection_chunks", None))
            else catalog["chunks"]
        )
        validate_catalog(catalog, chunks)
        temporal = (getattr(self.store, "manifest", None) or {}).get("temporal", {})
        if temporal and catalog["generation_id"] != temporal.get("generation_id"):
            raise TemporalIntegrityError("Catalog belongs to another generation")
        if len({d["document_id"] for d in catalog["documents"]}) != len(
            catalog["documents"]
        ):
            raise TemporalIntegrityError("Duplicate document IDs in catalog")
        return catalog

    def _visible(self, catalog, known_by):
        filters = query_filters(self.settings, known_by=known_by)
        documents = {
            d["document_id"]: dict(d)
            for d in catalog["documents"]
            if publication_visible(d, filters)
        }
        mentions = {}
        for mention in catalog.get("mentions", []):
            mentions.setdefault(mention["document_id"], []).append(mention)
        for document_id, document in documents.items():
            events = [
                event
                for mention in mentions.get(document_id, document.get("events", []))
                if (
                    event := _event(mention, document, documents, "known_by" in filters)
                )
                is not None
            ]
            document["events"] = sorted(
                events,
                key=lambda e: (
                    e["event_time"].get("lower") is None,
                    e["event_time"].get("lower") or "",
                    e["observation_time"].get("lower") or "",
                    e["event_id"],
                    e["support_offsets"][0]["start"],
                ),
            )
        return documents, filters

    async def _graph(self, catalog, response):
        """Check provider availability without semantic discovery or model calls."""
        if catalog.get("status") != "ready":
            response.update(
                graph_available=False,
                graph_status=getattr(self.store, "graph_build_status", None)
                or catalog.get("status", "unavailable"),
            )
            response["warnings"].append(
                "Document relationships unavailable for this generation."
            )
            return False
        adapter = getattr(self.store, "temporal_adapter", None)
        if adapter is None:
            # Persisted, validated edges remain useful without claiming a live DB.
            response.update(graph_available=True, graph_status="catalog_only")
            return True
        try:
            async with asyncio.timeout(
                getattr(self.settings, "graph_query_timeout", 10)
            ):
                await adapter.health()
                await adapter.verify_catalog(catalog)
        except TemporalIntegrityError:
            raise
        except Exception:  # noqa: BLE001 -- Provider failures degrade discovery; never expose their payloads.
            response.update(graph_available=False, graph_status="unavailable")
            response["warnings"].append(
                "Graph provider unavailable; relationship expansion was skipped."
            )
            return False
        response.update(graph_available=True, graph_status="ready")
        return True

    @staticmethod
    def _edges(catalog, documents):
        """Filter all endpoints/supports before ranking or any graph expansion."""
        edges, seen, dropped = [], set(), 0
        for raw in catalog.get("relationships", []):
            source, target = raw.get("source_document"), raw.get("target_document")
            if source not in documents or target not in documents or source == target:
                continue
            kind = raw.get("kind")
            if kind not in KINDS:
                continue
            evidence = raw.get("evidence", [])
            if isinstance(evidence, dict):
                evidence = [dict(evidence, document_id=source)]
            if not isinstance(evidence, list) or not evidence:
                dropped += 1
                continue
            if any(
                not isinstance(e, dict) or e.get("document_id") not in documents
                for e in evidence
            ):
                continue
            if (
                raw.get("generation_id") != catalog["generation_id"]
                or raw.get("document_revision")
                != documents[source]["document_revision"]
            ):
                dropped += 1
                continue
            try:
                for support in evidence:
                    Span.model_validate(
                        {k: support[k] for k in ("start", "end", "quote")}
                    ).validate_text(documents[support["document_id"]]["text"])
            except (ValueError, TypeError, KeyError):
                dropped += 1
                continue
            identity = canonical([source, target, kind, evidence])
            if identity in seen:
                continue
            seen.add(identity)
            certainty = raw.get(
                "certainty",
                "explicit" if isinstance(raw.get("evidence"), dict) else "unknown",
            )
            if not isinstance(certainty, str) and not (
                type(certainty) in (int, float)
                and math.isfinite(certainty)
                and 0 <= certainty <= 1
            ):
                certainty = "unknown"
            # Quotes are exact source excerpts; shortened excerpts retain exact
            # offsets and explicitly identify the longer original supporting span.
            excerpts = []
            for support in evidence[:3]:
                quote = support["quote"][:240]
                while len(json.dumps(quote, ensure_ascii=False)) > 400:
                    quote = quote[: max(1, len(quote) // 2)]
                excerpts.append(
                    {
                        "document_id": support["document_id"],
                        "document_revision": documents[support["document_id"]][
                            "document_revision"
                        ],
                        "start": support["start"],
                        "end": support["start"] + len(quote),
                        "quote": quote,
                        "original_end": support["end"],
                    }
                )
            explanation = raw.get("explanation") or "Explicit source reference."
            edges.append(
                {
                    "source_document": source,
                    "target_document": target,
                    "kind": kind,
                    "explanation": _short(explanation, 500),
                    "certainty": _short(certainty, 80)
                    if isinstance(certainty, str)
                    else certainty,
                    "evidence": excerpts,
                    "evidence_truncated": len(evidence) > len(excerpts)
                    or any(e["end"] != e["original_end"] for e in excerpts),
                    "metadata_truncated": _short(explanation, 500) != explanation,
                    "generation_id": catalog["generation_id"],
                    "document_revision": raw["document_revision"],
                }
            )
        return sorted(
            edges,
            key=lambda e: (
                e["source_document"],
                e["target_document"],
                e["kind"],
                canonical(e["evidence"]),
            ),
        ), dropped

    @staticmethod
    def _response(catalog, offset, limit, filters):
        coverage = catalog.get("relationship_coverage", {})
        relationship_coverage = {
            key: coverage[key]
            for key in (
                "candidate_pairs",
                "evaluated_pairs",
                "context_exceeded_pairs",
                "non_exhaustive",
                "candidate_limit_reached",
            )
            if key in coverage and type(coverage[key]) in (int, bool)
        }
        if "known_by" in filters:
            # These are generation-wide counts, not counts for visible pairs.
            relationship_coverage = {
                "non_exhaustive": True,
                "generation_counts_withheld": True,
            }
        return {
            "status": "empty",
            "generation_id": catalog["generation_id"],
            "graph_available": False,
            "graph_status": "unavailable",
            "relationship_coverage": relationship_coverage,
            "interpreted_time_filters": {
                k: v.model_dump(mode="json") for k, v in filters.items()
            },
            "documents": [],
            "relationships": [],
            "offset": offset,
            "limit": limit,
            "next_offset": None,
            "coverage": {
                "eligible": 0,
                "returned": 0,
                "truncated": False,
                "non_exhaustive": True,
            },
            "warnings": [
                "Graph coverage is selective; absent relationships do not prove unrelatedness."
            ]
            if "known_by" not in filters
            and any(
                not d.get("graph_coverage", {}).get("complete", True)
                for d in catalog["documents"]
            )
            else [],
        }

    @staticmethod
    def _finish(response, total, offset, returned, budget_limited=False):
        more = offset + returned < total
        response["next_offset"] = offset + returned if more else None
        response["coverage"].update(eligible=total, returned=returned, truncated=more)
        if budget_limited:
            response["coverage"]["truncation_reason"] = (
                "metadata budget; continue at next_offset"
            )
        response["status"] = (
            "degraded" if response["warnings"] else "ok" if returned else "empty"
        )
        return response

    async def search(self, query, limit=4, offset=0, known_by=None):
        if not isinstance(query, str) or not query.strip() or len(query) > 4000:
            raise ValueError("Require a nonempty query <= 4000 characters")
        _integer(limit, "limit", 1, 8)
        _integer(offset, "offset", 0)
        catalog = self._catalog()
        documents, filters = self._visible(catalog, known_by)
        response = self._response(catalog, offset, limit, filters)
        response.update(
            query=_short(query, 1000),
            query_truncated=_short(query, 1000) != query,
            retrieval="document-card lexical + Qdrant BM25 + one-hop saved relationships",
        )
        terms = _tokens(query)
        if not terms:
            return response
        scores, reasons = {}, {}
        for document_id, document in documents.items():
            fields, matched, score = [], set(), 0
            for field, weight in (
                ("title", 5),
                ("description", 3),
                ("topics", 4),
                ("entities", 4),
                ("source", 1),
            ):
                value = document.get(field) or ""
                if isinstance(value, list):
                    value = " ".join(
                        item.get("name", item.get("label", ""))
                        if isinstance(item, dict)
                        else item
                        for item in value
                        if isinstance(item, (str, dict))
                    )
                hits = terms & _tokens(value)
                if hits:
                    score += weight * len(hits) / len(terms)
                    fields.append(field)
                    matched.update(hits)
            if score:
                scores[document_id] = score
                reasons[document_id] = [
                    {
                        "kind": "lexical",
                        "fields": fields,
                        "terms": [_short(t, 80) for t in sorted(matched)[:8]],
                    }
                ]

        chunk_to_doc = {
            chunk_id: document_id
            for document_id, document in documents.items()
            for chunk_id in document.get("final_chunks", [])
        }
        # Filter before Qdrant's candidate limit, and never invoke embeddings.
        if chunk_to_doc:
            try:
                async with asyncio.timeout(
                    getattr(self.settings, "graph_query_timeout", 10)
                ):
                    result = await self.store.search(
                        query, 8, chunk_ids=list(chunk_to_doc), bm25_only=True
                    )
                response["qdrant_status"] = result.get("status", "ok")
                seen = set()
                for chunk in result.get("chunks", []):
                    document_id = chunk_to_doc.get(chunk.get("chunk_id"))
                    if document_id is None or document_id in seen:
                        continue
                    seen.add(document_id)
                    rank = len(seen)
                    scores[document_id] = scores.get(document_id, 0) + 4 / rank
                    reasons.setdefault(document_id, []).append(
                        {
                            "kind": "qdrant_bm25",
                            "rank": rank,
                            "chunk_id": chunk["chunk_id"],
                        }
                    )
            except TemporalIntegrityError:
                raise
            except Exception:  # noqa: BLE001 -- Keep lexical cards usable; provider errors may contain secrets.
                response["qdrant_status"] = "unavailable"
                response["warnings"].append(
                    "Qdrant search unavailable; results use document metadata only."
                )
        else:
            response["qdrant_status"] = "not_queried"

        seeds = sorted(scores, key=lambda d: (-scores[d], d))[:8]
        expansion_edges, expanded = {}, set()
        if await self._graph(catalog, response):
            edges, dropped = self._edges(catalog, documents)
            if dropped:
                response["warnings"].append(
                    "Invalid relationship provenance was withheld."
                )
            selected = [
                e
                for e in edges
                if e["source_document"] in seeds or e["target_document"] in seeds
            ]
            response["coverage"]["graph_expansion_truncated"] = (
                len(selected) > EDGE_LIMIT
            )
            for edge in selected[:EDGE_LIMIT]:
                source, target = edge["source_document"], edge["target_document"]
                via, adjacent = (
                    (source, target) if source in seeds else (target, source)
                )
                if adjacent in scores:
                    continue
                if len(expanded) >= EXPANSION_LIMIT:
                    response["coverage"]["graph_expansion_truncated"] = True
                    break
                expanded.add(adjacent)
                scores[adjacent] = scores[via] / 4
                reasons[adjacent] = [
                    {
                        "kind": "relationship",
                        "via_document_id": via,
                        "relationship_kind": edge["kind"],
                        "certainty": edge["certainty"],
                    }
                ]
                expansion_edges[adjacent] = edge

        ranked = sorted(scores, key=lambda d: (-scores[d], d))
        budget_limited = False
        for document_id in ranked[offset : offset + limit]:
            response["documents"].append(
                _card(documents[document_id], reasons[document_id])
            )
            edge = expansion_edges.get(document_id)
            if edge is not None:
                response["relationships"].append(edge)
            if len(json.dumps(response, ensure_ascii=False)) > METADATA_BUDGET - 600:
                response["documents"].pop()
                if edge is not None:
                    response["relationships"].pop()
                budget_limited = True
                break
        return self._finish(
            response, len(ranked), offset, len(response["documents"]), budget_limited
        )

    async def relationships(self, document_id, limit=8, offset=0, known_by=None):
        _identifier(document_id)
        _integer(limit, "limit", 1, 8)
        _integer(offset, "offset", 0)
        catalog = self._catalog()
        documents, filters = self._visible(catalog, known_by)
        response = self._response(catalog, offset, limit, filters)
        # An unknown ID and a hidden ID have exactly the same visible response.
        if document_id not in documents:
            return response
        response["document"] = _card(documents[document_id])
        if not await self._graph(catalog, response):
            return self._finish(response, 0, offset, 0)
        edges, dropped = self._edges(catalog, documents)
        if dropped:
            response["warnings"].append("Invalid relationship provenance was withheld.")
        edges = [
            e
            for e in edges
            if document_id in (e["source_document"], e["target_document"])
        ]
        budget_limited = False
        for edge in edges[offset : offset + limit]:
            adjacent = (
                edge["target_document"]
                if edge["source_document"] == document_id
                else edge["source_document"]
            )
            already_present = any(
                d["document_id"] == adjacent for d in response["documents"]
            )
            response["relationships"].append(edge)
            if not already_present:
                response["documents"].append(_card(documents[adjacent]))
            if len(json.dumps(response, ensure_ascii=False)) > METADATA_BUDGET - 600:
                response["relationships"].pop()
                if not already_present:
                    response["documents"].pop()
                budget_limited = True
                break
        return self._finish(
            response, len(edges), offset, len(response["relationships"]), budget_limited
        )

    async def read(self, document_id, offset=0, max_chars=12000):
        _identifier(document_id)
        _integer(offset, "offset", 0)
        _integer(max_chars, "max_chars", 1, 12000)
        catalog = self._catalog()
        document = next(
            (d for d in catalog["documents"] if d["document_id"] == document_id), None
        )
        if document is None:
            raise ValueError("Unknown document ID; search the active generation again")
        text = document["text"]
        if offset > len(text):
            raise ValueError("offset exceeds source length")
        end = min(len(text), offset + max_chars)
        line_start = text.count("\n", 0, offset) + 1
        line_end = text.count("\n", 0, max(offset, end - 1)) + 1
        return {
            "status": "ok" if end > offset else "empty",
            "generation_id": catalog["generation_id"],
            "document_id": document_id,
            "document_revision": document["document_revision"],
            "source": document["source"],
            "text": text[offset:end],
            "offset": offset,
            "char_start": offset,
            "char_end": end,
            "line_start": line_start,
            "line_end": line_end,
            "total_chars": len(text),
            "next_offset": end if end < len(text) else None,
            "truncated": end < len(text),
            "citation": f"{document['source']}:L{line_start}-L{line_end}",
        }

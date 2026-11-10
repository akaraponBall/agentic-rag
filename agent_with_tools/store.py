"""Local ingestion and retrieval service used by direct agent tools."""

import asyncio
import hashlib
import json
import logging
import math
import uuid
from contextlib import suppress
from copy import deepcopy

from fastembed import SparseTextEmbedding
from openai import APIConnectionError, APIStatusError, AsyncOpenAI, omit
from qdrant_client import QdrantClient, models

from .config import Settings
from .lexical import BilingualBM25, lexical_identity


def chunk_text(text: str, size: int, overlap: int):
    """Bounded character windows, preferring paragraph/line/word boundaries."""
    if not 0 <= overlap < size:
        raise ValueError("Invalid chunk size/overlap")
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            for separator in ("\n\n", "\n", " "):
                boundary = text.rfind(separator, start + size // 2, end)
                if boundary > start + overlap:
                    end = boundary
                    break
        if text[start:end].strip():
            yield start, end, text[start:end]
        if end == len(text):
            break
        start = max(start + 1, end - overlap)


class KnowledgeStore:
    def __init__(
        self,
        settings: Settings,
        logger: logging.Logger,
        *,
        dense_client=None,
        sparse_model=None,
        temporal_factory=None,
    ):
        self.settings, self.logger = settings, logger
        settings.state.mkdir(parents=True, exist_ok=True)
        self.qdrant = QdrantClient(path=str(settings.state / "qdrant"))
        self.dense = dense_client or AsyncOpenAI(
            base_url=settings.embedding_endpoint,
            api_key=settings.embedding_key,
            timeout=60,
            max_retries=1,
        )
        # Query latency must not inherit ingestion's longer timeout and retry budget.
        self.query_dense = (
            self.dense.with_options(
                timeout=settings.search_embedding_timeout, max_retries=0
            )
            if dense_client is None
            else dense_client
        )
        self.sparse = sparse_model
        self._sparse_injected = sparse_model is not None
        self._sparse_identity = None
        self.manifest_path = settings.state / "index.json"
        self.manifest = None
        self.temporal_factory = temporal_factory
        self.temporal_adapter = None
        self.temporal_catalog = None
        self.background_graph = False
        self.graph_task = None
        self.graph_build_status = None

    def progress(self, message, **data):
        self.logger.info(
            message,
            extra={
                "event": "ingestion",
                "data": {**data},
                "console": True,
                "stderr": True,
            },
        )

    def sparse_encoder(self):
        identity = lexical_identity(
            self.settings.bm25_mode,
            self.settings.bm25_language,
            self.settings.thai_dictionary,
        )
        if not self._sparse_injected and identity != self._sparse_identity:
            self.sparse = None
        if self.sparse is None:
            self.progress(
                "[ingestion] Loading FastEmbed BM25 (first use may download small language resources)."
            )
            if self.settings.bm25_mode == "bilingual":
                self.sparse = BilingualBM25(
                    self.settings.state / "models", self.settings.thai_dictionary
                )
            else:
                self.sparse = SparseTextEmbedding(
                    model_name="Qdrant/bm25",
                    language=self.settings.bm25_language,
                    cache_dir=str(self.settings.state / "models"),
                )
            self._sparse_identity = identity
        return self.sparse

    async def embeddings(self, texts, *, query=False):
        client = self.query_dense if query else self.dense
        response = await client.embeddings.create(
            model=self.settings.embedding_model,
            input=texts,
            # The SDK injects "base64" when encoding_format is unspecified.
            # Remove it after that default is applied: LiteLLM's Ollama route
            # rejects the field even when its value is "float".
            extra_body={"encoding_format": omit},
        )
        ordered = sorted(response.data, key=lambda item: item.index)
        if [item.index for item in ordered] != list(range(len(texts))):
            raise ValueError("Embedding endpoint returned missing/duplicate indices")
        vectors = [item.embedding for item in ordered]
        if (
            not vectors
            or not vectors[0]
            or any(
                len(v) != len(vectors[0]) or not all(math.isfinite(x) for x in v)
                for v in vectors
            )
        ):
            raise ValueError(
                "Embedding endpoint returned invalid dimensions or non-finite values"
            )
        return vectors

    async def embed_chunks(self, chunks):
        """Split only when the provider explicitly reports an input-size failure.

        Isolate an offending item before dividing its text. Never truncate source
        evidence or retry unrelated authentication/network/model errors as sizing.
        """
        try:
            vectors = await self.embeddings([chunk["text"] for chunk in chunks])
            return list(zip(chunks, vectors, strict=True))
        except APIStatusError as error:
            message = str(error).lower()
            size_error = (
                "too large" in message
                or "too long" in message
                or "too many tokens" in message
            )
            if not size_error or not any(
                word in message for word in ("input", "token", "context")
            ):
                raise
            if len(chunks) > 1:
                middle = len(chunks) // 2
                return await self.embed_chunks(
                    chunks[:middle]
                ) + await self.embed_chunks(chunks[middle:])
            parent = chunks[0]
            if len(parent["text"]) <= 64:
                raise ValueError(
                    "Embedding server rejects even a <=64-character chunk; check its input limit."
                ) from error
            size = max(32, len(parent["text"]) // 2)
            overlap = min(self.settings.overlap_chars, size // 4)
            self.progress(
                f"[ingestion] Embedding input limit: splitting {parent['source']} "
                f"lines {parent['line_start']}-{parent['line_end']} into smaller chunks."
            )
            children = []
            for start, end, content in chunk_text(parent["text"], size, overlap):
                children.append(
                    parent
                    | {
                        "text": content,
                        "char_start": parent["char_start"] + start,
                        "char_end": parent["char_start"] + end,
                        "line_start": parent["line_start"]
                        + parent["text"].count("\n", 0, start),
                        "line_end": parent["line_start"]
                        + parent["text"].count("\n", 0, end),
                    }
                )
            return await self.embed_chunks(children)

    async def ingest(self):
        self.progress(f"[ingestion] Starting: {self.settings.articles}")
        if not self.settings.articles.is_dir():
            raise ValueError(
                "Article directory missing. Create articles/ or set RAG_ARTICLES_DIR."
            )
        documents = []
        for path in sorted(self.settings.articles.rglob("*")):
            if not path.is_file():
                continue
            if path.suffix.lower() not in {".md", ".txt", ".markdown"}:
                self.progress(f"[ingestion] Skipping unsupported file: {path.name}")
                continue
            source = path.relative_to(self.settings.articles).as_posix()
            text = path.read_text(encoding="utf-8-sig")
            if not text.strip():
                self.progress(f"[ingestion] Skipping empty file: {source}")
                continue
            documents.append((source, text))
        if not documents:
            raise ValueError(
                "No nonempty UTF-8 .md/.markdown/.txt articles found; chat was not started."
            )
        from .documents import digest, source_records, workspace_id

        workspace = workspace_id(self.settings.state)
        identities = {
            source: {
                "document_id": str(uuid.uuid5(uuid.UUID(workspace), source)),
                "document_revision": digest(text),
            }
            for source, text in documents
        }
        records = None
        if self.settings.temporal_mode != "off":
            # Operator input errors are fatal in both enabled modes, before
            # staging a collection or connecting to any graph/model client.
            records = source_records(self.settings, documents, workspace)
        config = {
            "format": 3,
            "workspace": workspace,
            "root": str(self.settings.articles),
            "embedding_endpoint": self.settings.embedding_endpoint,
            "embedding_model": self.settings.embedding_model,
            "chunk_chars": self.settings.chunk_chars,
            "overlap": self.settings.overlap_chars,
            "bm25": "Qdrant/bm25",
            "language": self.settings.bm25_language,
            "bm25_avg_len": 256,
            "bm25_k": 1.2,
            "bm25_b": 0.75,
            "lexical": lexical_identity(
                self.settings.bm25_mode,
                self.settings.bm25_language,
                self.settings.thai_dictionary,
            ),
        }
        fingerprint = hashlib.sha256(
            json.dumps([config, documents], ensure_ascii=False).encode()
        ).hexdigest()
        previous = (
            json.loads(self.manifest_path.read_text())
            if self.manifest_path.exists()
            else None
        )
        if (
            previous
            and previous.get("qdrant_fingerprint", previous["fingerprint"])
            == fingerprint
        ):
            collection = previous["collection"]
            if (
                self.qdrant.collection_exists(collection)
                and self.qdrant.count(collection, exact=True).count
                == previous["chunks"]
            ):
                manifest = {
                    key: previous[key]
                    for key in ("collection", "chunks", "articles", "config")
                }
                manifest["fingerprint"] = fingerprint
                manifest = await self.publish_snapshot(
                    manifest, previous, records, workspace
                )
                self.progress(
                    f"[ingestion] Completed: unchanged; reused {previous['chunks']} chunks from {len(documents)} articles."
                )
                return manifest | {"reused": True}

        chunks = []
        for source, text in documents:
            parts = list(
                chunk_text(text, self.settings.chunk_chars, self.settings.overlap_chars)
            )
            self.progress(f"[ingestion] Processing {source}: {len(parts)} chunks")
            for i, (start, end, content) in enumerate(parts):
                chunks.append(
                    {
                        "source": source,
                        **identities[source],
                        "chunk_index": i,
                        "text": content,
                        "char_start": start,
                        "char_end": end,
                        "line_start": text.count("\n", 0, start) + 1,
                        "line_end": text.count("\n", 0, end) + 1,
                    }
                )

        # Publish a whole-corpus snapshot only after all batches succeed. This is
        # deliberately simpler than maintaining incremental per-document mutations.
        collection = f"articles_{uuid.uuid4().hex}"
        published = False
        try:
            sparse_encoder = await asyncio.to_thread(self.sparse_encoder)
            dimension = None
            indexed = 0
            source_positions = {}
            for offset in range(0, len(chunks), self.settings.batch_size):
                batch = chunks[offset : offset + self.settings.batch_size]
                embedded = await self.embed_chunks(batch)
                batch = [chunk for chunk, vector in embedded]
                dense = [vector for chunk, vector in embedded]
                texts = [chunk["text"] for chunk in batch]
                sparse = await asyncio.to_thread(
                    lambda texts=texts: list(sparse_encoder.embed(texts))
                )
                if len(sparse) != len(batch):
                    raise ValueError(
                        "BM25 encoder returned the wrong number of vectors"
                    )
                if dimension is None:
                    dimension = len(dense[0])
                    self.qdrant.create_collection(
                        collection,
                        vectors_config={
                            "dense": models.VectorParams(
                                size=dimension, distance=models.Distance.COSINE
                            )
                        },
                        sparse_vectors_config={
                            "bm25": models.SparseVectorParams(
                                modifier=models.Modifier.IDF
                            )
                        },
                    )
                if any(len(v) != dimension for v in dense):
                    raise ValueError("Embedding dimension changed during ingestion")
                points = []
                for chunk, vector, lexical in zip(batch, dense, sparse, strict=True):
                    chunk["chunk_index"] = source_positions.get(chunk["source"], 0)
                    source_positions[chunk["source"]] = chunk["chunk_index"] + 1
                    chunk_id = str(
                        uuid.uuid5(
                            uuid.NAMESPACE_URL,
                            f"{fingerprint}:{chunk['source']}:{chunk['chunk_index']}",
                        )
                    )
                    points.append(
                        models.PointStruct(
                            id=chunk_id,
                            payload=chunk,
                            vector={
                                "dense": vector,
                                "bm25": models.SparseVector(
                                    indices=lexical.indices.tolist(),
                                    values=lexical.values.tolist(),
                                ),
                            },
                        )
                    )
                self.qdrant.upsert(collection, points, wait=True)
                indexed += len(batch)
                self.progress(
                    f"[ingestion] Processed {min(offset + self.settings.batch_size, len(chunks))}/{len(chunks)} "
                    f"initial chunks; indexed {indexed} final chunks"
                )
            if self.qdrant.count(collection, exact=True).count != indexed:
                raise RuntimeError("Indexed chunk count did not match expected count")
            manifest = {
                "collection": collection,
                "fingerprint": fingerprint,
                "chunks": indexed,
                "articles": len(documents),
                "config": config,
            }
            manifest = await self.publish_snapshot(
                manifest, previous, records, workspace
            )
            published = True
            retained_path = self.settings.state / "previous-index.json"
            retained = (
                json.loads(retained_path.read_text()) if retained_path.exists() else {}
            )
            if (
                previous
                and previous["collection"] != retained.get("collection")
                and self.settings.temporal_mode == "off"
                and not previous.get("temporal")
                and self.qdrant.collection_exists(previous["collection"])
            ):
                # This is our previous derived snapshot, not an external collection.
                try:
                    self.qdrant.delete_collection(previous["collection"])
                except Exception:
                    self.logger.warning(
                        "[ingestion] Old snapshot cleanup deferred.",
                        exc_info=True,
                        extra={
                            "event": "snapshot_cleanup_error",
                            "console": True,
                            "stderr": True,
                        },
                    )
            self.progress(
                f"[ingestion] Completed: {len(documents)} articles, {indexed} chunks; dense + BM25 ready."
            )
            return manifest | {"reused": False}
        finally:
            if not published:
                with suppress(Exception):
                    # Cancellation/fsync failure after replace must never delete
                    # the collection selected by the publication point.
                    active = (
                        json.loads(self.manifest_path.read_text())
                        if self.manifest_path.exists()
                        else {}
                    )
                    if active.get(
                        "collection"
                    ) != collection and self.qdrant.collection_exists(collection):
                        self.qdrant.delete_collection(collection)

    def collection_chunks(self, collection):
        chunks, offset = [], None
        while True:
            records, offset = self.qdrant.scroll(
                collection, offset=offset, limit=256, with_payload=True
            )
            chunks.extend(self.result(point) for point in records)
            if offset is None:
                break
        return sorted(chunks, key=lambda c: (c["source"], c["chunk_index"]))

    async def publish_snapshot(
        self, manifest, previous, records, workspace, *, defer_graph=None
    ):
        from .documents import atomic_json, canonical, digest

        adapter = catalog = None
        qdrant_fingerprint = manifest["fingerprint"]
        try:
            if self.settings.temporal_mode != "off":
                from .temporal_ingestion import prepare_generation

                temporal, catalog, adapter, reused = await prepare_generation(
                    self,
                    manifest,
                    previous,
                    records,
                    workspace,
                    defer=self.background_graph if defer_graph is None else defer_graph,
                )
                manifest = manifest | {
                    "format": 3,
                    "qdrant_fingerprint": qdrant_fingerprint,
                    "temporal": temporal,
                    "fingerprint": digest(
                        canonical(
                            [
                                qdrant_fingerprint,
                                temporal.get("graph_fingerprint") or "unavailable",
                                self.settings.temporal_mode,
                                temporal["status"],
                                1,
                            ]
                        )
                    ),
                }
                self.logger.info(
                    "Temporal generation prepared.",
                    extra={
                        "event": "temporal_reused" if reused else "temporal_build",
                        "data": {
                            "status": temporal["status"],
                            "episodes": temporal["episodes"],
                        },
                    },
                )
            # Keep a coherent prior pair. Repeated optional outages must not
            # overwrite it with another Qdrant-only generation.
            if (
                previous
                and previous != manifest
                and (
                    previous.get("temporal", {}).get("status") == "ready"
                    or (
                        not previous.get("temporal")
                        and self.settings.temporal_mode != "off"
                    )
                )
            ):
                atomic_json(self.settings.state / "previous-index.json", previous)
            if previous != manifest:
                atomic_json(self.manifest_path, manifest)
            old_adapter = self.temporal_adapter
            self.manifest, self.temporal_catalog, self.temporal_adapter = (
                manifest,
                catalog,
                adapter,
            )
            adapter = None
            if old_adapter:
                try:
                    await old_adapter.close()
                except Exception:  # noqa: BLE001 -- Cleanup cannot undo an already published generation.
                    self.logger.warning(
                        "Prior graph client cleanup deferred.",
                        extra={"event": "temporal_cleanup_error"},
                    )
            if catalog and catalog.get("status") == "pending":
                self.graph_build_status = "pending"
                # The same store remains the sole embedded-Qdrant owner. Restart
                # resumes persisted request checkpoints; no subprocess opens it.
                base = dict(manifest, fingerprint=qdrant_fingerprint)
                self.graph_task = asyncio.create_task(
                    self._enrich_graph(base, manifest, deepcopy(records), workspace)
                )
            return manifest
        except BaseException:
            if adapter:
                await adapter.close()
            raise

    async def _enrich_graph(self, manifest, previous, records, workspace):
        self.graph_build_status = "building"
        try:
            await self.publish_snapshot(
                manifest, previous, records, workspace, defer_graph=False
            )
            self.graph_build_status = "ready" if self.temporal_adapter else "failed"
        except asyncio.CancelledError:
            self.graph_build_status = "pending"
            raise
        except Exception as error:  # noqa: BLE001 -- Graph enrichment cannot take down ordinary retrieval.
            self.graph_build_status = "failed"
            self.logger.warning(
                "Graph enrichment failed; ordinary retrieval remains available. Completed graph jobs will be reused on restart.",
                extra={
                    "event": "temporal_background_failed",
                    "data": {"error_type": type(error).__name__},
                },
            )

    async def wait_for_graph(self):
        if self.graph_task:
            await self.graph_task

    def active_manifest(self):
        """Return the published state or fail before any retrieval operation."""
        if self.manifest is None:
            raise RuntimeError("Run ingest_articles before retrieval")
        return self.manifest

    def active(self):
        return self.active_manifest()["collection"]

    @staticmethod
    def result(point):
        payload = point.payload or {}
        return {"chunk_id": str(point.id), **payload}

    async def search(
        self,
        query: str,
        limit: int = 4,
        *,
        chunk_ids=None,
        document_ids=None,
        bm25_only=False,
    ):
        if not query.strip() or len(query) > 4000 or not 1 <= limit <= 8:
            raise ValueError(
                "Require a nonempty query <= 4000 characters and limit 1..8"
            )
        manifest = self.active_manifest()
        collection = manifest["collection"]
        if manifest["config"].get("lexical") != lexical_identity(
            self.settings.bm25_mode,
            self.settings.bm25_language,
            self.settings.thai_dictionary,
        ):
            raise RuntimeError(
                "Lexical settings changed; rebuild the index before searching."
            )
        warning = None
        conditions = []
        if chunk_ids is not None:
            conditions.append(models.HasIdCondition(has_id=chunk_ids))
        if document_ids is not None:
            if not isinstance(document_ids, list) or len(document_ids) > 100:
                raise ValueError(
                    "document_ids must be a list of at most 100 document UUIDs"
                )
            for identifier in document_ids:
                try:
                    uuid.UUID(identifier)
                except (ValueError, TypeError, AttributeError):
                    raise ValueError(
                        "document_ids must contain exact document UUIDs returned by active search/read tools. "
                        "Do not use placeholders or filenames. For unrestricted corpus search, "
                        "set document_ids to JSON null; [] selects no documents. "
                        "For scoped or historical searches, discover admissible document IDs first."
                    ) from None
            if not document_ids:
                return {
                    "status": "empty",
                    "query": query,
                    "chunks": [],
                    "retrieval": "document filter",
                    "message": "document_ids=[] explicitly selects no documents. Use JSON null only for an unrestricted corpus search; for scoped/historical search, obtain admissible IDs from document discovery first.",
                }
            conditions.append(
                models.FieldCondition(
                    key="document_id", match=models.MatchAny(any=document_ids)
                )
            )
        scope_filter = models.Filter(must=conditions) if conditions else None
        try:
            if bm25_only:
                dense = None
                warning = "Local BM25 search leads only; temporal availability must be checked separately."
            else:
                dense = (await self.embeddings([query], query=True))[0]
        except APIConnectionError as error:
            dense = None
            warning = (
                f"Query embedding failed ({type(error).__name__}); using local BM25 "
                "keyword search only. Semantic and cross-language matching are unavailable. "
                "Rephrasing the query will not repair the embedding service."
            )
            self.logger.warning(
                warning,
                extra={
                    "event": "search_degraded",
                    "console": True,
                    "data": {
                        "stage": "query_embedding",
                        "error_type": type(error).__name__,
                    },
                },
            )
        encoder = await asyncio.to_thread(self.sparse_encoder)
        sparse = await asyncio.to_thread(lambda: next(iter(encoder.query_embed(query))))
        sparse_query = models.SparseVector(
            indices=sparse.indices.tolist(), values=sparse.values.tolist()
        )
        if dense is None:
            hits = self.qdrant.query_points(
                collection,
                query=sparse_query,
                using="bm25",
                limit=limit,
                score_threshold=0.000001,
                with_payload=True,
                query_filter=scope_filter,
            ).points
        else:
            hits = self.qdrant.query_points(
                collection,
                prefetch=[
                    models.Prefetch(
                        query=dense, using="dense", limit=40, filter=scope_filter
                    ),
                    models.Prefetch(
                        query=sparse_query,
                        using="bm25",
                        limit=40,
                        filter=scope_filter,
                    ),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                limit=limit,
                with_payload=True,
                query_filter=scope_filter,
            ).points
        result = {
            "status": "degraded" if warning else ("ok" if hits else "empty"),
            "query": query,
            "retrieval": "BM25 only" if warning else "dense + BM25, Qdrant RRF",
            "chunks": [
                self.result(p) | {("bm25_score" if warning else "rrf_score"): p.score}
                for p in hits
            ],
        }
        if warning:
            result["warning"] = warning
        if self.temporal_catalog is not None and self.settings.graph_event_enrichment:
            for chunk in result["chunks"]:
                chunk["events"] = list(
                    dict.fromkeys(
                        m["event_id"]
                        for m in self.temporal_catalog["mentions"]
                        if chunk["chunk_id"]
                        in m.get("support_chunk_ids", [m["chunk_id"]])
                    )
                )[:20]
                chunk["event_candidates"] = [
                    {
                        "event_id": m["event_id"],
                        "certainty": "accepted",
                        "description": m["description"][:200],
                    }
                    for m in self.temporal_catalog["mentions"]
                    if chunk["chunk_id"] in m.get("support_chunk_ids", [m["chunk_id"]])
                ][:2]
            result["temporal_available"] = self.temporal_adapter is not None
        return result

    def read_chunk(self, chunk_id: str, neighbors: int = 1):
        if not 0 <= neighbors <= 2:
            raise ValueError("neighbors must be 0..2")
        uuid.UUID(chunk_id)
        collection = self.active()
        points = self.qdrant.retrieve(collection, ids=[chunk_id], with_payload=True)
        if not points:
            return {"status": "empty", "chunks": []}
        payload = points[0].payload
        if payload is None:
            raise ValueError(f"Missing payload for article chunk {chunk_id}")
        records, _ = self.qdrant.scroll(
            collection,
            scroll_filter=models.Filter(
                must=[
                    models.FieldCondition(
                        key="source", match=models.MatchValue(value=payload["source"])
                    ),
                    models.FieldCondition(
                        key="chunk_index",
                        range=models.Range(
                            gte=payload["chunk_index"] - neighbors,
                            lte=payload["chunk_index"] + neighbors,
                        ),
                    ),
                ]
            ),
            limit=5,
            with_payload=True,
        )

        def chunk_index(point: models.Record):
            if point.payload is None:
                raise ValueError(f"Missing payload for article chunk {point.id}")
            return point.payload["chunk_index"]

        result = {
            "status": "ok",
            "chunks": [self.result(p) for p in sorted(records, key=chunk_index)],
        }
        return result

    async def close(self):
        try:
            if self.graph_task and not self.graph_task.done():
                self.graph_task.cancel()
                with suppress(asyncio.CancelledError):
                    await self.graph_task
            if self.temporal_adapter:
                await self.temporal_adapter.close()
        finally:
            try:
                self.qdrant.close()
            finally:
                await self.dense.close()

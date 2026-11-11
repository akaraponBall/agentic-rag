"""Paired main-agent evaluation against an existing, immutable index snapshot.

Never calls ingestion. The production Qdrant lock is honored while copying a
consistent SQLite snapshot; all runtime caches and sessions live in temporary
state. The published FalkorDB generation is only opened, verified, and queried.
"""

import argparse
import asyncio
import hashlib
import json
import logging
import os
import shutil
import sqlite3
import tempfile
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import portalocker
from agents import (
    Agent,
    ModelSettings,
    RunConfig,
    Runner,
    SQLiteSession,
    set_trace_processors,
    set_tracing_disabled,
)
from openai import AsyncOpenAI
from openai.types.shared import Reasoning

from agent_with_tools.cli import Diagnostics, tool_payload
from agent_with_tools.config import Settings
from agent_with_tools.documents import load_catalog
from agent_with_tools.model import ModelCaller
from agent_with_tools.observability import redact_value
from agent_with_tools.prompts import INSTRUCTIONS
from agent_with_tools.store import KnowledgeStore
from agent_with_tools.temporal import TemporalAdapter
from agent_with_tools.tools import (
    get_document_relationships,
    get_event_timeline,
    read_article_chunk,
    read_document,
    search_articles,
    search_document_graph,
    search_temporal_documents,
)

BASELINE_TOOLS = [search_articles, read_article_chunk]
GRAPH_TOOLS = BASELINE_TOOLS + [
    search_document_graph,
    get_document_relationships,
    read_document,
    search_temporal_documents,
    get_event_timeline,
]


def sha256(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def arm_order(index: int) -> tuple[str, str]:
    return ("baseline", "graph") if index % 2 == 0 else ("graph", "baseline")


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def snapshot_state(source: Path, destination: Path) -> dict:
    """Copy while holding exactly the exclusive lock used by embedded Qdrant."""
    lock_path = source / "qdrant" / ".lock"
    with lock_path.open("r+") as lock:
        portalocker.lock(
            lock, portalocker.LockFlags.EXCLUSIVE | portalocker.LockFlags.NON_BLOCKING
        )
        try:
            manifest_bytes = (source / "index.json").read_bytes()
            manifest = json.loads(manifest_bytes)
            temporal = manifest.get("temporal", {})
            if temporal.get("status") != "ready":
                raise ValueError(
                    "A published ready graph is required; no rebuild allowed"
                )
            destination.mkdir(parents=True, exist_ok=True)
            (destination / "index.json").write_bytes(manifest_bytes)
            catalog_path = Path(temporal["catalog_path"])
            if catalog_path.is_absolute() or ".." in catalog_path.parts:
                raise ValueError("Catalog path escapes state directory")
            (destination / catalog_path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source / catalog_path, destination / catalog_path)
            qdrant = source / "qdrant"
            for path in qdrant.rglob("*"):
                if not path.is_file() or path.name == ".lock":
                    continue
                if path.name.endswith(("-wal", "-shm", "-journal")):
                    continue
                target = destination / "qdrant" / path.relative_to(qdrant)
                target.parent.mkdir(parents=True, exist_ok=True)
                if path.suffix == ".sqlite":
                    with (
                        sqlite3.connect(
                            path.as_uri() + "?mode=ro", uri=True
                        ) as original,
                        sqlite3.connect(target) as copied,
                    ):
                        original.backup(copied)
                else:
                    shutil.copy2(path, target)
            if (source / "models").exists():
                shutil.copytree(source / "models", destination / "models")
            if (source / "index.json").read_bytes() != manifest_bytes:
                raise RuntimeError("Published manifest changed during snapshot")
            return manifest
        finally:
            portalocker.unlock(lock)


def validate_sources(catalog: dict, articles: Path) -> dict[str, str]:
    """Reject stale corpus revisions rather than evaluate different documents."""
    hashes = {}
    expected = {document["source"] for document in catalog["documents"]}
    actual = {
        path.relative_to(articles).as_posix()
        for path in articles.rglob("*")
        if path.is_file()
        and path.suffix.lower() in {".md", ".markdown", ".txt"}
        and path.read_text(encoding="utf-8-sig").strip()
    }
    if actual != expected:
        raise ValueError("Article inventory differs from published graph snapshot")
    for document in catalog["documents"]:
        path = (articles / document["source"]).resolve()
        if not path.is_relative_to(articles.resolve()):
            raise ValueError("Document source escapes article directory")
        text = path.read_text(encoding="utf-8-sig")
        if text != document["text"]:
            raise ValueError(
                f"Article differs from indexed revision: {document['source']}"
            )
        hashes[document["source"]] = sha256(text.encode())
    return hashes


def validate_dataset_hashes(dataset: Any, articles: Path) -> None:
    """Validate frozen raw article bytes independently of normalized index text."""
    if not isinstance(dataset, dict) or not dataset.get("article_sha256"):
        raise ValueError("Dataset must include frozen article_sha256")
    for name, expected in dataset["article_sha256"].items():
        relative = Path(name)
        if relative.parts and relative.parts[0] == "articles":
            relative = Path(*relative.parts[1:])
        path = (articles / relative).resolve()
        if not path.is_relative_to(articles.resolve()):
            raise ValueError("Dataset source escapes article directory")
        if sha256(path.read_bytes()) != expected:
            raise ValueError(f"Dataset article hash mismatch: {name}")


class EvaluationDiagnostics(Diagnostics):
    """Retain exact evidence and latency while preserving production limits."""

    def __init__(self, logger, settings, tool_schemas):
        super().__init__(logger, settings, tool_schemas)
        self.events: list[dict[str, Any]] = []
        self.pending: dict[str, dict[str, Any]] = {}
        self.usage = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        self.llm_started = 0.0
        self.model_seconds = 0.0

    async def on_llm_start(self, context, agent, system_prompt, input_items):
        await super().on_llm_start(context, agent, system_prompt, input_items)
        self.llm_started = time.perf_counter()

    async def on_llm_end(self, context, agent, response):
        self.model_seconds += time.perf_counter() - self.llm_started
        await super().on_llm_end(context, agent, response)
        for key in self.usage:
            self.usage[key] += getattr(response.usage, key)

    async def on_tool_start(self, context, agent, tool):
        await super().on_tool_start(context, agent, tool)
        identifier = str(getattr(context, "tool_call_id", tool.name))
        arguments = getattr(context, "tool_arguments", None)
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                pass
        self.pending[identifier] = {
            "name": tool.name,
            "arguments": arguments,
            "started_at": utc_now(),
            "clock_start": time.perf_counter(),
        }

    async def on_tool_end(self, context, agent, tool, result):
        identifier = str(getattr(context, "tool_call_id", tool.name))
        event = self.pending.pop(identifier)
        event["duration_seconds"] = time.perf_counter() - event.pop("clock_start")
        try:
            event["result"] = tool_payload(result)
        except (ValueError, TypeError):
            event["result"] = str(result)
        self.events.append(event)
        await super().on_tool_end(context, agent, tool, result)


def safe_configuration(settings: Settings) -> dict:
    names = (
        "model",
        "embedding_model",
        "reasoning_effort",
        "context_tokens",
        "output_tokens",
        "max_turns",
        "max_tool_calls",
        "timeout",
        "bm25_mode",
        "bm25_language",
        "search_embedding_timeout",
        "graph_event_enrichment",
        "graph_query_timeout",
    )
    return {name: getattr(settings, name) for name in names}


async def evaluate_turn(case, arm, agent, store, logger, settings) -> dict:
    tools = BASELINE_TOOLS if arm == "baseline" else GRAPH_TOOLS
    schemas = [
        {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.params_json_schema,
        }
        for tool in tools
    ]
    diagnostics = EvaluationDiagnostics(logger, settings, schemas)
    session = SQLiteSession(f"evaluation-{case['id']}-{arm}")
    record = {
        "id": case["id"],
        "arm": arm,
        "question": case["question"],
        "started_at": utc_now(),
        "status": "failed",
        "answer": None,
    }
    started = time.perf_counter()
    try:
        async with asyncio.timeout(settings.timeout):
            result = await Runner.run(
                agent,
                case["question"],
                context=store,
                session=session,
                hooks=diagnostics,
                max_turns=settings.max_turns,
                run_config=RunConfig(tracing_disabled=True),
            )
        record.update(status="completed", answer=str(result.final_output))
    except Exception as error:  # noqa: BLE001 -- Preserve bounded failed turns for scoring.
        # Provider exception strings may contain credentials or request payloads.
        record["error_type"] = type(error).__name__
    finally:
        record.update(
            duration_seconds=time.perf_counter() - started,
            finished_at=utc_now(),
            model_calls=diagnostics.model_calls,
            tool_calls=diagnostics.tool_calls,
            model_seconds=diagnostics.model_seconds,
            usage=diagnostics.usage,
            tool_events=diagnostics.events,
            unfinished_tools=[
                {key: value for key, value in event.items() if key != "clock_start"}
                for event in diagnostics.pending.values()
            ],
        )
        session.close()
    return record


async def run(args) -> None:
    settings = Settings.load()
    set_tracing_disabled(True)
    set_trace_processors([])
    os.environ["GRAPHITI_TELEMETRY_ENABLED"] = "false"
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    dataset_bytes = args.dataset.read_bytes()
    dataset = json.loads(dataset_bytes)
    validate_dataset_hashes(dataset, settings.articles)
    cases = dataset["cases"] if isinstance(dataset, dict) else dataset
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Evaluation question IDs must be unique")
    results_path = output / "results.jsonl"
    metadata_path = output / "metadata.json"
    previous = []
    if results_path.exists():
        if not args.resume:
            raise ValueError("Results already exist; use a new output or --resume")
        previous = [json.loads(line) for line in results_path.read_text().splitlines()]
        metadata = json.loads(metadata_path.read_text())
        if metadata["dataset_sha256"] != sha256(dataset_bytes):
            raise ValueError("Cannot resume with a changed evaluation dataset")
        if metadata["configuration"] != safe_configuration(settings):
            raise ValueError("Cannot resume with changed model or execution settings")
    logger = logging.getLogger("main-agent-evaluation")
    logger.handlers = [logging.NullHandler()]
    logger.propagate = False
    secrets = (
        settings.api_key,
        settings.embedding_key,
        settings.falkordb_username,
        settings.falkordb_password,
        os.getenv("LANGFUSE_PUBLIC_KEY"),
        os.getenv("LANGFUSE_SECRET_KEY"),
    )
    with tempfile.TemporaryDirectory(prefix="main-agent-comparison-") as temporary:
        state = Path(temporary) / "state"
        manifest = snapshot_state(settings.state, state)
        isolated = replace(settings, state=state, temporal_mode="required")
        store = KnowledgeStore(isolated, logger)
        try:
            store.manifest = manifest
            chunks = store.collection_chunks(manifest["collection"])
            if len(chunks) != manifest["chunks"]:
                raise ValueError("Qdrant chunk count differs from published manifest")
            temporal = manifest["temporal"]
            catalog = load_catalog(state, temporal, chunks)
            sources = validate_sources(catalog, settings.articles)
            if previous and (
                metadata["source_sha256"] != sources
                or metadata["qdrant_fingerprint"] != manifest["qdrant_fingerprint"]
                or metadata["graph_generation"] != temporal["generation_id"]
            ):
                raise ValueError(
                    "Cannot resume with a different corpus or graph snapshot"
                )
            vectors = store.qdrant.get_collection(
                manifest["collection"]
            ).config.params.vectors
            if not isinstance(vectors, dict) or "dense" not in vectors:
                raise ValueError("Published collection must have named dense vectors")
            dimension = vectors["dense"].size
            adapter = TemporalAdapter(
                isolated,
                temporal["graph_name"],
                catalog["workspace"],
                catalog["generation_id"],
                dimension,
            )
            store.temporal_adapter = adapter
            store.temporal_catalog = catalog
            async with asyncio.timeout(settings.graph_query_timeout * 4):
                await adapter.open()
                await adapter.health()
                await adapter.verify_catalog(catalog)
            # Warm local lexical resources outside measured turns, no model queries.
            await asyncio.to_thread(store.sparse_encoder)
            original_created = metadata["created_at"] if previous else utc_now()
            resumptions = metadata.get("resumptions", []) if previous else []
            if previous:
                resumptions.append({"at": utc_now(), "existing_records": len(previous)})
            metadata = {
                "created_at": original_created,
                "resumptions": resumptions,
                "dataset_sha256": sha256(dataset_bytes),
                "source_sha256": sources,
                "configuration": safe_configuration(settings),
                "qdrant_fingerprint": manifest["qdrant_fingerprint"],
                "graph_generation": temporal["generation_id"],
                "graph_relationships": len(catalog.get("relationships", [])),
                "graph_warnings": catalog.get("warnings", []),
                "relationship_coverage": catalog.get("relationship_coverage", {}),
                "instructions_sha256": sha256(INSTRUCTIONS.encode()),
                "tools": {
                    "baseline": [t.name for t in BASELINE_TOOLS],
                    "graph": [t.name for t in GRAPH_TOOLS],
                },
                "policy": "Same production prompt/model/limits, no MCP or web, fresh memory per turn; alternating arm order; startup excluded; no ingestion or graph writes.",
                "resumed_records": len(previous),
            }
            write_json(metadata_path, metadata)
            completed = {(row["id"], row["arm"]) for row in previous}
            async with AsyncOpenAI(
                base_url=settings.endpoint,
                api_key=settings.api_key,
                timeout=60,
                max_retries=1,
            ) as client:
                model = ModelCaller(settings.model, client, logger)
                agents = {
                    arm: Agent[KnowledgeStore](
                        name="local assistant",
                        instructions=INSTRUCTIONS,
                        model=model,
                        model_settings=ModelSettings(
                            max_tokens=settings.output_tokens,
                            parallel_tool_calls=False,
                            reasoning=Reasoning(effort=settings.reasoning_effort)
                            if settings.reasoning_effort is not None
                            else None,
                        ),
                        tools=list(tools),
                    )
                    for arm, tools in (
                        ("baseline", BASELINE_TOOLS),
                        ("graph", GRAPH_TOOLS),
                    )
                }
                with results_path.open("a", encoding="utf-8") as stream:
                    for index, case in enumerate(cases):
                        for arm in arm_order(index):
                            if (case["id"], arm) in completed:
                                continue
                            print(f"{utc_now()} START {case['id']} {arm}", flush=True)
                            row = await evaluate_turn(
                                case, arm, agents[arm], store, logger, isolated
                            )
                            row["model_api"] = (
                                "chat_completions"
                                if model.active is model.chat
                                else "responses"
                            )
                            row = redact_value(row, secrets)
                            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                            stream.flush()
                            os.fsync(stream.fileno())
                            print(
                                f"{utc_now()} END {case['id']} {arm}: {row['status']} {row['duration_seconds']:.2f}s, {row['tool_calls']} tools",
                                flush=True,
                            )
        finally:
            await store.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()

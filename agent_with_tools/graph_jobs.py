"""Durable, content-addressed graph jobs; the embedded store owns the writer lock.

Only validated results are reusable. An interrupted running job is retried on the
next ingestion; completed jobs are checkpoints, independent of graph generations.
Payloads stay here, never in high-level JSONL diagnostics.
"""

import asyncio
import json
import sqlite3
from time import perf_counter
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from .documents import canonical, digest
from .temporal import TemporalModelError


def endpoint_identity(value):
    url = urlsplit(value)
    host = url.hostname or ""
    if ":" in host:
        host = "[" + host + "]"
    if url.port:
        host += ":" + str(url.port)
    return urlunsplit((url.scheme, host, url.path, "", ""))


def model_identity(settings):
    return {
        "endpoint": endpoint_identity(settings.endpoint),
        "model": settings.model,
        "deployment": settings.graph_deployment_revision,
        "format": settings.graph_structured_output,
        "tokens": settings.graph_llm_max_tokens,
        "context": settings.context_tokens,
        "reasoning": settings.graph_reasoning_effort,
    }


class GraphJobs:
    def __init__(self, settings):
        settings.state.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(settings.state / "graph_jobs.sqlite3")
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS jobs ("
            "key TEXT PRIMARY KEY, stage TEXT NOT NULL, state TEXT NOT NULL, "
            "result TEXT, attempts INTEGER NOT NULL DEFAULT 0, "
            "duration_seconds REAL NOT NULL DEFAULT 0, error_code TEXT)"
        )
        self.db.commit()
        self.identity = model_identity(settings)
        self.semaphore = asyncio.Semaphore(settings.graph_concurrency)
        self.locks = {}
        self.metrics: dict[str, Any] = {
            "cache_hits": 0,
            "calls": 0,
            "retries": 0,
            "seconds": 0.0,
            "stages": {},
        }

    async def extract(self, adapter, schema, instruction, data, validate, stage):
        key = digest(
            canonical(
                [1, stage, self.identity, schema.model_json_schema(), instruction, data]
            )
        )
        async with self.locks.setdefault(key, asyncio.Lock()):
            return await self._extract(
                key, adapter, schema, instruction, data, validate, stage
            )

    async def _extract(self, key, adapter, schema, instruction, data, validate, stage):
        cached = self.db.execute(
            "SELECT result FROM jobs WHERE key=? AND state='done'", (key,)
        ).fetchone()
        if cached:
            try:
                result = schema.model_validate(json.loads(cached[0]))
                validate(result)
            except (ValueError, KeyError, TypeError):
                # Invalid cache data never authorizes graph evidence.
                pass
            else:
                self.metrics["cache_hits"] += 1
                return result
        async with self.semaphore:
            for attempt in range(2):
                self.db.execute(
                    "INSERT INTO jobs(key,stage,state,attempts) VALUES(?,?,'running',1) "
                    "ON CONFLICT(key) DO UPDATE SET state='running', result=NULL, "
                    "attempts=attempts+1, error_code=NULL",
                    (key, stage),
                )
                self.db.commit()
                started = perf_counter()
                self.metrics["calls"] += 1
                self.metrics["retries"] += int(attempt > 0)
                try:
                    repair = (
                        " Your previous response selected a nonexistent evidence ID. "
                        "Return only the explicit evidence IDs supplied, or omit unsupported findings."
                        if attempt
                        else ""
                    )
                    result = await adapter.extract(schema, instruction + repair, data)
                    validate(result)
                except BaseException as error:
                    code = (
                        error.code
                        if isinstance(error, TemporalModelError)
                        else type(error).__name__
                    )
                    self.db.execute(
                        "UPDATE jobs SET state='failed', error_code=? WHERE key=?",
                        (code, key),
                    )
                    self.db.commit()
                    if (
                        isinstance(error, TemporalModelError)
                        and error.code == "invalid_evidence_id"
                    ):
                        error.diagnostics["attempt"] = attempt + 1
                        if not attempt:
                            continue
                    raise
                else:
                    self.db.execute(
                        "UPDATE jobs SET state='done', result=?, error_code=NULL WHERE key=?",
                        (canonical(result.model_dump(mode="json")), key),
                    )
                    self.db.commit()
                    return result
                finally:
                    elapsed = perf_counter() - started
                    self.metrics["seconds"] += elapsed
                    stage_metrics = self.metrics["stages"].setdefault(
                        stage, {"calls": 0, "seconds": 0.0}
                    )
                    stage_metrics["calls"] += 1
                    stage_metrics["seconds"] += elapsed
                    self.db.execute(
                        "UPDATE jobs SET duration_seconds=duration_seconds+? WHERE key=?",
                        (elapsed, key),
                    )
                    self.db.commit()

    def close(self):
        self.db.close()

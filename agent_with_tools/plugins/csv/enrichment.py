"""Optional single-worker bilingual discovery pilot. Rows never enter the profile."""

import asyncio
import json
import time
from contextlib import asynccontextmanager

from pydantic import BaseModel, ConfigDict, Field

from ...prompts import CSV_ENRICHMENT_INSTRUCTIONS
from .catalog import REVISION


class Terms(BaseModel):
    model_config = ConfigDict(extra="forbid")
    description: str = Field(min_length=1, max_length=300)
    english: list[str] = Field(min_length=1, max_length=8)
    thai: list[str] = Field(min_length=1, max_length=8)
    columns: list[str] = Field(min_length=1, max_length=16)


def validate_terms(content, columns):
    import re

    terms = Terms.model_validate_json(content)
    if not set(terms.columns) <= {c["id"] for c in columns}:
        raise ValueError("Unknown enrichment column.")
    for aliases, alphabet in [(terms.english, "[A-Za-z]"), (terms.thai, "[ก-๙]")]:
        if any(len(term) > 80 or not re.search(alphabet, term) for term in aliases):
            raise ValueError("Invalid bilingual alias.")
    return terms.model_dump()


async def enrich(catalog, client, model, logger):
    while True:
        with catalog.connect(readonly=True) as db:
            job = db.execute(
                """SELECT e.version,f.path,v.columns,e.attempts FROM enrichments e
                JOIN versions v ON v.id=e.version JOIN files f ON f.current_version=v.id
                JOIN access a ON a.file_id=f.id WHERE a.principal=?
                AND f.id IN (SELECT value FROM json_each(?))
                AND e.revision=? AND e.terms IS NULL AND e.attempts<3
                ORDER BY e.attempts,f.path LIMIT 1""",
                (catalog.principal, json.dumps(catalog.scanned), REVISION),
            ).fetchone()
        if not job:
            return
        version, path, encoded_columns, attempts = job
        columns = json.loads(encoded_columns)
        profile = {
            "filename": path,
            "columns": [{k: c[k] for k in ("id", "header", "type")} for c in columns],
        }
        start = time.monotonic()
        terms = tokens = None
        try:
            async with asyncio.timeout(30):
                response = await client.chat.completions.create(
                    model=model,
                    messages=[
                        {
                            "role": "system",
                            "content": f"{CSV_ENRICHMENT_INSTRUCTIONS} {json.dumps(Terms.model_json_schema())}",
                        },
                        {
                            "role": "user",
                            "content": json.dumps(profile, ensure_ascii=False),
                        },
                    ],
                    max_tokens=512,
                    response_format={"type": "json_object"},
                )
            tokens = response.usage.total_tokens if response.usage else None
            terms = validate_terms(response.choices[0].message.content, columns)
        except Exception as error:  # noqa: BLE001 - isolate a failed model job
            logger.warning("CSV enrichment attempt failed (%s).", type(error).__name__)
        with catalog.connect() as db:
            updated = db.execute(
                """UPDATE enrichments SET attempts=attempts+1, terms=?,
                       tokens=coalesce(tokens,0)+coalesce(?,0)
                   WHERE version=? AND revision=? AND attempts=? AND terms IS NULL""",
                (
                    json.dumps(terms) if terms else None,
                    tokens,
                    version,
                    REVISION,
                    attempts,
                ),
            ).rowcount
        if updated:
            logger.info(
                "CSV enrichment attempt.",
                extra={
                    "event": "csv_enrichment",
                    "data": {
                        "version": str(version),
                        "seconds": time.monotonic() - start,
                        "tokens": tokens,
                        "completed": bool(terms),
                    },
                },
            )
        await asyncio.sleep(0)


@asynccontextmanager
async def csv_worker(catalog, client, settings, logger):
    task = None
    if catalog and catalog.aliases:
        task = asyncio.create_task(enrich(catalog, client, settings.model, logger))
    try:
        yield
    finally:
        if task:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            except Exception as error:  # noqa: BLE001 - background enrichment is optional
                logger.warning("CSV enrichment stopped (%s).", type(error).__name__)

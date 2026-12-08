"""CSV tools: owns catalog preparation, the enrichment worker and the access scope."""

import asyncio
from contextlib import asynccontextmanager, nullcontext

from ...harness.plugins import Loaded
from ...prompts import CSV_INSTRUCTIONS
from ...structured.catalog import Catalog, catalog_path, csv_root, scan
from ...structured.enrichment import csv_worker
from ...structured.tools import TOOLS


def state_dir(settings, principal):
    if not scan(csv_root(settings)):
        return None
    path = catalog_path(settings.state, principal).parent
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


@asynccontextmanager
async def plugin(app):
    root = csv_root(app.settings)
    paths = scan(root)
    if not paths:
        yield None
        return
    catalog = Catalog(
        root, app.principal, catalog_path(app.settings.state, app.principal)
    )
    with app.busy("Preparing CSV datasets…"):
        await asyncio.to_thread(catalog.prepare, paths, app.logger)
    # Files that all failed to import keep the scope but offer no tools.
    found = bool(await asyncio.to_thread(catalog.search, ""))

    async def scope():
        # Recompute access before loading any prior CSV results.
        return await asyncio.to_thread(catalog.scope)

    # --ingest-only exits before the agent exists, so it never enriches.
    worker = (
        nullcontext()
        if app.ingest_only
        else csv_worker(catalog, app.client, app.settings, app.logger)
    )
    async with worker:
        yield Loaded(
            catalog,
            list(TOOLS) if found else [],
            CSV_INSTRUCTIONS if found else "",
            scope,
        )

"""CSV tools: owns catalog preparation, the enrichment worker and the access scope."""

import asyncio
from contextlib import asynccontextmanager

from ...harness.plugins import Loaded
from ...prompts import CSV_INSTRUCTIONS
from ...structured.catalog import Catalog, catalog_path, csv_root, local_principal, scan
from ...structured.enrichment import csv_worker
from ...structured.tools import TOOLS


@asynccontextmanager
async def plugin(app):
    root = csv_root(app.settings)
    paths = scan(root)
    if not paths:
        yield None
        return
    principal = local_principal()
    catalog = Catalog(root, principal, catalog_path(app.settings.state, principal))
    with app.busy("Preparing CSV datasets…"):
        await asyncio.to_thread(catalog.prepare, paths, app.logger)
    # Files that all failed to import keep the scope but offer no tools.
    found = bool(await asyncio.to_thread(catalog.search, ""))

    async def scope():
        # Recompute access before loading any prior CSV results.
        return await asyncio.to_thread(catalog.scope)

    async with csv_worker(catalog, app.client, app.settings, app.logger):
        yield Loaded(
            catalog,
            list(TOOLS) if found else [],
            CSV_INSTRUCTIONS if found else "",
            scope,
        )

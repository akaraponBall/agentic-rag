"""Article search: owns the knowledge store, its startup ingestion and its close."""

from contextlib import asynccontextmanager

from agents.tool_context import ToolContext

from ...articles.store import KnowledgeStore
from ...articles.tools import ingest_articles, read_article_chunk, search_articles
from ...harness.plugins import Loaded


@asynccontextmanager
async def plugin(app):
    store = KnowledgeStore(app.settings, app.logger)
    try:
        # Invoke the decorated administration tool ourselves, before the agent
        # exists. The model only receives search/read tools during conversation.
        with app.busy("Preparing article index…"):
            manifest = await ingest_articles.on_invoke_tool(
                ToolContext(
                    context=store,
                    tool_name="ingest_articles",
                    tool_call_id="startup-ingestion",
                    tool_arguments="{}",
                ),
                "{}",
            )
        fingerprint = manifest.get("qdrant_fingerprint", manifest["fingerprint"])[:16]

        async def scope():
            return fingerprint

        yield Loaded(store, [search_articles, read_article_chunk], scope=scope)
    finally:
        await store.close()

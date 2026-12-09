import asyncio
import json

from langchain.tools import ToolRuntime, tool

from ..context import AgentContext
from ..prompts import (
    INSPECT_CSV_DESCRIPTION,
    QUERY_CSV_DESCRIPTION,
    SEARCH_CSV_DESCRIPTION,
)
from .query import Query, execute


@tool(description=SEARCH_CSV_DESCRIPTION)
async def search_csv(
    runtime: ToolRuntime[AgentContext], keywords: str, filename: str | None
):
    catalog = runtime.context.csv
    assert catalog is not None
    datasets = await asyncio.to_thread(catalog.search, keywords, filename)
    return json.dumps({"datasets": datasets}, ensure_ascii=False)


@tool(description=INSPECT_CSV_DESCRIPTION)
async def inspect_csv(runtime: ToolRuntime[AgentContext], version: str):
    catalog = runtime.context.csv
    assert catalog is not None
    schema = await asyncio.to_thread(catalog.schema, version)
    return json.dumps(schema, ensure_ascii=False)


@tool(description=QUERY_CSV_DESCRIPTION)
async def query_csv(runtime: ToolRuntime[AgentContext], version: str, query: Query):
    catalog = runtime.context.csv
    assert catalog is not None
    result = await asyncio.to_thread(execute, catalog, version, query)
    return json.dumps(result, ensure_ascii=False)


TOOLS = [search_csv, inspect_csv, query_csv]

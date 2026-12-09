import asyncio
import json

from agents import RunContextWrapper, function_tool
from agents.tool import default_tool_error_function

from ...prompts import (
    INSPECT_CSV_DESCRIPTION,
    QUERY_CSV_DESCRIPTION,
    SEARCH_CSV_DESCRIPTION,
)
from .query import Query, QueryError, execute


@function_tool(description_override=SEARCH_CSV_DESCRIPTION)
async def search_csv(ctx: RunContextWrapper, keywords: str, filename: str | None):
    # Qwen sometimes writes null as the string "None", which filters out every path.
    if filename is not None and filename.strip().lower() in {"", "none", "null"}:
        filename = None
    datasets = await asyncio.to_thread(ctx.context.csv.search, keywords, filename)
    return json.dumps({"datasets": datasets}, ensure_ascii=False)


@function_tool(description_override=INSPECT_CSV_DESCRIPTION)
async def inspect_csv(ctx: RunContextWrapper, version: str):
    schema = await asyncio.to_thread(ctx.context.csv.schema, version)
    return json.dumps(schema, ensure_ascii=False)


def query_error(ctx: RunContextWrapper, error: Exception) -> str:
    if isinstance(error, QueryError):
        return str(error)
    return default_tool_error_function(ctx, error)


@function_tool(
    description_override=QUERY_CSV_DESCRIPTION,
    strict_mode=False,
    failure_error_function=query_error,
)
async def query_csv(ctx: RunContextWrapper, version: str, query: Query):
    result = await asyncio.to_thread(execute, ctx.context.csv, version, query)
    return json.dumps(result, ensure_ascii=False)


TOOLS = [search_csv, inspect_csv, query_csv]

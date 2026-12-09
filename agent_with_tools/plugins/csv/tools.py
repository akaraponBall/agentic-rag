import asyncio
import json
from time import perf_counter

from agents import RunContextWrapper, function_tool
from agents.tool import default_tool_error_function

from .prompts import (
    INSPECT_CSV_DESCRIPTION,
    QUERY_CSV_DESCRIPTION,
    SEARCH_CSV_DESCRIPTION,
)
from .query import Query, QueryError, execute


def log_result(catalog, data):
    """Log a summary, never rows: results can hold any CSV cell."""
    if catalog.logger is not None:
        catalog.logger.info(
            "CSV tool returned.", extra={"event": "tool_result", "data": data}
        )


@function_tool(description_override=SEARCH_CSV_DESCRIPTION)
async def search_csv(ctx: RunContextWrapper, keywords: str, filename: str | None):
    # Qwen sometimes writes null as the string "None", which filters out every path.
    if filename is not None and filename.strip().lower() in {"", "none", "null"}:
        filename = None
    try:
        datasets = await asyncio.to_thread(ctx.context.csv.search, keywords, filename)
        return json.dumps({"datasets": datasets}, ensure_ascii=False)
    finally:
        log_result(ctx.context.csv, {"tool": "search_csv"})


@function_tool(description_override=INSPECT_CSV_DESCRIPTION)
async def inspect_csv(ctx: RunContextWrapper, version: str):
    try:
        schema = await asyncio.to_thread(ctx.context.csv.schema, version)
        return json.dumps(schema, ensure_ascii=False)
    finally:
        log_result(ctx.context.csv, {"tool": "inspect_csv"})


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
    started = perf_counter()
    summary = {}
    try:
        result = await asyncio.to_thread(execute, ctx.context.csv, version, query)
        summary = {
            "version": result["citation"]["version"],
            "row_count": len(result["rows"]),
            "truncated": result["truncated"],
        }
        return json.dumps(result, ensure_ascii=False)
    finally:
        data = {"tool": "query_csv", "seconds": perf_counter() - started}
        log_result(ctx.context.csv, data | summary)


TOOLS = [search_csv, inspect_csv, query_csv]

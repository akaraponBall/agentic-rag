"""Optional MCP connections for external capabilities, separate from local RAG."""

import json
from contextlib import AsyncExitStack, asynccontextmanager
from typing import TypedDict

from agents.mcp import MCPServerStdio, MCPServerStreamableHttp, ToolFilterStatic


class MCPServerOptions(TypedDict):
    name: str
    cache_tools_list: bool
    use_structured_content: bool
    client_session_timeout_seconds: float
    tool_filter: ToolFilterStatic


def activity_labels(config_path) -> dict[str, str]:
    """Progress lines that each configured server's `activity` map declares."""
    if config_path is None:
        return {}
    config = json.loads(config_path.read_text(encoding="utf-8"))
    return {
        tool: label
        for item in config["servers"]
        for tool, label in item.get("activity", {}).items()
    }


@asynccontextmanager
async def connect_mcp_servers(config_path, logger):
    async with AsyncExitStack() as stack:
        servers = []
        if config_path is not None:
            config = json.loads(config_path.read_text(encoding="utf-8"))
            for item in config["servers"]:
                name = item["name"]
                options: MCPServerOptions = {
                    "name": name,
                    "cache_tools_list": True,
                    "use_structured_content": True,
                    "client_session_timeout_seconds": 60,
                    "tool_filter": {"allowed_tool_names": item["allowed_tools"]},
                }
                if item["transport"] == "stdio":
                    server = MCPServerStdio(
                        params={
                            "command": item["command"],
                            "args": item.get("args", []),
                        },
                        **options,
                    )
                elif item["transport"] == "streamable_http":
                    server = MCPServerStreamableHttp(
                        params={"url": item["url"]}, **options
                    )
                else:
                    raise ValueError(f"Unsupported MCP transport for {name}")
                logger.info(
                    "[MCP] Connecting %s",
                    name,
                    extra={"event": "mcp_connect", "console": True},
                )
                servers.append(await stack.enter_async_context(server))
        yield servers

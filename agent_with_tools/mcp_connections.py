"""Optional MCP connections for external capabilities, separate from local RAG."""

import json
from contextlib import AsyncExitStack, asynccontextmanager

from fastmcp import Client
from fastmcp.client.elicitation import ElicitResult
from fastmcp.client.transports import StdioTransport, StreamableHttpTransport


async def decline_elicitation(*args, **kwargs):
    return ElicitResult(action="decline")


@asynccontextmanager
async def connect_mcp_servers(config_path, logger):
    async with AsyncExitStack() as stack:
        tools = []
        if config_path is not None:
            from langchain.mcp import MCPAdapter

            config = json.loads(config_path.read_text(encoding="utf-8"))
            for item in config["servers"]:
                name = item["name"]
                if item["transport"] == "stdio":
                    transport = StdioTransport(
                        command=item["command"],
                        args=item.get("args", []),
                        keep_alive=False,
                    )
                elif item["transport"] == "streamable_http":
                    transport = StreamableHttpTransport(item["url"])
                else:
                    raise ValueError(f"Unsupported MCP transport for {name}")
                logger.info(
                    "[MCP] Connecting %s",
                    name,
                    extra={"event": "mcp_connect", "console": True},
                )
                client = Client(
                    transport, timeout=60, elicitation_handler=decline_elicitation
                )
                adapter = await stack.enter_async_context(MCPAdapter(client))
                tools.extend(
                    tool
                    for tool in await adapter.list_tools()
                    if tool.name in item["allowed_tools"]
                )
        yield tools

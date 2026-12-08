"""Load plugins from `agent_with_tools/plugins/<name>/plugin.toml` manifests.

A manifest names the plugin, `kind = "tool"`, an `entry` of the form
`module:attribute`, and optional per-tool flags (`[tools.<name>] writes = true`).
The entry is an async context manager called with the `app` object; it yields
`None` to disable itself or a `Loaded` record.
"""

import importlib
import tomllib
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agents import FunctionTool, Tool

PLUGINS = Path(__file__).resolve().parents[1] / "plugins"


@dataclass
class Loaded:
    resource: Any  # set on the run context under the plugin name
    tools: list[Tool]
    instructions: str = ""  # appended to the base instructions
    scope: Callable[[], Awaitable[str]] | None = None  # session-key part
    # Names of tools the manifest marks `writes = true`; set by the loader only.
    writes: set[str] = field(default_factory=set)


async def load_plugins(app, stack: AsyncExitStack) -> dict[str, Loaded]:
    """Enter every plugin on `stack` in folder order, so they close in reverse."""
    plugins: dict[str, Loaded] = {}
    for path in sorted(PLUGINS.glob("*/plugin.toml")):
        manifest = tomllib.loads(path.read_text(encoding="utf-8"))
        name = manifest["name"]
        if manifest.get("kind") != "tool" or name in plugins:
            raise ValueError(f"{path}: expected a uniquely named kind = 'tool' plugin")
        module, _, attribute = manifest["entry"].partition(":")
        entry = getattr(importlib.import_module(module), attribute)
        loaded = await stack.enter_async_context(entry(app))
        if loaded is None:
            continue
        flags = manifest.get("tools", {})
        writes = {tool for tool, flag in flags.items() if flag.get("writes", False)}
        # A misspelled writing tool would otherwise run without approval.
        if missing := writes - {tool.name for tool in loaded.tools}:
            raise ValueError(f"{path}: writes = true for unknown tools {missing}")
        for tool in loaded.tools:
            if tool.name not in writes:
                continue
            if not isinstance(tool, FunctionTool):
                raise TypeError(f"{path}: only function tools can be marked writes")
            # In place: Diagnostics and tests match tool objects by identity.
            tool.needs_approval = True
        loaded.writes = writes
        plugins[name] = loaded
    return plugins

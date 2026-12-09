"""Load plugins from `agent_with_tools/plugins/<name>/plugin.toml` manifests.

A manifest names the plugin, `kind = "tool"`, an `entry` of the form
`module:attribute`, and optional per-tool flags under `[tools.<name>]`:
`writes = true` for tools that need approval, `logs_calls = true` and
`logs_results = true` for tools that log their own calls or results, and
`activity = "..."` for the progress line shown while the tool runs. The entry is
an async context manager called with the `app` object; it yields `None` to
disable itself or a `Loaded` record.

An optional `state_dir = "module:function"` hook runs before any plugin enters.
It is called with `(settings, principal)` and returns a directory, or `None` to
keep the default.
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
    logs_calls: set[str] = field(default_factory=set, init=False)
    logs_results: set[str] = field(default_factory=set, init=False)


def _manifests():
    for path in sorted(PLUGINS.glob("*/plugin.toml")):
        yield path, tomllib.loads(path.read_text(encoding="utf-8"))


def _resolve(spec: str):
    module, _, attribute = spec.partition(":")
    return getattr(importlib.import_module(module), attribute)


def activity_labels() -> dict[str, str]:
    """Progress lines from every manifest, keyed by tool name."""
    return {
        tool: flags["activity"]
        for _, manifest in _manifests()
        for tool, flags in manifest.get("tools", {}).items()
        if "activity" in flags
    }


def plugin_state_dir(settings, principal) -> Path:
    for _, manifest in _manifests():
        hook = manifest.get("state_dir")
        if hook and (chosen := _resolve(hook)(settings, principal)) is not None:
            return chosen
    return settings.state


async def load_plugins(app, stack: AsyncExitStack) -> dict[str, Loaded]:
    """Enter every plugin on `stack` in folder order, so they close in reverse."""
    plugins: dict[str, Loaded] = {}
    for path, manifest in _manifests():
        name = manifest["name"]
        if manifest.get("kind") != "tool" or name in plugins:
            raise ValueError(f"{path}: expected a uniquely named kind = 'tool' plugin")
        loaded = await stack.enter_async_context(_resolve(manifest["entry"])(app))
        if loaded is None:
            continue
        flags = manifest.get("tools", {})
        writes = {tool for tool, flag in flags.items() if flag.get("writes", False)}
        logs_calls = {tool for tool, flag in flags.items() if flag.get("logs_calls")}
        # A misspelled writing tool would otherwise run without approval.
        if missing := writes - {tool.name for tool in loaded.tools}:
            raise ValueError(f"{path}: writes = true for unknown tools {missing}")
        if missing := logs_calls - {tool.name for tool in loaded.tools}:
            raise ValueError(f"{path}: logs_calls = true for unknown tools {missing}")
        for tool in loaded.tools:
            if tool.name not in writes:
                continue
            if not isinstance(tool, FunctionTool):
                raise TypeError(f"{path}: only function tools can be marked writes")
            tool.needs_approval = True
        loaded.writes, loaded.logs_calls = writes, logs_calls
        # Not checked against the yielded tools: CSV may yield none yet keep its flags.
        loaded.logs_results = {
            tool for tool, flag in flags.items() if flag.get("logs_results")
        }
        plugins[name] = loaded
    return plugins

# First-party plugins run in process; MCP servers stay outside the plugin system

Our own plugins are Python packages that the harness loads in its own process
from a `plugin.toml` manifest. External tool providers connect over MCP instead.
We chose in-process loading because it is fast and it lets a plugin share the
model client, the logger and the state directory without a network boundary.
The manifest still decides which tools need approval, so the plugin's own claims
are never trusted for that.
MCP is the contract we planned for customer and third-party plugins
([research](../../design_notes/agent_harness/research.md#a2-recommendation-one-plugin-contract),
[decisions](../../design_notes/agent_harness/research.md#decisions-2026-12-04)).
In the POC, an MCP server is not a plugin. It has no manifest, so it brings no
instructions or scope, and the manifest's approval flags do not cover its tools.

## Consequences

- An in-process plugin can crash or block the harness. Code we have not reviewed
  must therefore come in over MCP, never as an in-process plugin.
- Before customer plugins ship, MCP servers need a manifest of their own. It must
  cover the approval flags, the instructions and the scope.

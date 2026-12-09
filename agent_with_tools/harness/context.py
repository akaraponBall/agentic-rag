"""Shared application context for conversational tools."""

from types import SimpleNamespace


class AgentContext(SimpleNamespace):
    """Each plugin's resource is an attribute named after the plugin."""

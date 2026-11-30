"""Shared application context for conversational tools."""

from dataclasses import dataclass

from .articles.store import KnowledgeStore
from .structured.catalog import Catalog


@dataclass
class AgentContext:
    articles: KnowledgeStore
    csv: Catalog | None = None

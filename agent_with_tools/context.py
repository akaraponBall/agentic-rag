"""Shared application context for conversational tools."""

from dataclasses import dataclass
from typing import Any

from pydantic import SkipValidation

from .articles.store import KnowledgeStore
from .structured.catalog import Catalog


@dataclass
class AgentContext:
    articles: SkipValidation[KnowledgeStore | None]
    csv: SkipValidation[Catalog | None] = None
    diagnostics: Any = None

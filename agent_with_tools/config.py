import math
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv
from openai.types.shared.reasoning_effort import ReasoningEffort

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    endpoint: str
    api_key: str
    model: str
    embedding_model: str
    embedding_endpoint: str
    embedding_key: str
    articles: Path
    state: Path
    chunk_chars: int = 1000
    overlap_chars: int = 200
    batch_size: int = 16
    context_tokens: int = 32768
    output_tokens: int = 2000
    max_turns: int = 8
    max_tool_calls: int = 10
    timeout: float = 180
    bm25_language: str = "english"
    reasoning_effort: ReasoningEffort = None
    search_embedding_timeout: float = 10
    bm25_mode: str = "bilingual"
    thai_dictionary: Path | None = None
    temporal_mode: str = "off"
    falkordb_host: str = "127.0.0.1"
    falkordb_port: int = 6379
    falkordb_username: str | None = None
    falkordb_password: str | None = None
    graph_namespace: str = "agentic_rag"
    graph_structured_output: str = "json_schema"
    graph_llm_max_tokens: int = 4096
    graph_llm_timeout: float = 60
    graph_build_timeout: float = 1800
    graph_query_timeout: float = 5
    graph_source_timezone: str = "Asia/Bangkok"
    graph_deployment_revision: str = ""
    graph_section_bytes: int = 12000
    graph_max_sections: int = 4
    graph_candidate_limit: int = 4
    graph_evidence_limit: int = 3
    graph_concurrency: int = 1
    graph_event_enrichment: bool = False
    graph_reasoning_effort: ReasoningEffort = "low"

    def __post_init__(self):
        for name, value in (
            ("MAX_MODEL_CALLS_PER_TURN", self.max_turns),
            ("MAX_TOOL_CALLS_PER_TURN", self.max_tool_calls),
        ):
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer.")
        for name, minimum, maximum in (
            ("graph_section_bytes", 512, 16000),
            ("graph_max_sections", 1, 128),
            ("graph_candidate_limit", 1, 32),
            ("graph_evidence_limit", 1, 8),
            ("graph_concurrency", 1, 8),
        ):
            value = getattr(self, name)
            if type(value) is not int or not minimum <= value <= maximum:
                raise ValueError(f"{name} must be an integer {minimum}..{maximum}.")
        if self.graph_reasoning_effort not in {
            None,
            "none",
            "minimal",
            "low",
            "medium",
            "high",
        }:
            raise ValueError(
                "RAG_GRAPH_REASONING_EFFORT must be blank, none, minimal, low, medium or high."
            )
        if self.temporal_mode not in {"off", "optional", "required"}:
            raise ValueError("RAG_TEMPORAL_MODE must be off, optional, or required.")
        if not 1 <= self.falkordb_port <= 65535:
            raise ValueError("FALKORDB_PORT must be 1..65535.")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,47}", self.graph_namespace):
            raise ValueError(
                "RAG_GRAPH_NAMESPACE must be a letter followed by up to 47 letters, digits or underscores."
            )
        if self.graph_structured_output not in {"json_schema", "json_object"}:
            raise ValueError(
                "RAG_GRAPH_STRUCTURED_OUTPUT must be json_schema or json_object."
            )
        if any(
            not math.isfinite(x) or x <= 0
            for x in (
                self.graph_llm_max_tokens,
                self.graph_llm_timeout,
                self.graph_build_timeout,
                self.graph_query_timeout,
            )
        ):
            raise ValueError(
                "Graph token and timeout limits must be finite and positive."
            )
        if (
            self.temporal_mode != "off"
            and self.graph_llm_max_tokens >= self.context_tokens
        ):
            raise ValueError(
                "RAG_GRAPH_LLM_MAX_TOKENS must be less than TOTAL_CONTEXT_LENGTH."
            )
        try:
            ZoneInfo(self.graph_source_timezone)
        except ZoneInfoNotFoundError as error:
            raise ValueError(
                "RAG_GRAPH_SOURCE_TIMEZONE must be an IANA timezone."
            ) from error

    @classmethod
    def load(cls):
        load_dotenv(ROOT / ".env", override=False)
        endpoint = os.getenv("LLM_SERVER", "").rstrip("/")
        if not endpoint:
            raise ValueError(
                "Set LLM_SERVER in .env to your OpenAI-compatible base URL (including /v1)."
            )
        articles = Path(os.getenv("RAG_ARTICLES_DIR", str(ROOT / "articles"))).resolve()
        # Preserve the supplied corpus; never move or rewrite the user's articles.
        if "RAG_ARTICLES_DIR" not in os.environ and not articles.exists():
            articles = ROOT / "online_articles"
        reasoning_effort = os.getenv("REASONING_EFFORT", "").strip().lower() or None
        if reasoning_effort not in {
            None,
            "none",
            "minimal",
            "low",
            "medium",
            "high",
            "xhigh",
            "max",
        }:
            raise ValueError(
                "REASONING_EFFORT must be blank or one of: "
                "none, minimal, low, medium, high, xhigh, max."
            )
        settings = cls(
            endpoint=endpoint,
            api_key=os.getenv("LLM_API_KEY") or "local",
            model=os.getenv("RAG_LLM_MODEL", "gemma4"),
            embedding_model=os.getenv("RAG_EMBEDDING_MODEL", "embeddinggemma"),
            embedding_endpoint=os.getenv("EMBEDDING_SERVER", endpoint),
            embedding_key=os.getenv("EMBEDDING_API_KEY")
            or os.getenv("LLM_API_KEY")
            or "local",
            articles=articles,
            state=Path(os.getenv("RAG_STATE_DIR", str(ROOT / ".rag"))).resolve(),
            chunk_chars=int(os.getenv("RAG_CHUNK_CHARS", "1000")),
            overlap_chars=int(os.getenv("RAG_OVERLAP_CHARS", "200")),
            batch_size=int(os.getenv("RAG_BATCH_SIZE", "16")),
            context_tokens=int(os.getenv("TOTAL_CONTEXT_LENGTH", "32768")),
            output_tokens=int(os.getenv("OUTPUT_TOKENS_PER_TURN", "2000")),
            max_turns=int(os.getenv("MAX_MODEL_CALLS_PER_TURN", "8")),
            max_tool_calls=int(os.getenv("MAX_TOOL_CALLS_PER_TURN", "10")),
            timeout=float(os.getenv("TURN_TIMEOUT", "180")),
            bm25_language=os.getenv("RAG_BM25_LANGUAGE", "english"),
            bm25_mode=os.getenv("RAG_BM25_MODE", "bilingual"),
            thai_dictionary=(
                Path(os.environ["RAG_THAI_DICTIONARY"]).resolve()
                if os.getenv("RAG_THAI_DICTIONARY")
                else None
            ),
            reasoning_effort=reasoning_effort,
            search_embedding_timeout=float(
                os.getenv("RAG_SEARCH_EMBEDDING_TIMEOUT", "10")
            ),
            temporal_mode=os.getenv("RAG_TEMPORAL_MODE", "off"),
            falkordb_host=os.getenv("FALKORDB_HOST", "127.0.0.1"),
            falkordb_port=int(os.getenv("FALKORDB_PORT", "6379")),
            falkordb_username=os.getenv("FALKORDB_USERNAME") or None,
            falkordb_password=os.getenv("FALKORDB_PASSWORD") or None,
            graph_namespace=os.getenv("RAG_GRAPH_NAMESPACE", "agentic_rag"),
            graph_structured_output=os.getenv(
                "RAG_GRAPH_STRUCTURED_OUTPUT", "json_schema"
            ),
            graph_llm_max_tokens=int(os.getenv("RAG_GRAPH_LLM_MAX_TOKENS", "4096")),
            graph_llm_timeout=float(os.getenv("RAG_GRAPH_LLM_TIMEOUT", "60")),
            graph_build_timeout=float(os.getenv("RAG_GRAPH_BUILD_TIMEOUT", "1800")),
            graph_query_timeout=float(os.getenv("RAG_GRAPH_QUERY_TIMEOUT", "5")),
            graph_source_timezone=os.getenv(
                "RAG_GRAPH_SOURCE_TIMEZONE", "Asia/Bangkok"
            ),
            graph_deployment_revision=os.getenv("RAG_GRAPH_DEPLOYMENT_REVISION", ""),
            graph_section_bytes=int(os.getenv("RAG_GRAPH_SECTION_BYTES", "12000")),
            graph_max_sections=int(os.getenv("RAG_GRAPH_MAX_SECTIONS", "4")),
            graph_candidate_limit=int(os.getenv("RAG_GRAPH_CANDIDATE_LIMIT", "4")),
            graph_evidence_limit=int(os.getenv("RAG_GRAPH_EVIDENCE_LIMIT", "3")),
            graph_concurrency=int(os.getenv("RAG_GRAPH_CONCURRENCY", "1")),
            graph_event_enrichment=os.getenv("RAG_GRAPH_EVENT_ENRICHMENT", "false")
            .strip()
            .lower()
            == "true",
            graph_reasoning_effort=cast(
                ReasoningEffort,
                os.getenv("RAG_GRAPH_REASONING_EFFORT", "low").strip().lower() or None,
            ),
        )
        if settings.bm25_mode not in {"bilingual", "legacy"}:
            raise ValueError("RAG_BM25_MODE must be bilingual or legacy.")
        if settings.bm25_mode == "bilingual" and settings.bm25_language != "english":
            raise ValueError(
                "Bilingual BM25 uses English + Thai; leave RAG_BM25_LANGUAGE=english."
            )
        if not 0 <= settings.overlap_chars < settings.chunk_chars:
            raise ValueError("Require 0 <= RAG_OVERLAP_CHARS < RAG_CHUNK_CHARS.")
        if (
            min(
                settings.chunk_chars,
                settings.batch_size,
                settings.output_tokens,
                settings.max_turns,
                settings.timeout,
                settings.search_embedding_timeout,
            )
            <= 0
        ):
            raise ValueError(
                "Chunk, batch, output, turn, and timeout limits must be positive."
            )
        if settings.context_tokens <= settings.output_tokens:
            raise ValueError("TOTAL_CONTEXT_LENGTH must exceed OUTPUT_TOKENS_PER_TURN.")
        return settings

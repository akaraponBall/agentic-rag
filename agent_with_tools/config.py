import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv
from openai.types.shared.reasoning_effort import ReasoningEffort

ROOT = Path(__file__).resolve().parent.parent
DGX_ENDPOINT = "http://10.10.10.187:4000/v1"
OPENROUTER_ENDPOINT = "https://openrouter.ai/api/v1"


def local_principal() -> str:
    # Windows has no POSIX UID; its account name (from the OS, not env vars) stands in.
    getuid = getattr(os, "getuid", None)
    return f"uid-{getuid()}" if getuid else f"user-{os.getlogin()}"


@dataclass(frozen=True)
class Settings:
    endpoint: str
    api_key: str = field(repr=False)
    model: str = field(repr=False)
    embedding_model: str
    embedding_endpoint: str
    embedding_key: str = field(repr=False)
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

    def __post_init__(self):
        for name, value in (
            ("MAX_MODEL_CALLS_PER_TURN", self.max_turns),
            ("MAX_TOOL_CALLS_PER_TURN", self.max_tool_calls),
        ):
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer.")

    @property
    def private_model_name(self) -> str | None:
        return self.model if self.endpoint == OPENROUTER_ENDPOINT else None

    @classmethod
    def load(cls):
        load_dotenv(ROOT / ".env", override=False)
        dgx_model_call = os.getenv("DGX_MODEL_CALL")
        if dgx_model_call is not None:
            dgx_model_call = dgx_model_call.strip().lower()
            if dgx_model_call not in {"true", "false"}:
                raise ValueError("DGX_MODEL_CALL must be true or false.")

        local_endpoint = os.getenv("LLM_SERVER", "").strip().rstrip("/") or DGX_ENDPOINT
        local_key = os.getenv("LLM_API_KEY") or "local"
        endpoint = DGX_ENDPOINT if dgx_model_call == "true" else local_endpoint
        api_key = local_key
        model = os.getenv("RAG_LLM_MODEL", "gemma4")
        embedding_model = os.getenv("RAG_EMBEDDING_MODEL", "embeddinggemma")
        embedding_endpoint = os.getenv("EMBEDDING_SERVER", local_endpoint)
        embedding_key = os.getenv("EMBEDDING_API_KEY") or local_key
        if dgx_model_call == "false":
            endpoint = OPENROUTER_ENDPOINT
            api_key = os.getenv("OPENROUTER_API_KEY", "").strip()
            model = os.getenv("MODEL_NAME", "").strip()
            embedding_model = os.getenv("EMBEDDING_MODEL", "").strip()
            if not api_key or not model or not embedding_model:
                raise ValueError(
                    "Set OPENROUTER_API_KEY, MODEL_NAME, and EMBEDDING_MODEL "
                    "when DGX_MODEL_CALL=false."
                )
            embedding_endpoint = endpoint
            embedding_key = api_key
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
            api_key=api_key,
            model=model,
            embedding_model=embedding_model,
            embedding_endpoint=embedding_endpoint,
            embedding_key=embedding_key,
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

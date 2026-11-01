import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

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
    timeout: float = 180
    bm25_language: str = "english"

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
            context_tokens=int(os.getenv("RAG_CONTEXT_TOKENS", "32768")),
            output_tokens=int(os.getenv("RAG_OUTPUT_TOKENS", "2000")),
            max_turns=int(os.getenv("RAG_MAX_TURNS", "8")),
            timeout=float(os.getenv("RAG_TURN_TIMEOUT", "180")),
            bm25_language=os.getenv("RAG_BM25_LANGUAGE", "english"),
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
            )
            <= 0
        ):
            raise ValueError(
                "Chunk, batch, output, turn, and timeout limits must be positive."
            )
        if settings.context_tokens <= settings.output_tokens:
            raise ValueError("RAG_CONTEXT_TOKENS must exceed RAG_OUTPUT_TOKENS.")
        return settings

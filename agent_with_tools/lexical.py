"""Versioned English–Thai BM25 adapter; original source text is never modified."""

import hashlib
import os
import re
import unicodedata
from collections import Counter
from importlib.metadata import version

from fastembed.sparse.bm25 import Bm25
from fastembed.sparse.sparse_embedding_base import SparseEmbedding

# Keep Thai combining marks together; protect ASCII identifiers before punctuation
# splitting. No character-length filter: long identifiers are meaningful terms.
SPANS = re.compile(r"[A-Za-z0-9_]+(?:[-./][A-Za-z0-9_]+)*|[\u0e01-\u0e3a\u0e40-\u0e4e]+|[\u0e50-\u0e59]+")
POLICY_VERSION = "en-th-bm25-v1"


def lexical_identity(mode, language, dictionary=None):
    terms = dictionary_terms(dictionary)
    return {
        "mode": mode,
        "policy": POLICY_VERSION if mode == "bilingual" else "fastembed-default",
        "fastembed": version("fastembed"),
        "pythainlp": version("pythainlp") if mode == "bilingual" else None,
        "language": language,
        "unicode": unicodedata.unidata_version,
        "dictionary_sha256": hashlib.sha256("\n".join(terms).encode()).hexdigest(),
    }


def dictionary_terms(path):
    if path is None:
        return []
    return sorted({unicodedata.normalize("NFC", line.strip()).lower()
                   for line in path.read_text(encoding="utf-8-sig").splitlines()
                   if line.strip()})


class BilingualBM25:
    """Explicit tokenization and BM25 TF weights, with Qdrant supplying IDF.

    English uses FastEmbed's bundled stopwords and Snowball stemmer, preserving
    established morphology while retaining negation. Thai has no stopword removal.
    """

    def __init__(self, cache_dir, dictionary=None):
        if not os.getenv("PYTHAINLP_DATA_DIR"):
            os.environ.setdefault("PYTHAINLP_DATA", str(cache_dir / "pythainlp"))
        from pythainlp.corpus.common import thai_words
        from pythainlp.tokenize import word_tokenize
        from pythainlp.util import Trie

        self.word_tokenize = word_tokenize
        self.english = Bm25("Qdrant/bm25", cache_dir=str(cache_dir), language="english")
        self.stopwords = self.english.stopwords - {"no", "not", "nor", "never"}
        self.trie = Trie(set(thai_words()) | set(dictionary_terms(dictionary)))
        self.k, self.b, self.avg_len = 1.2, 0.75, 256.0

    def tokens(self, text):
        stemmer = self.english.stemmer
        if stemmer is None:
            raise RuntimeError("Bilingual BM25 requires an English stemmer")
        tokens = []
        for span in SPANS.findall(unicodedata.normalize("NFC", text).lower()):
            if '\u0e01' <= span[0] <= '\u0e4e':
                tokens.extend(self.word_tokenize(span, engine="newmm", custom_dict=self.trie,
                                            keep_whitespace=False))
            elif span not in self.stopwords:
                # Do not stem identifiers containing digits or punctuation.
                tokens.append(stemmer.stem_word(span)
                              if span.isascii() and span.isalpha() else span)
        return [token for token in tokens if token.strip()]

    @staticmethod
    def term_id(token):
        # Stable unsigned 32-bit IDs; independent of Python's randomized hash().
        return int.from_bytes(hashlib.sha256(token.encode()).digest()[:4], "big")

    def embed(self, documents):
        for text in [documents] if isinstance(documents, str) else documents:
            tokens = self.tokens(text)
            counts = Counter(self.term_id(token) for token in tokens)
            norm = self.k * (1 - self.b + self.b * len(tokens) / self.avg_len)
            yield SparseEmbedding.from_dict({key: count * (self.k + 1) / (count + norm)
                                             for key, count in counts.items()})

    def query_embed(self, queries):
        for text in [queries] if isinstance(queries, str) else queries:
            yield SparseEmbedding.from_dict({self.term_id(token): 1.0
                                             for token in self.tokens(text)})

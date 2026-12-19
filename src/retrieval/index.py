"""Search the document chunks by keyword and by meaning."""

import hashlib
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from rank_bm25 import BM25Okapi

from src.types import Chunk

REPO_ROOT = Path(__file__).resolve().parents[2]

# Takes texts and returns L2-normalized float32 vectors, shape (n, d).
Encode = Callable[[list[str]], np.ndarray]


@dataclass
class Settings:
    documents_dir: Path
    embedding_model: str
    index_cache_dir: Path


def read_settings() -> Settings:
    # Kept in one place so it can move to src/config.py later. Joining onto the
    # repository root leaves absolute paths unchanged.
    return Settings(
        documents_dir=REPO_ROOT / os.environ.get("DOCUMENTS_DIR", "data/documents_sv"),
        embedding_model=os.environ.get("EMBEDDING_MODEL", "intfloat/multilingual-e5-small"),
        index_cache_dir=REPO_ROOT / os.environ.get("INDEX_CACHE_DIR", "data/index"),
    )


def tokenize(text: str) -> list[str]:
    # \w is Unicode-aware, so å, ä, ö and numbers survive. There is no stemming, so a
    # Swedish compound like "förseningsersättning" doesn't match its parts.
    return re.findall(r"\w+", text.lower())


def build_bm25(chunks: list[Chunk]) -> BM25Okapi:
    return BM25Okapi([tokenize(chunk.text) for chunk in chunks])


def bm25_ranking(bm25: BM25Okapi, query: str) -> list[int]:
    """Return the indices of chunks that share a word with the query, best first."""
    words = tokenize(query)
    scores = bm25.get_scores(words)
    # Filter on shared words, not score > 0: BM25 can score a real match as zero.
    # Without the filter, unrelated chunks would fill the ranking and gain weight in RRF.
    matches = [i for i, counts in enumerate(bm25.doc_freqs) if any(w in counts for w in words)]
    return sorted(matches, key=lambda i: (-scores[i], i))


@lru_cache(maxsize=None)
def load_model(model_name: str):
    # Imported here because it is slow, and tests must run without a model.
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)


def sentence_encoder(model_name: str) -> Encode:
    """Return an encode function that loads the model on first use."""
    def encode(texts: list[str]) -> np.ndarray:
        vectors = load_model(model_name).encode(
            texts, normalize_embeddings=True, batch_size=32, show_progress_bar=False
        )
        return np.asarray(vectors, dtype=np.float32)

    return encode


# E5 models expect these prefixes; without them retrieval quality drops.
def embed_chunks(chunks: list[Chunk], encode: Encode) -> np.ndarray:
    return encode(["passage: " + chunk.text for chunk in chunks])


def embed_query(query: str, encode: Encode) -> np.ndarray:
    return encode(["query: " + query])[0]


def dense_ranking(embeddings: np.ndarray, query_vector: np.ndarray) -> list[int]:
    """Return all chunk indices, most similar first."""
    # The vectors are normalized, so the dot product is the cosine similarity.
    scores = embeddings @ query_vector
    return np.argsort(-scores, kind="stable").tolist()


def hash_documents(folder: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(folder.glob("*.json")):
        for part in (path.name.encode("utf-8"), path.read_bytes()):
            # The length keeps file boundaries from blurring into each other.
            digest.update(len(part).to_bytes(8, "big") + part)
    return digest.hexdigest()


def load_or_build_embeddings(
    chunks: list[Chunk],
    encode: Encode,
    folder: Path,
    cache_dir: Path,
    model_name: str,
    max_tokens: int,
    overlap_paragraphs: int,
) -> np.ndarray:
    """Reuse the cached chunk matrix if it still matches, else rebuild and save it."""
    meta = {
        "model": model_name,
        "docs_hash": hash_documents(folder),
        "max_tokens": max_tokens,
        "overlap_paragraphs": overlap_paragraphs,
        "chunk_ids": [chunk.id for chunk in chunks],
        # A change in the chunker can alter the text while the ids stay the same.
        "chunks_hash": hashlib.sha256(
            json.dumps([chunk.text for chunk in chunks]).encode("utf-8")
        ).hexdigest(),
    }
    matrix_path = cache_dir / "embeddings.npy"
    meta_path = cache_dir / "meta.json"

    try:
        if json.loads(meta_path.read_text(encoding="utf-8")) == meta:
            matrix = np.load(matrix_path)
            if matrix.ndim == 2 and len(matrix) == len(chunks):
                return matrix
    except (OSError, ValueError, EOFError):
        pass  # missing, partial or corrupt cache: rebuild it

    matrix = embed_chunks(chunks, encode)
    cache_dir.mkdir(parents=True, exist_ok=True)
    # Remove the old meta first, so an interrupted write can't pair it with a new matrix.
    meta_path.unlink(missing_ok=True)
    np.save(matrix_path, matrix)
    meta_path.write_text(json.dumps(meta), encoding="utf-8")
    return matrix

"""Search the document chunks by keyword."""

import re

from rank_bm25 import BM25Okapi

from src.types import Chunk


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

import shutil

import pytest

from conftest import FIXTURES, fake_encode
from src.retrieval.index import HybridIndex, bm25_ranking, rrf, tokenize


def test_tokenize_keeps_swedish_letters_and_numbers():
    assert tokenize("Förseningsersättning: 75 min, ÅRSKORT!") == [
        "förseningsersättning", "75", "min", "årskort"]


def test_bm25_ranks_exact_rare_term_first(fixture_index):
    first, _ = bm25_ranking(fixture_index.bm25, "hund")[0]
    assert fixture_index.chunks[first].id == "01-bagage#0"


def test_rrf_matches_hand_computed_values():
    result = rrf([[0, 1, 2], [2, 0, 3]], k=60)
    assert [index for index, _ in result] == [0, 2, 1, 3]
    assert [score for _, score in result] == pytest.approx(
        [1 / 61 + 1 / 62, 1 / 63 + 1 / 61, 1 / 62, 1 / 63])


def test_rrf_ties_go_to_lower_index():
    assert [index for index, _ in rrf([[5], [2]])] == [2, 5]


@pytest.mark.parametrize("method", ["bm25", "dense", "rrf"])
def test_search_returns_ranked_hits(fixture_index, method):
    hits = fixture_index.search("enkelbiljett 75 minuter", k=3, method=method)
    assert hits[0].chunk.id == "enkelbiljett#0"
    assert [hit.rank for hit in hits] == list(range(1, len(hits) + 1))


def test_unknown_method_raises(fixture_index):
    with pytest.raises(ValueError, match="Unknown method"):
        fixture_index.search("hund", method="magic")


def test_empty_query_raises(fixture_index):
    with pytest.raises(ValueError, match="empty"):
        fixture_index.search("   ")


def test_cache_is_reused_until_a_document_changes(tmp_path):
    folder, cache = tmp_path / "documents", tmp_path / "cache"
    shutil.copytree(FIXTURES, folder)
    calls = []

    def counting_encode(texts):
        calls.append(len(texts))
        return fake_encode(texts)

    def build():
        return HybridIndex.from_folder(folder, encode=counting_encode, cache_dir=cache)

    build()
    build()
    assert len(calls) == 1  # second build came from the cache

    page = folder / "enkelbiljett.json"
    page.write_text(page.read_text(encoding="utf-8").replace("43", "45"), encoding="utf-8")
    build()
    assert len(calls) == 2

    (cache / "embeddings.npy").write_bytes(b"not an array")
    build()
    assert len(calls) == 3  # a corrupt cache is rebuilt, not a crash

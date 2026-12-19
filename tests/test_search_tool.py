import pytest

from conftest import fake_encode
from src.retrieval.index import HybridIndex
from src.tools import search_tool
from src.tools.search_tool import MAX_CHARS, UNAVAILABLE, search_sl_info, set_index
from src.types import Chunk


def use_chunks(texts):
    chunks = [Chunk(id=f"d#{i}", title=f"T{i}", text=text, url=f"https://sl.se/{i}",
                    language="sv") for i, text in enumerate(texts)]
    set_index(HybridIndex(chunks, fake_encode))


def test_labels_match_sources(fixture_index):
    set_index(fixture_index)
    result = search_sl_info("ersättning försenad")
    assert not result.error
    assert [s.label for s in result.sources] == [f"S{n + 1}" for n in range(len(result.sources))]
    for source in result.sources:
        assert f"[{source.label}] {source.title} — {source.url}\n" in result.text


def test_pdf_label_shows_pages(fixture_index):
    set_index(fixture_index)
    result = search_sl_info("lifts and ramps")
    assert result.sources[0].title == "Accessibility guarantee (pp. 25–27)"


def test_cap_drops_lowest_ranked_blocks():
    use_chunks(["ticket " * 400 for _ in range(5)])  # about 2,800 characters each
    result = search_sl_info("ticket")
    assert len(result.text) <= MAX_CHARS
    assert [s.label for s in result.sources] == ["S1", "S2", "S3"]


def test_single_oversized_block_is_truncated():
    use_chunks(["ticket " * 2000])  # about 14,000 characters
    result = search_sl_info("ticket")
    assert len(result.text) == MAX_CHARS
    assert [s.label for s in result.sources] == ["S1"]


@pytest.mark.parametrize("query", ["", "   ", None])
def test_empty_query_is_an_error(query):
    result = search_sl_info(query)
    assert result.error and result.text and not result.sources


def test_missing_documents_is_an_error_not_an_exception(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCUMENTS_DIR", str(tmp_path / "nope"))
    set_index(None)
    result = search_sl_info("pris")
    assert result.error and result.text == UNAVAILABLE
    assert str(tmp_path) not in result.text and "download.py" not in result.text


def test_model_failure_is_an_error_not_an_exception(monkeypatch):
    def broken(texts):
        raise OSError("model could not be loaded from /home/dev/models")

    use_chunks(["ticket"])
    search_tool.get_index().encode = broken
    result = search_sl_info("ticket")
    assert result.error and result.text == UNAVAILABLE
    assert "model could not be loaded" not in result.text
    assert "/home/dev" not in result.text and "download.py" not in result.text

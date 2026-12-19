import pytest

from conftest import fake_encode
from src.retrieval.index import HybridIndex
from src.tools import search_tool
from src.tools.search_tool import MAX_CHARS, UNAVAILABLE, search_sl_info, set_index, warm_up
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


@pytest.fixture
def builds(monkeypatch):
    """Count index builds. They fail until "index" is set."""
    state = {"count": 0, "index": None}

    def from_folder():
        state["count"] += 1
        if state["index"] is None:
            raise OSError("no model")
        return state["index"]

    set_index(None)
    monkeypatch.setattr(HybridIndex, "from_folder", from_folder)
    return state


def test_failed_build_is_not_repeated_within_a_minute(builds, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(search_tool.time, "monotonic", lambda: now[0])

    assert search_sl_info("ticket").error
    now[0] += 59
    assert search_sl_info("ticket").error
    assert builds["count"] == 1

    now[0] += 2
    assert search_sl_info("ticket").error
    assert builds["count"] == 2


def test_set_index_clears_the_failure(builds):
    assert search_sl_info("ticket").error
    set_index(None)
    assert search_sl_info("ticket").error
    assert builds["count"] == 2


def test_warm_up_reports_failure_and_success(fixture_index, builds):
    # fixture_index comes first: it must be built before "builds" replaces from_folder.
    assert warm_up() is False

    set_index(None)
    builds["index"] = fixture_index
    assert warm_up() is True
    assert builds["count"] == 2

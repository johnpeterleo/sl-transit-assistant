import json

import pytest

from conftest import FIXTURES
from src.retrieval.chunker import chunk_documents, estimate_tokens, load_documents


def make_doc(text, **changes):
    doc = {"doc_id": "doc", "title": "Title", "text": text, "url": "https://sl.se/x",
           "language": "sv", "pages": []}
    return doc | changes


def bodies(chunks):
    return [chunk.text.removeprefix(f"{chunk.title}\n\n") for chunk in chunks]


def test_missing_folder(tmp_path):
    with pytest.raises(ValueError, match="download.py"):
        load_documents(tmp_path / "nope")


def test_empty_folder(tmp_path):
    with pytest.raises(ValueError, match="download.py"):
        load_documents(tmp_path)


@pytest.mark.parametrize("key", ["title", "text"])
def test_record_without_title_or_text(tmp_path, key):
    record = json.loads((FIXTURES / "enkelbiljett.json").read_text(encoding="utf-8"))
    del record[key]
    (tmp_path / "broken.json").write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="broken.json"):
        load_documents(tmp_path)


def test_url_rule_and_order():
    docs = {doc["doc_id"]: doc for doc in load_documents(FIXTURES)}
    assert list(docs) == sorted(docs)
    assert docs["07-accessibility"]["url"] == "https://sl.se/villkor"  # not the raw PDF
    assert docs["07-accessibility"]["pages"] == [25, 26, 27]
    assert docs["enkelbiljett"]["url"] == "https://sl.se/enkelbiljett"
    assert docs["enkelbiljett"]["pages"] == []


def test_short_document_is_one_chunk_with_title_prefix():
    [chunk] = chunk_documents([make_doc("First.\n\nSecond.")])
    assert chunk.id == "doc#0"
    assert chunk.text == "Title\n\nFirst.\n\nSecond."


def test_long_document_overlaps_by_one_paragraph():
    paragraphs = [f"p{i} " + "word " * 8 + "end" for i in range(6)]
    chunks = chunk_documents([make_doc("\n\n".join(paragraphs))], max_tokens=30)
    parts = [body.split("\n\n") for body in bodies(chunks)]
    assert len(parts) > 1
    assert all(a[-1] == b[0] for a, b in zip(parts, parts[1:]))
    assert all(estimate_tokens(body) <= 30 for body in bodies(chunks))
    assert {p for part in parts for p in part} == set(paragraphs)


def test_oversized_paragraph_is_split_and_still_overlaps():
    text = "One two three. " * 20 + "x " * 60  # the last "sentence" has no full stop
    result = bodies(chunk_documents([make_doc(text)], max_tokens=30))
    assert len(result) > 1
    assert all(estimate_tokens(body) <= 30 for body in result)
    assert all(a.split("\n\n")[-1] == b.split("\n\n")[0] for a, b in zip(result, result[1:]))


def test_swedish_pdf_hyphenation_is_rejoined():
    text = "pri-\nserna på SL-\nkortet"
    assert bodies(chunk_documents([make_doc(text, pages=[1])])) == ["priserna på SL-kortet"]


def test_ids_are_stable():
    docs = load_documents(FIXTURES)
    first = [chunk.id for chunk in chunk_documents(docs)]
    assert first == [chunk.id for chunk in chunk_documents(docs)]
    assert len(set(first)) == len(first)
    assert "07-accessibility#1" in first

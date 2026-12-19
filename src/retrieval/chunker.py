"""Load the downloaded SL documents and split them into chunks for retrieval."""

import json
import re
from pathlib import Path

from src.types import Chunk

TOKENS_PER_WORD = 1.3  # rough estimate, so we don't need a tokenizer dependency
BLANK_LINES = re.compile(r"\n\s*\n")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
LINE_END_HYPHEN = re.compile(r"([\w-]+)-\n(?=[a-zåäö])")


def load_documents(folder: Path) -> list[dict]:
    """Read every JSON document in the folder, in file name order."""
    # Sorted so that chunk indices, and therefore tie-breaks, are the same on every run.
    paths = sorted(folder.glob("*.json"))
    if not paths:
        raise ValueError(f"No documents found in {folder}. Run: python3 data/download.py")
    return [load_document(path) for path in paths]


def load_document(path: Path) -> dict:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        source = record["source"]
        # PDF records link to a raw file, so prefer the readable sl.se page.
        url = source.get("source_page") if source["format"] == "pdf" else None
        document = {
            "doc_id": path.stem,
            "title": record["title"],
            "text": record["text"],
            "url": url or source["url"],
            "language": source["language"],
            "pages": record.get("pages", []),
        }
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(
            f"Invalid document {path.name} ({error!r}). Run: python3 data/download.py"
        ) from error

    for key in ("title", "text"):
        if not isinstance(document[key], str) or not document[key].strip():
            raise ValueError(f"Document {path.name} has no {key}. Run: python3 data/download.py")
    return document


def chunk_documents(
    docs: list[dict], max_tokens: int = 400, overlap_paragraphs: int = 1
) -> list[Chunk]:
    """Pack whole paragraphs into chunks, repeating the last ones in the next chunk."""
    chunks = []
    for doc in docs:
        bodies = pack_paragraphs(split_paragraphs(doc, max_tokens), max_tokens, overlap_paragraphs)
        for number, body in enumerate(bodies):
            chunks.append(Chunk(
                id=f"{doc['doc_id']}#{number}",
                title=doc["title"],
                # The title keeps a chunk meaningful when its text never names the topic.
                text=f"{doc['title']}\n\n{body}",
                url=doc["url"],
                language=doc["language"],
                pages=doc["pages"],
            ))
    return chunks


def estimate_tokens(text: str) -> float:
    return len(text.split()) * TOKENS_PER_WORD


def split_paragraphs(doc: dict, max_tokens: int) -> list[str]:
    """Split on blank lines, which separate paragraphs in both webpages and PDFs."""
    text = doc["text"]
    # Only PDF records have pages. The Swedish one hyphenates words across lines,
    # which would hide them from keyword search.
    if doc["pages"] and doc["language"] == "sv":
        text = LINE_END_HYPHEN.sub(join_hyphenated, text)

    paragraphs = []
    for paragraph in BLANK_LINES.split(text):
        paragraph = paragraph.strip()
        if estimate_tokens(paragraph) > max_tokens:
            paragraphs.extend(split_long_paragraph(paragraph, max_tokens))
        elif paragraph:
            paragraphs.append(paragraph)
    return paragraphs


def join_hyphenated(match: re.Match) -> str:
    start = match.group(1)
    # "SL-kortet" and hyphenated URLs keep their hyphen; "pri-serna" loses it.
    return f"{start}-" if start.isupper() or "-" in start else start


def split_long_paragraph(paragraph: str, max_tokens: int) -> list[str]:
    """Split at sentence ends, or by word count if one sentence is still too long."""
    max_words = max(1, int(max_tokens / TOKENS_PER_WORD))
    pieces, current = [], ""
    for sentence in SENTENCE_END.split(paragraph):
        words = sentence.split()
        if len(words) > max_words:
            parts = [" ".join(words[i:i + max_words]) for i in range(0, len(words), max_words)]
        else:
            parts = [sentence]
        for part in parts:
            joined = f"{current} {part}" if current else part
            if current and estimate_tokens(joined) > max_tokens:
                pieces.append(current)
                current = part
            else:
                current = joined
    if current:
        pieces.append(current)
    return pieces


def pack_paragraphs(paragraphs: list[str], max_tokens: int, overlap: int) -> list[str]:
    bodies, current = [], []
    for paragraph in paragraphs:
        if current and estimate_tokens(" ".join(current + [paragraph])) > max_tokens:
            bodies.append("\n\n".join(current))
            current = current[-overlap:] if overlap > 0 else []
            # The size limit wins over the overlap, so two large paragraphs
            # never end up in the same oversized chunk.
            while current and estimate_tokens(" ".join(current + [paragraph])) > max_tokens:
                current.pop(0)
        current.append(paragraph)
    if current:
        bodies.append("\n\n".join(current))
    return bodies

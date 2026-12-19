"""Load the downloaded SL documents and split them into chunks for retrieval."""

import json
from pathlib import Path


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

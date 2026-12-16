"""Download official SL PDFs and export their chapters for RAG."""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from pypdf import PdfReader

#Set the file locations
DATA_DIR = Path(__file__).resolve().parent
SOURCES_FILE = DATA_DIR / "sources.json"
OUTPUT_DIR = DATA_DIR / "raw"
MANIFEST = OUTPUT_DIR / "metadata.json"
CONTENTS_ENTRY = re.compile(
    r"^[ \t]*(\d+)[ \t]+([^\n]+?)[ \t]*\.{3,}[ \t]*(\d+)[ \t]*$", re.MULTILINE
)
PAGE_HEADER = {
    "sv": "Allmänna köp- och resevillkor",
    "en": "General Sales and Travel Terms and Conditions",
}
PAGE_FOOTER = {
    "sv": re.compile(r"\d{4}-\d{4}-\d{4}, v\. \d+"),
    "en": re.compile(r"\d+ \(\d+\)"),
}


def download_documents():
    #convert sources.json to a python object
    sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    metadata = []

    #download each source and save it to the output directory
    for source in sources:
        request = Request(source["url"], headers={"User-Agent": "SL-Transit-Assistant/0.1"})
        with urlopen(request, timeout=60) as response:
            content = response.read()
            resolved_url = response.geturl()

        # A failed download can return an HTML error page instead of a PDF.
        if not content.startswith(b"%PDF-"):
            raise ValueError(f"Expected a PDF from {source['url']}; nothing saved for this source")

        #save to temp then rename to avoid partial files if interrupted
        destination = OUTPUT_DIR / source["filename"]
        temporary = destination.with_suffix(".pdf.tmp")
        temporary.write_bytes(content)
        temporary.replace(destination)

        metadata.append({
            **source,
            "resolved_url": resolved_url,
            "downloaded_at": datetime.now(timezone.utc).isoformat(),
            "sha256": hashlib.sha256(content).hexdigest(), #can be used to check if the file has changed since last download
            "bytes": len(content),
        })
        print(f"Saved {destination.name} ({len(content):,} bytes)")

    temporary = MANIFEST.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    temporary.replace(MANIFEST)
    print(f"Saved source metadata to {MANIFEST}")


def extract_chapters(source):
    pdf_path = OUTPUT_DIR / source["filename"]
    language = source["language"]
    reader = PdfReader(pdf_path)
    entries = CONTENTS_ENTRY.findall(reader.pages[0].extract_text())
    if not entries or [int(number) for number, _, _ in entries] != list(range(1, len(entries) + 1)):
        raise ValueError(f"Could not read the chapter list in {pdf_path.name}")

    # Keep page numbers while locating chapter boundaries within pages.
    lines = []
    for page_number, page in enumerate(reader.pages[1:], start=2):
        page_lines = page.extract_text(extraction_mode="layout").splitlines()
        for line in page_lines:
            line = " ".join(line.split())
            if line == PAGE_HEADER[language] or PAGE_FOOTER[language].fullmatch(line):
                continue
            lines.append((page_number, line))

    starts = []
    for number, title, page in entries:
        heading = f"{number} {' '.join(title.split())}"
        try:
            index = lines.index((int(page), heading))
        except ValueError:
            raise ValueError(f"Could not find {heading!r} on page {page} of {pdf_path.name}") from None
        if starts and index <= starts[-1]:
            raise ValueError(f"Unexpected chapter order in {pdf_path.name}")
        starts.append(index)

    for start, end in zip(starts, starts[1:] + [len(lines)]):
        _, heading = lines[start]
        number, title = heading.split(" ", 1)
        body = lines[start + 1:end]
        text = "\n".join(line for _, line in body).strip()
        if not text:
            raise ValueError(f"Chapter {number} is empty in {pdf_path.name}")

        slug = re.sub(r"[^\w]+", "-", title.lower()).strip("-")
        filename = f"{int(number):02d}-{slug}.json"
        yield DATA_DIR / f"documents_{language}" / filename, {
            "chapter": int(number),
            "title": title,
            "text": text,
            "pages": sorted({lines[start][0]} | {page for page, line in body if line}),
            "source": source,
        }


def export_documents():
    sources = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if not sources:
        raise ValueError("The download manifest contains no PDFs")

    # Check that every PDF can be split before writing any chapter files.
    chapters = [chapter for source in sources for chapter in extract_chapters(source)]
    for path, chapter in chapters:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(chapter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(path)
    print(f"Exported {len(chapters)} chapters to data/documents_sv and data/documents_en")
    return sources


def main():
    download_documents()
    sources = export_documents()

    for source in sources:
        (OUTPUT_DIR / source["filename"]).unlink()
    MANIFEST.unlink()
    if not any(OUTPUT_DIR.iterdir()):
        OUTPUT_DIR.rmdir()
    print("Removed raw downloads")


if __name__ == "__main__":
    main()

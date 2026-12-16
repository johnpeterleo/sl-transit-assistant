"""Download official SL PDFs and export their chapters for RAG."""

import json
import re
from pathlib import Path
from urllib.request import Request, urlopen
from pypdf import PdfReader

#Set the file locations
DATA_DIR = Path(__file__).resolve().parent
SOURCES_FILE = DATA_DIR / "sources.json"
OUTPUT_DIR = DATA_DIR / "raw"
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
    if not sources:
        raise ValueError("The source list contains no PDFs")
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    #download each source and save it to the output directory
    for source in sources:
        request = Request(source["url"], headers={"User-Agent": "SL-Transit-Assistant/0.1"})
        with urlopen(request, timeout=60) as response:
            content = response.read()

        # A failed download can return an HTML error page instead of a PDF.
        if not content.startswith(b"%PDF-"):
            raise ValueError(f"Expected a PDF from {source['url']}; nothing saved for this source")

        #save to temp then rename to avoid partial files if interrupted
        destination = OUTPUT_DIR / source["filename"]
        temporary = destination.with_suffix(".pdf.tmp")
        temporary.write_bytes(content)
        temporary.replace(destination)

        print(f"Saved {destination.name} ({len(content):,} bytes)")

    return sources


def read_table_of_contents(reader, pdf_path):
    #read the first page of the PDF and extract the table of contents
    contents_text = reader.pages[0].extract_text()
    entries = CONTENTS_ENTRY.findall(contents_text) #check against regex
    if not entries:
        raise ValueError(f"Could not read the chapter list in {pdf_path.name}")

    #an entry is a tuple of (chapter number, chapter title, starting page)
    contents = []
    for expected_number, (number, title, page) in enumerate(entries, start=1):
        if int(number) != expected_number:
            raise ValueError(f"Could not read the chapter list in {pdf_path.name}")
        contents.append((number, " ".join(title.split()), int(page)))
    return contents


def read_body_lines(reader, language):
    # Keep each line with its PDF page so chapters can cross page breaks.
    body_lines = []

    #[1:] skips table of contents, start at page 2
    for page_number, page in enumerate(reader.pages[1:], start=2): 
        page_lines = page.extract_text(extraction_mode="layout").splitlines()

        #read each line and skip repeated headers and footers
        for raw_line in page_lines:
            line_text = " ".join(raw_line.split())
            is_header = line_text == PAGE_HEADER[language]
            is_footer = PAGE_FOOTER[language].fullmatch(line_text) is not None
            if not (is_header or is_footer):
                body_lines.append((page_number, line_text))
    return body_lines


def split_at_headings(contents, body_lines, pdf_path):
    # Locate each heading on the exact page listed in the table of contents.
    chapter_starts = []

    #take each content triple and find the heading in the body lines, raising an error if not found or out of order
    for number, title, start_page in contents:
        heading = f"{number} {title}"
        try:
            heading_index = body_lines.index((start_page, heading))
        except ValueError:
            raise ValueError(
                f"Could not find {heading!r} on page {start_page} of {pdf_path.name}"
            ) from None
        if chapter_starts and heading_index <= chapter_starts[-1]:
            raise ValueError(f"Unexpected chapter order in {pdf_path.name}")

        #append starting page of each chapter
        chapter_starts.append(heading_index)

    # The last chapter ends at the end of the document. iterate to this value.
    chapter_starts.append(len(body_lines))

    #extract text for each chapter until the next chapter heading.
    for chapter_index, (number, title, start_page) in enumerate(contents):
        heading_index = chapter_starts[chapter_index]
        next_heading_index = chapter_starts[chapter_index + 1]

        # Skip the current heading and stop before the next heading.
        chapter_lines = body_lines[heading_index + 1:next_heading_index]
        text_lines = []
        chapter_pages = {start_page}
        for page_number, line_text in chapter_lines:
            text_lines.append(line_text)
            if line_text:
                chapter_pages.add(page_number)
        text = "\n".join(text_lines).strip()
        if not text:
            raise ValueError(f"Chapter {number} is empty in {pdf_path.name}")

        yield {
            "chapter": int(number),
            "title": title,
            "text": text,
            "pages": sorted(chapter_pages),
        }


def extract_chapters(source):
    """Yield the output path and JSON data for each chapter in one PDF."""
    pdf_path = OUTPUT_DIR / source["filename"]
    language = source["language"]
    reader = PdfReader(pdf_path)

    contents = read_table_of_contents(reader, pdf_path) #triples of (chapter number, chapter title, starting page)
    body_lines = read_body_lines(reader, language)      #list of (page number, line text) tuples for the entire PDF body
    output_folder = DATA_DIR / f"documents_{language}"
    for chapter in split_at_headings(contents, body_lines, pdf_path):
        slug = re.sub(r"[^\w]+", "-", chapter["title"].lower()).strip("-")
        filename = f"{chapter['chapter']:02d}-{slug}.json"
        chapter["source"] = source
        yield output_folder / filename, chapter


def export_documents(sources):
    # Check that every PDF can be split before writing any chapter files.
    chapters_to_write = []
    for source in sources:
        for path, chapter in extract_chapters(source):
            chapters_to_write.append((path, chapter))

    for path, chapter in chapters_to_write:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(chapter, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        temporary.replace(path)
    print(f"Exported {len(chapters_to_write)} chapters to data/documents_sv and data/documents_en")


def main():
    sources = download_documents()
    export_documents(sources)

    for source in sources:
        (OUTPUT_DIR / source["filename"]).unlink()
    if not any(OUTPUT_DIR.iterdir()):
        OUTPUT_DIR.rmdir()
    print("Removed raw downloads")


if __name__ == "__main__":
    main()

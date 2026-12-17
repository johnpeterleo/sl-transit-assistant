"""Download official SL PDFs and webpages and export them as JSON for RAG."""

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from pypdf import PdfReader

#Set the file locations
DATA_DIR = Path(__file__).resolve().parent
SOURCES_FILE = DATA_DIR / "sources.json"
OUTPUT_DIR = DATA_DIR / "raw"
DOCUMENT_LANGUAGES = ("sv", "en")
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
SL_PAGE_PAYLOAD = re.compile(
    r"<script[^>]*>\s*self\.__next_f\.push\((.*?)\)</script>", re.DOTALL
)
SL_ARTICLE = re.compile(r'"type"\s*:\s*"article"\s*,\s*"article"\s*:\s*')


def download_bytes(url):
    request = Request(url, headers={"User-Agent": "SL-Transit-Assistant/0.1"})
    with urlopen(request, timeout=60) as response:
        return response.read()


def download_pdfs(sources):
    if not sources:
        return
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    for source in sources:
        content = download_bytes(source["url"])

        # A failed download can return an HTML error page instead of a PDF.
        if not content.startswith(b"%PDF-"):
            raise ValueError(f"Expected a PDF from {source['url']}; nothing saved for this source")

        #save to temp then rename to avoid partial files if interrupted
        destination = OUTPUT_DIR / source["filename"]
        temporary = destination.with_suffix(".pdf.tmp")
        temporary.write_bytes(content)
        temporary.replace(destination)

        print(f"Saved {destination.name} ({len(content):,} bytes)")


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


def collect_pdf_chapters(sources):
    download_pdfs(sources)

    chapters = []
    for source in sources:
        chapters.extend(extract_chapters(source))
    return chapters


def read_sl_article(html, url):
    """Read the article data that SL embeds in the downloaded HTML."""
    data_chunks = []
    for payload in SL_PAGE_PAYLOAD.findall(html):
        message = json.loads(payload)
        if message[0] == 1 and len(message) > 1:
            data_chunks.append(message[1])

    page_data = "".join(data_chunks)
    slug = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    decoder = json.JSONDecoder()
    for match in SL_ARTICLE.finditer(page_data):
        article, _ = decoder.raw_decode(page_data, match.end())
        if article.get("slug") == slug and article.get("content"):
            return article
    raise ValueError(f"Could not find the SL article in {url}")


def article_text(node):
    """Extract text from article blocks, including the boxes that hold fares."""
    node_type = node["nodeType"]
    if node_type == "text":
        return node["value"]
    if node_type == "embedded-entry-block":
        fields = node["data"].get("target", {}).get("fields", {})
        if fields.get("content"):
            return article_text(fields["content"])
        return fields.get("linkText", "")

    children = [article_text(child) for child in node.get("content", [])]
    if node_type == "paragraph" or node_type.startswith("heading-"):
        return "".join(children).strip()
    if node_type == "list-item":
        return "- " + "\n".join(children)
    if node_type == "unordered-list" or node_type == "ordered-list":
        return "\n".join(children)
    if node_type in {"document", "blockquote"}:
        return "\n\n".join(child for child in children if child)
    return "".join(children)


def extract_webpage(source):
    url = source["url"]
    html = download_bytes(url).decode("utf-8")
    article = read_sl_article(html, url)
    body = article_text(article["content"]).strip()
    if not body:
        raise ValueError(f"Could not extract article text from {url}")

    title = article["title"]
    heading = article.get("heading")
    preamble = article.get("preamble")
    paragraphs = [part for part in (heading, preamble, body) if part and part != "$undefined"]
    if paragraphs and paragraphs[0] == title:
        paragraphs.pop(0)

    path = DATA_DIR / f"documents_{source['language']}" / source["filename"]
    return path, {
        "title": title,
        "text": "\n\n".join(paragraphs),
        "source": source,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
    }


def collect_webpages(sources):
    webpages = []
    for source in sources:
        webpages.append(extract_webpage(source))
    return webpages


def export_documents(documents):
    documents_by_filename = {}
    for path, document in documents:
        if path.name in documents_by_filename:
            raise ValueError(f"Two sources produce the same filename: {path.name}")
        documents_by_filename[path.name] = document

    # Both folders get the full collection. Each record keeps its source language.
    for language in DOCUMENT_LANGUAGES:
        folder = DATA_DIR / f"documents_{language}"
        folder.mkdir(parents=True, exist_ok=True)
        for filename, document in documents_by_filename.items():
            path = folder / filename
            temporary = path.with_suffix(".json.tmp")
            temporary.write_text(
                json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            temporary.replace(path)
        print(f"Exported {len(documents_by_filename)} documents to data/{folder.name}")


def read_sources():
    sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    if not sources:
        raise ValueError("sources.json must list PDF or webpage sources")

    pdf_sources = []
    webpage_sources = []
    for source in sources:
        source_format = source["format"]
        if source_format == "pdf":
            pdf_sources.append(source)
        elif source_format == "webpage":
            webpage_sources.append(source)
        else:
            raise ValueError(f"Unsupported source format: {source_format!r}")
    return pdf_sources, webpage_sources


def remove_downloaded_pdfs(pdf_sources):
    if not pdf_sources:
        return
    for source in pdf_sources:
        (OUTPUT_DIR / source["filename"]).unlink()
    if not any(OUTPUT_DIR.iterdir()):
        OUTPUT_DIR.rmdir()
    print("Removed raw downloads")


def main():
    pdf_sources, webpage_sources = read_sources()
    pdf_chapters = collect_pdf_chapters(pdf_sources)
    webpages = collect_webpages(webpage_sources)
    export_documents(pdf_chapters + webpages)
    remove_downloaded_pdfs(pdf_sources)


if __name__ == "__main__":
    main()

"""The search_sl_info tool: SL rules and prices for the LLM to cite."""

import logging
import threading
import time

from src.retrieval.index import HybridIndex, SearchHit
from src.types import Source, ToolResult

TOP_K = 5
RETRY_AFTER_SECONDS = 60  # a failed build is slow, so don't repeat it on every request
MAX_CHARS = 9000  # about 2,500 tokens, still small enough for the answer prompt
# The answer step may repeat this to the user, so it carries no setup details.
UNAVAILABLE = (
    "Document search is unavailable right now. Answer without SL documents and say "
    "that the information could not be checked."
)

logger = logging.getLogger(__name__)

_index: HybridIndex | None = None
_failure: tuple[float, Exception] | None = None  # when the last build failed, and why
# The app can run several requests at once; only one of them should build the index.
_lock = threading.Lock()


def get_index() -> HybridIndex:
    global _index, _failure
    with _lock:
        if _index is None:
            if _failure and time.monotonic() - _failure[0] < RETRY_AFTER_SECONDS:
                raise RuntimeError("The index failed to build recently") from _failure[1]
            try:
                _index = build_index()
            except Exception as error:
                # Timed from the end of the attempt, which can itself take long.
                _failure = (time.monotonic(), error)
                raise
            _failure = None
        return _index


def build_index() -> HybridIndex:
    index = HybridIndex.from_folder()
    # With cached embeddings the model isn't loaded yet. Load it now, so that a
    # broken model counts as a failed build and the first search isn't slow.
    index.search("warm up", k=1, method="dense")
    return index


def set_index(index: HybridIndex | None) -> None:
    """Replace the index (tests, app warm-up). None rebuilds it on the next search."""
    global _index, _failure
    with _lock:
        _index, _failure = index, None


def warm_up() -> bool:
    """Build the index now, for app startup. Returns whether it is ready. Never raises."""
    try:
        get_index()
    except Exception:
        logger.exception("Document search is not ready")
        return False
    logger.info("Document search is ready")
    return True


def search_sl_info(query: str) -> ToolResult:
    """Return the best matching document chunks, labelled [S1], [S2], ... Never raises."""
    if not isinstance(query, str) or not query.strip():
        return ToolResult(
            text="The search query is empty. Call search_sl_info with the words to search for.",
            error=True,
        )
    try:
        hits = get_index().search(query, k=TOP_K)
        if not hits:
            return ToolResult(
                text="No documents matched. Try other words for the search query.", error=True
            )
        return format_hits(hits)
    except Exception:  # the caller relies on getting a ToolResult back
        logger.exception("search_sl_info failed for query %r", query)
        return ToolResult(text=UNAVAILABLE, error=True)


def source_title(hit: SearchHit) -> str:
    pages = hit.chunk.pages
    if not pages:
        return hit.chunk.title
    # Only PDF chapters have pages; these are the pages of the whole chapter.
    span = f"p. {pages[0]}" if len(pages) == 1 else f"pp. {pages[0]}–{pages[-1]}"
    return f"{hit.chunk.title} ({span})"


def format_hits(hits: list[SearchHit]) -> ToolResult:
    blocks, sources, length = [], [], 0
    for number, hit in enumerate(hits, start=1):
        label, title = f"S{number}", source_title(hit)
        block = f"[{label}] {title} — {hit.chunk.url}\n{hit.chunk.text}"
        added = len(block) + (2 if blocks else 0)  # 2 for the blank line between blocks
        if blocks and length + added > MAX_CHARS:
            break  # drop this block and everything ranked below it
        blocks.append(block[:MAX_CHARS])  # only the first block can still be too long
        sources.append(Source(label=label, title=title, url=hit.chunk.url))
        length += added
    return ToolResult(text="\n\n".join(blocks), sources=sources)

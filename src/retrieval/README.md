# Document retrieval

Hybrid search over the SL documents in `data/documents_sv/`, used by the [search_sl_info](../tools/search_tool.py) tool. Download the documents first with `python3 data/download.py`.

| Function | What it does |
| --- | --- |
| `load_documents(folder)` | Reads the JSON documents. PDF chapters link to the readable sl.se page. |
| `chunk_documents(docs, max_tokens=400, overlap_paragraphs=1)` | Packs whole paragraphs into chunks with the document title first. Neighbouring chunks share a paragraph. Paragraphs over half the limit are split at sentence ends, so the overlap always fits. |
| `tokenize(text)` | Lowercased words and numbers for BM25. Keeps å, ä and ö. |
| `rrf(rankings, k=60)` | Reciprocal Rank Fusion of lists of chunk indices. |
| `HybridIndex.from_folder()` | Builds the index and caches the embeddings in `data/index/`. |
| `HybridIndex.search(query, k=5, method="rrf")` | Ranked `SearchHit`s. `method` is `bm25`, `dense` or `rrf`. |
| `search_sl_info(query)` | Returns a `ToolResult` with `[S1]`-labelled chunks and their sources. Never raises. |
| `warm_up()` | Builds the index and loads the model, and returns whether search is ready. The app should call it at startup. A failed build is not retried for 60 seconds. |

```python
from src.tools.search_tool import search_sl_info

result = search_sl_info("pris enkelbiljett")
print(result.text)
```

The settings `DOCUMENTS_DIR`, `EMBEDDING_MODEL` and `INDEX_CACHE_DIR` are read from the environment. The first run downloads the embedding model.

## Tests and evaluation

```bash
python3 -m pytest                 # offline, no model needed
python3 eval/eval_retrieval.py    # real model and documents
```

The evaluation compares the three methods on [eval/questions.jsonl](../../eval/questions.jsonl) and writes [results/retrieval_summary.md](../../results/retrieval_summary.md), with one row per question, query type and method in `results/retrieval.csv`.

- **Query types:** each method runs once with the full `question` and once with `search_query`, a short keyword query like the one the app sends.
- **Scoring:** strict scores count only `expected_source`. Lenient scores also count the documents in `also_in`.
- **Measures:** hit@1, hit@3, hit@5 and MRR over the top 10 chunks, and how many blocks `search_sl_info` delivers.
- **Precision:** the set is small, so one question is worth a few percentage points and small differences are not meaningful.

## Known limitations

- English questions often miss pages that exist only in Swedish, such as the school tickets.
- BM25 has no stemming, so a Swedish compound (“förseningsersättning”) doesn't match its parts.
- The tool stops at 9,000 characters. On the evaluation questions that usually fits all 5 chunks, but sometimes only 4.
- PDF results show the page range of the whole chapter, not of the chunk.
- Token counts are estimated at 1.3 per word, but Swedish is closer to 1.6. Two chunks are slightly over the model's 512-token limit, so their last words are not embedded.

Possible future work: query translation, a reranker and stemming.

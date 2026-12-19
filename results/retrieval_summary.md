# Retrieval evaluation

30 questions (8 hybrid, 22 rag). One question is worth about 3.3 percentage points overall, and twice that within one language, so small differences are not meaningful.

- Date: 2026-12-19
- Model: intfloat/multilingual-e5-small
- Chunks: 178
- Top 10 chunks retrieved per question
- Blocks search_sl_info delivers within 9000 characters (of 5), question: median 5, maximum 5
- Blocks search_sl_info delivers within 9000 characters (of 5), keywords: median 5, maximum 5

Query type `question` searches with the full question. `keywords` searches with the short `search_query`, which is closer to what the app sends.

The questions and keyword queries are drafts that still need review by a team member.

## Query type: question. Strict: only the expected source counts

| Language | Method | Questions | hit@1 | hit@3 | hit@5 | MRR |
| --- | --- | --- | --- | --- | --- | --- |
| all | bm25 | 30 | 0.63 | 0.80 | 0.80 | 0.73 |
| all | dense | 30 | 0.73 | 0.83 | 0.87 | 0.80 |
| all | rrf | 30 | 0.73 | 0.90 | 0.90 | 0.82 |
| en | bm25 | 15 | 0.60 | 0.73 | 0.73 | 0.68 |
| en | dense | 15 | 0.67 | 0.73 | 0.73 | 0.71 |
| en | rrf | 15 | 0.67 | 0.87 | 0.87 | 0.78 |
| sv | bm25 | 15 | 0.67 | 0.87 | 0.87 | 0.77 |
| sv | dense | 15 | 0.80 | 0.93 | 1.00 | 0.88 |
| sv | rrf | 15 | 0.80 | 0.93 | 0.93 | 0.87 |

## Query type: question. Lenient: other documents that answer the question also count

| Language | Method | Questions | hit@1 | hit@3 | hit@5 | MRR |
| --- | --- | --- | --- | --- | --- | --- |
| all | bm25 | 30 | 0.67 | 0.83 | 0.87 | 0.76 |
| all | dense | 30 | 0.77 | 0.87 | 0.90 | 0.83 |
| all | rrf | 30 | 0.77 | 0.97 | 0.97 | 0.86 |
| en | bm25 | 15 | 0.60 | 0.73 | 0.80 | 0.69 |
| en | dense | 15 | 0.73 | 0.80 | 0.80 | 0.78 |
| en | rrf | 15 | 0.73 | 0.93 | 0.93 | 0.83 |
| sv | bm25 | 15 | 0.73 | 0.93 | 0.93 | 0.83 |
| sv | dense | 15 | 0.80 | 0.93 | 1.00 | 0.88 |
| sv | rrf | 15 | 0.80 | 1.00 | 1.00 | 0.89 |

## Query type: keywords. Strict: only the expected source counts

| Language | Method | Questions | hit@1 | hit@3 | hit@5 | MRR |
| --- | --- | --- | --- | --- | --- | --- |
| all | bm25 | 30 | 0.63 | 0.73 | 0.80 | 0.70 |
| all | dense | 30 | 0.80 | 0.87 | 0.90 | 0.83 |
| all | rrf | 30 | 0.77 | 0.83 | 0.87 | 0.81 |
| en | bm25 | 15 | 0.53 | 0.73 | 0.73 | 0.63 |
| en | dense | 15 | 0.73 | 0.80 | 0.80 | 0.76 |
| en | rrf | 15 | 0.73 | 0.73 | 0.80 | 0.75 |
| sv | bm25 | 15 | 0.73 | 0.73 | 0.87 | 0.78 |
| sv | dense | 15 | 0.87 | 0.93 | 1.00 | 0.91 |
| sv | rrf | 15 | 0.80 | 0.93 | 0.93 | 0.87 |

## Query type: keywords. Lenient: other documents that answer the question also count

| Language | Method | Questions | hit@1 | hit@3 | hit@5 | MRR |
| --- | --- | --- | --- | --- | --- | --- |
| all | bm25 | 30 | 0.77 | 0.83 | 0.87 | 0.81 |
| all | dense | 30 | 0.87 | 0.90 | 0.93 | 0.88 |
| all | rrf | 30 | 0.87 | 0.87 | 0.90 | 0.88 |
| en | bm25 | 15 | 0.67 | 0.80 | 0.80 | 0.73 |
| en | dense | 15 | 0.80 | 0.87 | 0.87 | 0.82 |
| en | rrf | 15 | 0.80 | 0.80 | 0.87 | 0.81 |
| sv | bm25 | 15 | 0.87 | 0.87 | 0.93 | 0.89 |
| sv | dense | 15 | 0.93 | 0.93 | 1.00 | 0.95 |
| sv | rrf | 15 | 0.93 | 0.93 | 0.93 | 0.94 |

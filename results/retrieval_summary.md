# Retrieval evaluation

- Date: 2026-12-19
- Model: intfloat/multilingual-e5-small
- Chunks: 178
- Top 10 chunks retrieved per question
- Blocks search_sl_info delivers within 9000 characters (of 5): median 5, maximum 5

The questions are drafts that still need review by a team member.

## Strict: only the expected source counts

| Language | Method | Questions | hit@1 | hit@3 | hit@5 | MRR |
| --- | --- | --- | --- | --- | --- | --- |
| all | bm25 | 24 | 0.58 | 0.79 | 0.79 | 0.69 |
| all | dense | 24 | 0.75 | 0.83 | 0.88 | 0.81 |
| all | rrf | 24 | 0.71 | 0.88 | 0.88 | 0.80 |
| en | bm25 | 12 | 0.58 | 0.75 | 0.75 | 0.68 |
| en | dense | 12 | 0.75 | 0.75 | 0.75 | 0.76 |
| en | rrf | 12 | 0.67 | 0.83 | 0.83 | 0.76 |
| sv | bm25 | 12 | 0.58 | 0.83 | 0.83 | 0.71 |
| sv | dense | 12 | 0.75 | 0.92 | 1.00 | 0.85 |
| sv | rrf | 12 | 0.75 | 0.92 | 0.92 | 0.83 |

## Lenient: other documents that answer the question also count

| Language | Method | Questions | hit@1 | hit@3 | hit@5 | MRR |
| --- | --- | --- | --- | --- | --- | --- |
| all | bm25 | 24 | 0.62 | 0.83 | 0.88 | 0.74 |
| all | dense | 24 | 0.79 | 0.88 | 0.92 | 0.85 |
| all | rrf | 24 | 0.75 | 0.96 | 0.96 | 0.85 |
| en | bm25 | 12 | 0.58 | 0.75 | 0.83 | 0.69 |
| en | dense | 12 | 0.83 | 0.83 | 0.83 | 0.85 |
| en | rrf | 12 | 0.75 | 0.92 | 0.92 | 0.83 |
| sv | bm25 | 12 | 0.67 | 0.92 | 0.92 | 0.79 |
| sv | dense | 12 | 0.75 | 0.92 | 1.00 | 0.85 |
| sv | rrf | 12 | 0.75 | 1.00 | 1.00 | 0.86 |

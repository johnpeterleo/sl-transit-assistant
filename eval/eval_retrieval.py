"""Compare BM25, dense and RRF retrieval on the question set.

Run from the repo root: python3 eval/eval_retrieval.py
"""

import csv
import json
import statistics
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # so that src can be imported when run as a script

from src.retrieval.index import METHODS, HybridIndex, read_settings  # noqa: E402
from src.tools.search_tool import MAX_CHARS, TOP_K as TOOL_TOP_K, format_hits  # noqa: E402

QUESTIONS_FILE = ROOT / "eval" / "questions.jsonl"
RESULTS_DIR = ROOT / "results"
TOP_K = 10
# Strict counts only expected_source. Lenient also counts the documents in also_in.
SCORINGS = {"strict": "", "lenient": "_lenient"}


def load_questions():
    lines = QUESTIONS_FILE.read_text(encoding="utf-8").splitlines()
    questions = [json.loads(line) for line in lines if line.strip()]
    return [question for question in questions if question.get("expected_source")]


def first_rank(doc_ids, accepted):
    """1-based rank of the first chunk from an accepted document, or None."""
    return next((rank for rank, doc in enumerate(doc_ids, start=1) if doc in accepted), None)


def evaluate(index, questions):
    rows = []
    for question in questions:
        strict = {Path(question["expected_source"]).stem}
        accepted = {
            "strict": strict,
            "lenient": strict | {Path(name).stem for name in question.get("also_in", [])},
        }
        for method in METHODS:
            hits = index.search(question["question"], k=TOP_K, method=method)
            doc_ids = [hit.chunk.id.rsplit("#", 1)[0] for hit in hits]
            row = {"id": question["id"], "language": question["language"], "method": method}
            for scoring, suffix in SCORINGS.items():
                rank = first_rank(doc_ids, accepted[scoring])
                row[f"rank{suffix}"] = rank
                row[f"hit1{suffix}"] = int(rank == 1)
                row[f"hit3{suffix}"] = int(rank is not None and rank <= 3)
                row[f"hit5{suffix}"] = int(rank is not None and rank <= 5)
                row[f"rr{suffix}"] = round(1 / rank, 4) if rank else 0.0
            rows.append(row)
    return rows


def delivered_blocks(index, questions):
    """How many of the tool's results fit within its character cap, per question."""
    return [
        len(format_hits(index.search(question["question"], k=TOOL_TOP_K)).sources)
        for question in questions
    ]


def table(rows, suffix):
    lines = [
        "| Language | Method | Questions | hit@1 | hit@3 | hit@5 | MRR |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for language in ("all", "en", "sv"):
        for method in METHODS:
            selected = [row for row in rows if row["method"] == method
                        and language in ("all", row["language"])]
            if not selected:
                continue
            means = [sum(row[key + suffix] for row in selected) / len(selected)
                     for key in ("hit1", "hit3", "hit5", "rr")]
            values = " | ".join(f"{mean:.2f}" for mean in means)
            lines.append(f"| {language} | {method} | {len(selected)} | {values} |")
    return "\n".join(lines)


def main():
    index = HybridIndex.from_folder()
    questions = load_questions()
    if not questions:
        sys.exit(f"No question in {QUESTIONS_FILE} has an expected_source, so there is nothing to evaluate.")
    rows = evaluate(index, questions)
    blocks = delivered_blocks(index, questions)

    RESULTS_DIR.mkdir(exist_ok=True)
    with (RESULTS_DIR / "retrieval.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    summary = "\n".join([
        "# Retrieval evaluation",
        "",
        f"- Date: {date.today().isoformat()}",
        f"- Model: {read_settings().embedding_model}",
        f"- Chunks: {len(index.chunks)}",
        f"- Top {TOP_K} chunks retrieved per question",
        f"- Blocks search_sl_info delivers within {MAX_CHARS} characters (of {TOOL_TOP_K}): "
        f"median {statistics.median(blocks):g}, maximum {max(blocks)}",
        "",
        "The questions are drafts that still need review by a team member.",
        "",
        "## Strict: only the expected source counts",
        "",
        table(rows, SCORINGS["strict"]),
        "",
        "## Lenient: other documents that answer the question also count",
        "",
        table(rows, SCORINGS["lenient"]),
        "",
    ])
    (RESULTS_DIR / "retrieval_summary.md").write_text(summary, encoding="utf-8")
    print(summary)


if __name__ == "__main__":
    main()

"""Chunk the course documents and print a short report."""

import re
import sys
from pathlib import Path
from statistics import mean, median

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tutor.chunking import ChunkConfig, chunk_document, find_coverage_issues  # noqa: E402
from tutor.ingestion import load_documents  # noqa: E402

PREVIEW_CHARS = 280

# Canvas lines that describe one student's submission or LMS settings rather
# than course content; reported here as candidates for filtering at indexing.
LMS_LINE = re.compile(
    r"^\s*(?:#+\s*)?(?:Score:.*|Points:\s*\d+/\d+|\d+/\d+\s+Points|Anonymous Grading:?.*"
    r"|\d+\s+Attempts Allowed|Attempts|Available:.*|no|yes)\s*$",
    re.IGNORECASE,
)


def preview(chunk) -> str:
    text = " ".join(chunk.content.split())
    return text if len(text) <= PREVIEW_CHARS else text[:PREVIEW_CHARS] + " …"


def print_chunk(label: str, chunk) -> None:
    print(f"\n--- {label}: {chunk.filename} #{chunk.chunk_index} ---")
    print(f"  chunk_id:   {chunk.chunk_id}   doc_id: {chunk.doc_id}")
    print(f"  source:     {chunk.source_type}   pdf: {chunk.source_pdf or '(none)'}")
    print(f"  path:       {chunk.relative_path}")
    print(f"  location:   {chunk.page_label or '(none)'}")
    print(f"  sections:   {' | '.join(chunk.section_headings) or '(none)'}")
    print(f"  tokens:     {chunk.token_count}{' (oversized)' if chunk.oversized else ''}"
          f"   chars {chunk.char_start}–{chunk.char_end}   overlap {chunk.overlap_chars}")
    print("  context:")
    for line in chunk.context.splitlines():
        print(f"    {line}")
    print(f"  preview:    {preview(chunk)}")


def main() -> int:
    config = ChunkConfig()
    ingestion = load_documents()
    chunks, problems = [], []
    for doc in ingestion.documents:
        doc_chunks = chunk_document(doc, config)
        chunks.extend(doc_chunks)
        problems += [f"{doc.relative_path}: {issue}" for issue in find_coverage_issues(doc, doc_chunks)]

    sizes = [chunk.token_count for chunk in chunks]
    print(f"Documents: {len(ingestion.documents)}   Chunks: {len(chunks)}")
    print(f"Budget: target {config.target_tokens}, max {config.max_tokens}, "
          f"min {config.min_tokens} tokens (estimated, full chunk text)")
    print(f"Chunk tokens: avg {mean(sizes):.0f}, median {median(sizes):.0f}, "
          f"min {min(sizes)}, max {max(sizes)}, total {sum(sizes):,}")

    print("\nChunks per document:")
    for doc in ingestion.documents:
        doc_chunks = [c for c in chunks if c.doc_id == doc.doc_id]
        doc_sizes = [c.token_count for c in doc_chunks]
        pdf = f"  <- {doc_chunks[0].source_pdf}" if doc_chunks[0].source_pdf else ""
        print(f"  {len(doc_chunks):>3}  {doc.relative_path:<62} "
              f"tokens {min(doc_sizes)}–{max(doc_sizes)}{pdf}")

    small = [c for c in chunks if c.token_count < config.min_tokens]
    oversized = [c for c in chunks if c.oversized]
    print(f"\nSmall chunks (< {config.min_tokens} tokens, kept whole by design): {len(small)}")
    for chunk in small:
        print(f"  {chunk.token_count:>4}  {chunk.filename} #{chunk.chunk_index}  {chunk.section_heading}")
    print(f"Oversized chunks (unsplittable content above {config.max_tokens}): {len(oversized)}")
    for chunk in oversized:
        print(f"  {chunk.token_count:>4}  {chunk.filename} #{chunk.chunk_index}  {chunk.section_heading}")
    print(f"Chunks with overlap: {sum(1 for c in chunks if c.overlap_chars)}   "
          f"with repaired fences: {sum(1 for c in chunks if c.fence_open or c.fence_close)}")

    print(f"\nCoverage issues: {len(problems)}")
    for problem in problems:
        print(f"  - {problem}")
    for warning in ingestion.warnings:
        print(f"  ingestion warning: {warning}")

    print("\nSlide grouping (multi-slide chunks):")
    for chunk in chunks:
        if chunk.page_start is not None and chunk.page_start != chunk.page_end:
            titles = [h.split(" — ", 1)[-1] for h in chunk.section_headings if " — " in h]
            print(f"  {chunk.filename[:28]:<28} {chunk.page_label:<13} {'; '.join(titles)}")

    print("\nCanvas lines that look like personal grades or LMS settings:")
    for doc in ingestion.documents:
        if doc.source_type != "canvas":
            continue
        for number, line in enumerate(doc.content.splitlines(), start=1):
            if LMS_LINE.match(line):
                print(f"  {doc.filename}:{number}: {line.strip()}")

    def first(predicate):
        return next((chunk for chunk in chunks if predicate(chunk)), None)

    samples = {
        "lecture slides": first(lambda c: (c.page_label or "").startswith("Slides")),
        "syllabus table": first(lambda c: "| Graded component" in c.content),
        "code block": first(lambda c: "```python" in c.content),
        "canvas page": first(lambda c: c.source_type == "canvas"),
        "largest": max(chunks, key=lambda c: c.token_count, default=None),
        "smallest": min(chunks, key=lambda c: c.token_count, default=None),
    }

    print("\nRepresentative chunks:")
    for label, chunk in samples.items():
        if chunk:
            print_chunk(label, chunk)

    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

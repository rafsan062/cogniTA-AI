"""Ask questions against the course index and show the retrieved chunks.

    python scripts/test_retrieval.py "What is overfitting?"
    python scripts/test_retrieval.py            # interactive
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tutor.retrieval import TOP_K, retrieve  # noqa: E402

PREVIEW_CHARS = 220


def show(question: str, k: int) -> None:
    print(f"\nQ: {question}")
    for rank, hit in enumerate(retrieve(question, k=k), start=1):
        meta = hit.metadata
        source = meta.get("source_pdf") or meta["filename"]
        location = meta.get("page_label", "")
        body = hit.text.split("\n\n", 1)[-1]
        preview = " ".join(body.split())[:PREVIEW_CHARS]
        print(f"  {rank}. [{hit.distance:.3f}] {source}{', ' + location if location else ''}")
        print(f"     {meta['section_heading']}")
        print(f"     {preview} …")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("questions", nargs="*")
    parser.add_argument("-k", type=int, default=TOP_K)
    args = parser.parse_args()

    for question in args.questions:
        show(question, args.k)
    if args.questions:
        return
    while question := input("\nQuestion (blank to quit): ").strip():
        show(question, args.k)


if __name__ == "__main__":
    main()

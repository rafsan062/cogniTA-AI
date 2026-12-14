"""Run document ingestion and print a short report."""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tutor.ingestion import (  # noqa: E402
    DEFAULT_SOURCES,
    PROJECT_ROOT,
    discover_markdown_files,
    load_documents,
)


def main() -> int:
    result = load_documents()
    documents = result.documents

    print(f"Loaded {len(documents)} documents\n")
    width = max((len(doc.relative_path) for doc in documents), default=0)
    for doc in documents:
        print(f"  {doc.source_type:<14} {doc.relative_path:<{width}}  {len(doc.content):>7,} chars")

    by_source = Counter(doc.source_type for doc in documents)
    total_chars = sum(len(doc.content) for doc in documents)
    print(f"\nBy source: {dict(by_source)}")
    print(f"Total characters: {total_chars:,}")

    print(f"\nWarnings ({len(result.warnings)}):")
    for warning in result.warnings:
        print(f"  - {warning}")
    if not result.warnings:
        print("  none")

    expected = Counter(
        path.resolve().relative_to(PROJECT_ROOT).as_posix()
        for directory in DEFAULT_SOURCES.values()
        if (PROJECT_ROOT / directory).is_dir()
        for path in discover_markdown_files(PROJECT_ROOT / directory)
    )
    loaded = Counter(doc.relative_path for doc in documents)
    missing = sorted(set(expected) - set(loaded))
    duplicated = sorted(path for path, count in loaded.items() if count > 1)

    print("\nCoverage check:")
    if missing or duplicated:
        for path in missing:
            print(f"  missing: {path}")
        for path in duplicated:
            print(f"  loaded more than once: {path}")
        return 1
    print(f"  all {len(expected)} expected Markdown files loaded exactly once")
    return 0


if __name__ == "__main__":
    sys.exit(main())

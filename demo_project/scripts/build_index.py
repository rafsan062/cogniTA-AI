"""Chunk the course documents, embed them, and rebuild the ChromaDB index."""

import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tutor.chunking import chunk_documents  # noqa: E402
from tutor.embeddings import embed_model_name  # noqa: E402
from tutor.ingestion import PROJECT_ROOT, load_documents  # noqa: E402
from tutor.retrieval import COLLECTION, build_index, chroma_dir  # noqa: E402


def main() -> int:
    started = time.perf_counter()
    ingestion = load_documents()
    chunks = chunk_documents(ingestion.documents)
    collection = build_index(chunks)
    stored = collection.get(include=[])["ids"]

    print(f"Documents: {len(ingestion.documents)}   Chunks: {len(chunks)}")
    print(f"Indexed:   {collection.count()} ({len(set(stored))} unique ids) "
          f"with {embed_model_name()} in {time.perf_counter() - started:.1f}s")
    print(f"By source: {dict(Counter(chunk.source_type for chunk in chunks))}")
    print(f"Store:     {chroma_dir().relative_to(PROJECT_ROOT)} (collection '{COLLECTION}')")
    for warning in ingestion.warnings:
        print(f"Warning:   {warning}")

    ok = collection.count() == len(chunks) and set(stored) == {c.chunk_id for c in chunks}
    if not ok:
        print("Index does not match the chunk set")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

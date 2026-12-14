"""Store course chunks in ChromaDB and retrieve them for student questions."""

from dataclasses import dataclass
from pathlib import Path

import chromadb
from chromadb.config import Settings

from tutor.chunking import Chunk, chunk_documents
from tutor.embeddings import embed_backend, embed_chunks, embed_query
from tutor.ingestion import PROJECT_ROOT, load_documents

# EmbeddingGemma vectors stay in storage/chroma. FastEmbed uses its own folder:
# the two models are different sizes, so they cannot share a collection.
CHROMA_DIR = PROJECT_ROOT / "storage/chroma"
COLLECTION = "course_chunks"
TOP_K = 3


def chroma_dir() -> Path:
    folder = "chroma-bge" if embed_backend() == "fastembed" else "chroma"
    return PROJECT_ROOT / "storage" / folder


@dataclass
class RetrievedChunk:
    chunk_id: str
    text: str
    metadata: dict
    distance: float


def _client(path: Path) -> chromadb.ClientAPI:
    return chromadb.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))


def get_collection(path: Path | None = None):
    return _client(path or chroma_dir()).get_collection(COLLECTION, embedding_function=None)


def chunk_metadata(chunk: Chunk) -> dict:
    metadata = {
        "doc_id": chunk.doc_id,
        "chunk_index": chunk.chunk_index,
        "filename": chunk.filename,
        "relative_path": chunk.relative_path,
        "source_type": chunk.source_type,
        "source_pdf": chunk.source_pdf,
        "document_title": chunk.document_title,
        "section_heading": chunk.section_heading,
        "section_headings": " | ".join(chunk.section_headings),
        "page_label": chunk.page_label,
        "page_start": chunk.page_start,
        "page_end": chunk.page_end,
    }
    return {key: value for key, value in metadata.items() if value is not None}


def build_index(chunks: list[Chunk], path: Path | None = None):
    """Upsert ``chunks`` and delete any stored ids that are no longer produced."""
    path = path or chroma_dir()
    collection = _client(path).get_or_create_collection(
        COLLECTION, embedding_function=None, configuration={"hnsw": {"space": "cosine"}}
    )
    current = {chunk.chunk_id for chunk in chunks}
    stale = [chunk_id for chunk_id in collection.get(include=[])["ids"] if chunk_id not in current]
    if stale:
        collection.delete(ids=stale)
    collection.upsert(
        ids=[chunk.chunk_id for chunk in chunks],
        documents=[chunk.text for chunk in chunks],
        metadatas=[chunk_metadata(chunk) for chunk in chunks],
        embeddings=embed_chunks(chunks),
    )
    return collection


def ensure_index(path: Path | None = None):
    """Return the course collection, building it when this machine does not have one."""
    path = path or chroma_dir()
    documents = load_documents().documents
    if not documents:
        raise RuntimeError("No course documents found. Add files under course/ before starting.")
    chunks = chunk_documents(documents)
    try:
        collection = get_collection(path)
        if collection.count() == len(chunks):
            return collection
    except Exception:
        pass
    return build_index(chunks, path)


def retrieve(question: str, k: int = TOP_K, collection=None) -> list[RetrievedChunk]:
    collection = collection or get_collection()
    result = collection.query(
        query_embeddings=[embed_query(question)],
        n_results=k,
        include=["documents", "metadatas", "distances"],
    )
    return [
        RetrievedChunk(chunk_id, text, metadata, distance)
        for chunk_id, text, metadata, distance in zip(
            result["ids"][0], result["documents"][0], result["metadatas"][0], result["distances"][0]
        )
    ]

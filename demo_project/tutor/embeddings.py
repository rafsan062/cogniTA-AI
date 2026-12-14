"""Embed course chunks and questions locally.

Ollama EmbeddingGemma is the default. Set EMBED_BACKEND=fastembed to use
BAAI/bge-small-en-v1.5 on CPU, which is what Streamlit Community Cloud runs.
Documents and queries always go through the same model.
"""

import os

from tutor.chunking import Chunk

EMBED_MODEL = "embeddinggemma"
FASTEMBED_MODEL = "BAAI/bge-small-en-v1.5"
BATCH_SIZE = 16

# Prompt formats recommended for EmbeddingGemma retrieval.
DOCUMENT_PREFIX = "title: none | text: "
QUERY_PREFIX = "task: search result | query: "

_fastembed_model = None


def embed_backend() -> str:
    return os.environ.get("EMBED_BACKEND", "ollama")


def embed_model_name() -> str:
    return FASTEMBED_MODEL if embed_backend() == "fastembed" else EMBED_MODEL


def _ollama_embed(texts: list[str]) -> list[list[float]]:
    from ollama import embed

    vectors: list[list[float]] = []
    for start in range(0, len(texts), BATCH_SIZE):
        batch = texts[start : start + BATCH_SIZE]
        vectors.extend(embed(model=EMBED_MODEL, input=batch).embeddings)
    return vectors


def _model():
    global _fastembed_model
    if _fastembed_model is None:
        from fastembed import TextEmbedding

        _fastembed_model = TextEmbedding(FASTEMBED_MODEL)
    return _fastembed_model


def _as_lists(vectors) -> list[list[float]]:
    return [vector.tolist() for vector in vectors]


def embed_texts(texts: list[str]) -> list[list[float]]:
    backend = embed_backend()
    if backend == "fastembed":
        # passage_embed and query_embed are this model's two entry points.
        return _as_lists(_model().passage_embed(texts))
    if backend == "ollama":
        return _ollama_embed([DOCUMENT_PREFIX + text for text in texts])
    raise RuntimeError(f"Unknown EMBED_BACKEND {backend!r}. Use 'ollama' or 'fastembed'.")


def embed_chunks(chunks: list[Chunk]) -> list[list[float]]:
    return embed_texts([chunk.text for chunk in chunks])


def embed_query(question: str) -> list[float]:
    backend = embed_backend()
    if backend == "fastembed":
        return next(iter(_model().query_embed(question))).tolist()
    if backend == "ollama":
        return _ollama_embed([QUERY_PREFIX + question])[0]
    raise RuntimeError(f"Unknown EMBED_BACKEND {backend!r}. Use 'ollama' or 'fastembed'.")

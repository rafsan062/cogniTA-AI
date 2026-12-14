"""Connect retrieval, the Socratic prompt, and the LLM into a tutoring conversation."""

import os
from collections.abc import Iterator
from dataclasses import dataclass, field

from tutor.embeddings import embed_backend
from tutor.llm import stream_chat
from tutor.retrieval import TOP_K, RetrievedChunk, retrieve
from tutor.socratic import build_messages

# Cosine distance on this corpus. Course questions land under ~0.38 with
# FastEmbed and off-topic ones start around 0.42. EmbeddingGemma's gap is ~0.8.
OLLAMA_MAX_DISTANCE = 0.75
FASTEMBED_MAX_DISTANCE = 0.40
MAX_DISTANCE = OLLAMA_MAX_DISTANCE
MAX_TURNS = 6


def max_distance() -> float:
    override = os.environ.get("MAX_DISTANCE")
    if override:
        return float(override)
    if embed_backend() == "fastembed":
        return FASTEMBED_MAX_DISTANCE
    return OLLAMA_MAX_DISTANCE


@dataclass
class Tutor:
    collection: object = None
    k: int = TOP_K
    history: list[dict] = field(default_factory=list)
    sources: list[RetrievedChunk] = field(default_factory=list)

    def ask(self, message: str) -> Iterator[str]:
        """Stream the tutor's reply; ``sources`` and ``history`` update as it runs."""
        hits = retrieve(self._query(message), k=self.k, collection=self.collection)
        self.sources = [hit for hit in hits if hit.distance <= max_distance()]

        reply = []
        for piece in stream_chat(build_messages(self.history, message, self.sources)):
            reply.append(piece)
            yield piece

        self.history += [{"role": "user", "content": message}, {"role": "assistant", "content": "".join(reply)}]
        del self.history[: -2 * MAX_TURNS]

    def _query(self, message: str) -> str:
        """Short follow-ups ("I think it memorizes?") need the previous question to retrieve well."""
        previous = [m["content"] for m in self.history if m["role"] == "user"][-1:]
        return " ".join(previous + [message])

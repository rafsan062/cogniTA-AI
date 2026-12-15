"""Decoupled classification interface for future AI-assisted content triage.

This module intentionally has zero AI/ML/LLM dependencies. Future classifiers
(e.g., local or cloud LLM/VLM adapters) implement the ``ContentClassifier``
protocol and receive only sanitized metadata and short safe excerpts—never raw
quiz answer keys or redacted credentials.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from cognita.ingestion.canvas.models import ClassificationInput, ClassificationSignal


@runtime_checkable
class ContentClassifier(Protocol):
    """Protocol for pluggable deterministic or AI-assisted classifiers."""

    def classify(self, item: ClassificationInput) -> ClassificationSignal:
        """Return an advisory classification signal for one sanitized item."""
        ...


class NoOpClassifier:
    """Default offline classifier that defers entirely to deterministic rules."""

    def classify(self, item: ClassificationInput) -> ClassificationSignal:
        return ClassificationSignal(
            suggested_role="ambiguous",
            confidence=0.0,
            rationale="No-op classifier active; deterministic rules only.",
            provider="noop",
        )


__all__ = [
    "ClassificationInput",
    "ClassificationSignal",
    "ContentClassifier",
    "NoOpClassifier",
]

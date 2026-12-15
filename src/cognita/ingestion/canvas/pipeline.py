"""End-to-end public facade for the Canvas ingestion & content selection engine."""

from __future__ import annotations

from pathlib import Path

from cognita.ingestion.canvas.classifier import ContentClassifier
from cognita.ingestion.canvas.export import export_ingestion_artifacts
from cognita.ingestion.canvas.extractor import extract_cartridge
from cognita.ingestion.canvas.graph import reconstruct_course_graph
from cognita.ingestion.canvas.models import (
    IngestionOutput,
    IngestionRequest,
    OverrideManifest,
)
from cognita.ingestion.canvas.parsers import parse_course_catalog
from cognita.ingestion.canvas.selection import select_course_content


def load_override_manifest(path: Path | str) -> OverrideManifest:
    """Load and validate an instructor override JSON file."""
    return OverrideManifest.model_validate_json(Path(path).read_text(encoding="utf-8"))


def ingest_canvas_course(
    request: IngestionRequest,
    *,
    classifier: ContentClassifier | None = None,
) -> IngestionOutput:
    """Execute Stages 1–5 end to end and emit versioned downstream artifacts."""
    extraction = extract_cartridge(
        source_path=request.source_path,
        workspace_dir=request.workspace_dir,
        limits=request.extraction_limits,
    )
    catalog = parse_course_catalog(extraction)
    graph = reconstruct_course_graph(catalog)
    selection = select_course_content(
        graph,
        catalog,
        policy=request.policy,
        overrides=request.overrides,
        classifier=classifier,
    )
    manifest, artifact_paths = export_ingestion_artifacts(
        workspace_dir=request.workspace_dir,
        extraction=extraction,
        catalog=catalog,
        graph=graph,
        selection=selection,
    )
    return IngestionOutput(
        extraction=extraction,
        catalog=catalog,
        graph=graph,
        selection=selection,
        manifest=manifest,
        artifact_paths=artifact_paths,
    )

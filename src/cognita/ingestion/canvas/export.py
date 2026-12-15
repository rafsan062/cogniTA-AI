"""Stage 5: Versioned downstream manifest, JSONL, and audit artifact emission."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from cognita.ingestion.canvas.models import (
    CourseCatalog,
    CourseGraph,
    ExtractionResult,
    IngestionManifest,
    SelectionDisposition,
    SelectionResult,
)

ARTIFACT_FILENAMES: dict[str, str] = {
    "manifest": "manifest.v1.json",
    "canvas_native": "canvas_native.v1.jsonl",
    "course_graph": "course_graph.v1.json",
    "review_queue": "review_queue.v1.json",
    "exclusion_audit": "exclusion_audit.v1.json",
    "diagnostics": "diagnostics.v1.json",
}


class ExportSafetyError(RuntimeError):
    """Raised if a restricted or unapproved item attempts to cross the export boundary."""


def _verify_export_safety_invariants(selection: SelectionResult) -> None:
    """Belt-and-suspenders check before writing downstream handoff artifacts."""
    restricted_unapproved_assets = {
        tid
        for tid, dec in selection.decisions.items()
        if tid.startswith("asset:") and dec.is_restricted and not dec.effective_included
    }
    restricted_unapproved_units = {
        tid
        for tid, dec in selection.decisions.items()
        if not tid.startswith("asset:") and dec.is_restricted and not dec.effective_included
    }

    for unit in selection.selected_canvas_units:
        if not unit.selection.effective_included or unit.selection.disposition == SelectionDisposition.AUTO_EXCLUDE:
            raise ExportSafetyError(f"Non-included canvas unit {unit.unit_id!r} reached export.")
        if unit.selection.is_restricted and not unit.selection.override_applied:
            raise ExportSafetyError(
                f"Unapproved restricted canvas unit {unit.unit_id!r} reached export."
            )
        for aid in unit.linked_asset_ids:
            if aid in restricted_unapproved_assets:
                raise ExportSafetyError(
                    f"Canvas unit {unit.unit_id!r} links restricted unapproved asset {aid!r}."
                )
        for vis in unit.embedded_visuals:
            if vis.asset_id in restricted_unapproved_assets:
                raise ExportSafetyError(
                    f"Canvas unit {unit.unit_id!r} embeds restricted unapproved visual {vis.asset_id!r}."
                )
        for aid in restricted_unapproved_assets:
            uri = f"cognita://asset/{aid}"
            if uri in unit.sanitized_html or uri in unit.normalized_markdown:
                raise ExportSafetyError(
                    f"Canvas unit {unit.unit_id!r} still contains restricted URI {uri!r}."
                )
        for nid in restricted_unapproved_units:
            uri = f"cognita://node/{nid}"
            if uri in unit.sanitized_html or uri in unit.normalized_markdown:
                raise ExportSafetyError(
                    f"Canvas unit {unit.unit_id!r} still contains restricted URI {uri!r}."
                )

    for sfile in selection.selected_staged_files:
        if not sfile.selection.effective_included or sfile.selection.disposition == SelectionDisposition.AUTO_EXCLUDE:
            raise ExportSafetyError(f"Non-included staged file {sfile.asset_id!r} reached export.")
        if sfile.selection.is_restricted and not sfile.selection.override_applied:
            raise ExportSafetyError(
                f"Unapproved restricted staged file {sfile.asset_id!r} reached export."
            )


def export_ingestion_artifacts(
    *,
    workspace_dir: Path | str,
    extraction: ExtractionResult,
    catalog: CourseCatalog,
    graph: CourseGraph,
    selection: SelectionResult,
) -> tuple[IngestionManifest, dict[str, str]]:
    """Write versioned JSON/JSONL handoff and audit artifacts to ``workspace_dir``."""
    _verify_export_safety_invariants(selection)

    ws = Path(workspace_dir)
    ws.mkdir(parents=True, exist_ok=True)

    manifest = IngestionManifest(
        generated_at=datetime.now(timezone.utc).isoformat(),
        course_identity=catalog.course_identity,
        course_layout_profile=graph.course_layout_profile,
        policy=selection.policy,
        summary=selection.summary,
        selected_canvas_units=selection.selected_canvas_units,
        selected_staged_files=selection.selected_staged_files,
        artifact_files=dict(ARTIFACT_FILENAMES),
    )

    written_paths: dict[str, str] = {}

    # 1. manifest.v1.json
    manifest_path = ws / ARTIFACT_FILENAMES["manifest"]
    manifest_path.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
    written_paths["manifest"] = str(manifest_path.resolve())

    # 2. canvas_native.v1.jsonl
    jsonl_path = ws / ARTIFACT_FILENAMES["canvas_native"]
    with jsonl_path.open("w", encoding="utf-8") as fh:
        for unit in selection.selected_canvas_units:
            fh.write(unit.model_dump_json() + "\n")
    written_paths["canvas_native"] = str(jsonl_path.resolve())

    # 3. course_graph.v1.json
    graph_path = ws / ARTIFACT_FILENAMES["course_graph"]
    graph_path.write_text(graph.model_dump_json(indent=2), encoding="utf-8")
    written_paths["course_graph"] = str(graph_path.resolve())

    # 4. review_queue.v1.json
    review_path = ws / ARTIFACT_FILENAMES["review_queue"]
    review_payload = [item.model_dump(mode="json") for item in selection.review_queue]
    review_path.write_text(json.dumps(review_payload, indent=2), encoding="utf-8")
    written_paths["review_queue"] = str(review_path.resolve())

    # 5. exclusion_audit.v1.json
    excl_path = ws / ARTIFACT_FILENAMES["exclusion_audit"]
    excl_payload = [dec.model_dump(mode="json") for dec in selection.exclusions]
    excl_path.write_text(json.dumps(excl_payload, indent=2), encoding="utf-8")
    written_paths["exclusion_audit"] = str(excl_path.resolve())

    # 6. diagnostics.v1.json
    diag_path = ws / ARTIFACT_FILENAMES["diagnostics"]
    diag_payload = {
        "schema_version": "1.0",
        "extraction": [d.model_dump(mode="json") for d in extraction.diagnostics],
        "parsing": [d.model_dump(mode="json") for d in catalog.diagnostics],
        "graph": [d.model_dump(mode="json") for d in graph.diagnostics],
        "selection": [d.model_dump(mode="json") for d in selection.diagnostics],
        "redactions": [r.model_dump(mode="json") for r in graph.redactions],
        "unresolved_refs": [u.model_dump(mode="json") for u in graph.unresolved_refs],
    }
    diag_path.write_text(json.dumps(diag_payload, indent=2), encoding="utf-8")
    written_paths["diagnostics"] = str(diag_path.resolve())

    return manifest, written_paths

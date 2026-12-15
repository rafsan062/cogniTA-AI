"""Stage 2 entry point: parse a staged Canvas cartridge into a ``CourseCatalog``."""

from __future__ import annotations

from cognita.ingestion.canvas.models import CourseCatalog, DiagnosticEvent, ExtractionResult
from cognita.ingestion.canvas.parsers.course_settings import (
    parse_assignment_groups,
    parse_calendar_events,
    parse_course_identity,
    parse_files_meta,
    parse_modules,
    parse_rubrics,
)
from cognita.ingestion.canvas.parsers.manifest import parse_manifest
from cognita.ingestion.canvas.parsers.resources import (
    parse_assignments,
    parse_discussions,
    parse_file_assets,
    parse_quizzes,
    parse_wiki_pages,
)


def parse_course_catalog(extraction: ExtractionResult) -> CourseCatalog:
    """Parse manifest, Canvas settings, and all course resources into a typed catalog."""
    manifest, diagnostics = parse_manifest(extraction)
    all_diagnostics: list[DiagnosticEvent] = list(diagnostics)

    course_identity = parse_course_identity(extraction, manifest, all_diagnostics)
    modules = parse_modules(extraction, manifest, all_diagnostics)
    assignment_groups = parse_assignment_groups(extraction, manifest, all_diagnostics)
    rubrics = parse_rubrics(extraction, manifest, all_diagnostics)
    files_meta = parse_files_meta(extraction, manifest, all_diagnostics)
    calendar_events = parse_calendar_events(extraction, manifest, all_diagnostics)

    wiki_pages = parse_wiki_pages(extraction, manifest, all_diagnostics)
    assignments = parse_assignments(extraction, manifest, all_diagnostics)
    quizzes = parse_quizzes(extraction, manifest, all_diagnostics)
    discussions = parse_discussions(extraction, manifest, all_diagnostics)
    file_assets = parse_file_assets(extraction, manifest, files_meta)

    return CourseCatalog(
        course_identity=course_identity,
        manifest=manifest,
        modules=modules,
        assignment_groups=assignment_groups,
        rubrics=rubrics,
        wiki_pages=wiki_pages,
        assignments=assignments,
        quizzes=quizzes,
        discussions=discussions,
        file_assets=file_assets,
        calendar_events=calendar_events,
        diagnostics=tuple(all_diagnostics),
    )


__all__ = ["parse_course_catalog"]

# `cognita.ingestion.canvas`

Course-agnostic Canvas IMS Common Cartridge ingestion and content selection engine for **CogniTA AI V1**.

Designed as an independently testable Python library component with strict **Pydantic v2** data contracts and zero coupling to document processors (PyMuPDF/Docling), LLMs, vector stores, or UI frameworks. See `docs/design-docs/canvas_ingestion_design.md` for the full V1 architecture, content scope, and known limitations.

## Implemented Pipeline (Stages 1–5)

1. **Stage 1 — Safe Archive Extraction (`extractor.py`)**
   - Accepts either a `.imscc` ZIP archive or a pre-extracted directory with identical behavior.
   - Blocks zip-slip traversal, symlinks, non-regular files, entry-count floods, and streaming zip bombs.
   - Stages immutable file blobs by SHA-256 under `<workspace>/blobs/<sha256[:2]>/<sha256>`.
   - Preserves exact Unicode paths (`U+202F`, trailing spaces) with an exact + NFC dual lookup index.
   - Performs safe, read-only central-directory peeks of nested `.zip` archives without unpacking them.
   - Detects MIME types via magic bytes (`filetype`) with explicit support for `.doc`, `.docx`, `.pptx`, `.pdf`, `.ipynb`, and `.qti`.
2. **Stage 2 — Metadata Parsing (`parsers/`)**
   - XXE-safe (`defusedxml`), namespace-tolerant parsing of `imsmanifest.xml`, `course_settings/*.xml`, wiki pages, assignments, quizzes/QTI, discussions/announcements, rubrics, calendar events, and file visibility metadata.
   - Strips plaintext quiz `<access_code>` values and never persists raw QTI answer-key blocks (`<resprocessing>`, `<respcondition>`, `<itemfeedback>`).
3. **Stage 3 — Course Graph Reconstruction (`graph.py`)**
   - Resolves `$IMS-CC-FILEBASE$`, `$WIKI_REFERENCE$`, `$CANVAS_OBJECT_REFERENCE$` (including tri-ID graded discussions), and detects stale cross-course vs. unrewritten same-course Canvas links.
   - Unwraps Outlook Safe Links and redacts conferencing URLs, shared invite tokens, and sensitive query parameters across both attributes and bare text nodes.
   - Preserves embedded visuals (`<img>`) on pages and assignments as `EmbeddedVisualRef` records with decorative vs. educational hints.
   - Computes BFS reachability tiers (`TIER_0_ROOT`–`TIER_5_UNPUBLISHED`), detects course layout profile (`module_driven` vs. `files_only`), links `-N` sibling file versions, and deduplicates `web_resources/` blobs by SHA-256 while merging multi-parent provenance.
4. **Stage 4 — Deterministic Content Selection, Safety Guardrails & Overrides (`selection.py`, `classifier.py`)**
   - Enforces finalized V1 scope: includes active `.pdf`, `.pptx`, `.doc`, `.docx`, active Canvas pages, and published assignment instructions (merging attached rubrics); excludes discussions, announcements, standalone images, `.ipynb`, `.csv`/`.tsv`/`.xlsx`, `.zip`, unpublished items, gradebook placeholders, and calendar events.
   - Propagates restricted taint across all duplicate aliases, display names, nested ZIP central-directory peeks, quiz links, and inbound anchor texts of every SHA-256 asset group.
   - Neutralizes links to unapproved restricted or excluded targets and strips restricted/decorative `<img>` tags so zero restricted or dangling `cognita://` URIs appear in emitted HTML/Markdown.
   - Routes quizzes, exam/solution documents, and ambiguous unlinked (`TIER_4`) instructional documents to `NEEDS_REVIEW` (`effective_included=False`).
   - Enforces strict `OverrideManifest` validation: exact `content_sha256` verification, out-of-V1-scope rejection, and `explicit_restricted_approval=True` for restricted resources.
   - Exposes a pluggable `ContentClassifier` `Protocol` + `NoOpClassifier` (advisory escalation only; concrete AI model integration deferred).
5. **Stage 5 — Versioned Downstream Artifact Emission (`export.py`, `pipeline.py`)**
   - Runs belt-and-suspenders export safety checks (`ExportSafetyError`) before writing artifacts.
   - Emits versioned artifacts in `<workspace>`:
     - `manifest.v1.json` — full `IngestionManifest` (course identity, policy, summary, selected Canvas-native units, and staged file references)
     - `canvas_native.v1.jsonl` — one `SelectedCanvasNativeUnit` JSON record per line (sanitized HTML + Markdown + preserved embedded visuals)
     - `course_graph.v1.json` — full `CourseGraph`
     - `review_queue.v1.json` — fail-closed `ReviewQueueItem` records with ready-to-fill override templates
     - `exclusion_audit.v1.json` — full `SelectionDecision` audit trail for all excluded resources
     - `diagnostics.v1.json` — structured warnings, errors, and redaction events

## Quick Usage

```python
from cognita.ingestion.canvas import (
    IngestionRequest,
    ingest_canvas_course,
    load_override_manifest,
)

# Deterministic V1 ingestion (Stages 1–5)
output = ingest_canvas_course(
    IngestionRequest(
        source_path="path/to/course.imscc",
        workspace_dir="/tmp/cognita-stage",
        # Optional instructor overrides:
        # overrides=load_override_manifest("path/to/overrides.json"),
    )
)

print(output.selection.summary)
print(output.artifact_paths["manifest"])
```

## Running Tests

```bash
.venv/bin/pytest -v tests/canvas_ingestion/
```

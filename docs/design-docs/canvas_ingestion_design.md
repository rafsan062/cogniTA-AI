# CogniTA AI V1 — Canvas Ingestion & Content Selection Engine Design

Status: **V1 Stages 1–5 implemented & validated** on `feat/canvas-ingestion-engine` (deterministic selection complete; pluggable AI `ContentClassifier` model integration deferred pending evaluation).

## 1. Purpose and Boundaries

This document defines the course-agnostic **Canvas Ingestion & Content Selection Engine** (`src/cognita/ingestion/canvas/`) for CogniTA AI V1. It transforms a Canvas IMS Common Cartridge export (`.imscc` ZIP archive or pre-extracted directory) into a structured course graph, sanitized Canvas-native content, and content-addressed staged documents ready for downstream processing.

### Core Principles
- **Integrable library component:** Independently testable Python package (`cognita.ingestion.canvas`) using **Pydantic v2** schemas and JSON/JSONL output artifacts. Not a standalone application.
- **Course-agnostic:** No hardcoded course codes, terms, folder names, or instructor conventions. Structure and safety come from IMS CC / Canvas XML semantics, link graph topology, SHA-256 content identity, and declarative policy rules.
- **Strict decoupling (non-goals):**
  - No PDF/Office/image text or layout extraction (independent of ongoing document-processing experiments).
  - No chunking, embeddings, vector stores, LLM calls, or UI frameworks.
  - No live Canvas LMS API calls or external web crawling.
  - **Incremental ingestion is explicitly deferred** for V1 (SHA-256 hashes are preserved for deduplication and future extensibility, without diff/delta machinery in V1).
- **Fail-closed on academic integrity & secrets:** Raw QTI answer-key structures (`<resprocessing>`, `<respcondition>`, `<itemfeedback>`), quiz `<access_code>` values, conferencing meeting passcodes, and shared invite tokens are never exposed in student-facing outputs.

---

## 2. Approved V1 Content Scope

| Resource / Modality | V1 Policy Disposition | Handling & Provenance Notes |
| --- | --- | --- |
| **Canvas Pages** (active wiki pages, `TIER_0..2`) | `AUTO_INCLUDE` | Sanitized HTML + clean Markdown; preserves **embedded educational visuals** via `EmbeddedVisualRef`. Unpublished pages (`TIER_5`) → `AUTO_EXCLUDE`. |
| **Assignment Instructions** (published, `TIER_0..2`) | `AUTO_INCLUDE` | Student-facing instructions, dates, points, group, and attached rubric metadata; preserves embedded educational visuals. Gradebook placeholders (`points=0`, `submission=none`, unlinked) → `AUTO_EXCLUDE`. |
| **Lecture Slides** (`.pdf`, `.pptx`, active `TIER_0..2`) | `AUTO_INCLUDE` | Staged immutable binary blob (SHA-256 deduplicated) with full multi-parent module/page provenance; embedded figures/charts remain intact for downstream document processors. |
| **Textbooks / Readings** (`.pdf`, active `TIER_0..2`) | `AUTO_INCLUDE` | Staged immutable binary blob with multi-parent provenance. |
| **Word Documents** (`.doc`, `.docx`, active `TIER_0..2`) | `AUTO_INCLUDE` | Staged immutable binary blob with multi-parent provenance. |
| **Ambiguous Unlinked Instructional Documents** (`.pdf`, `.pptx`, `.doc`, `.docx` in `TIER_4`) | `NEEDS_REVIEW` *(fail-closed)* | Flagged for instructor triage (e.g., unlinked readings, textbooks, or prior-term decks) rather than silently included or dropped. |
| **Quizzes, Exams & Solutions / Answer Keys** (any tier) | `NEEDS_REVIEW` *(explicit instructor approval required; fail-closed)* | Never auto-included. Raw QTI answer keys (`<resprocessing>`, `<respcondition>`, `<itemfeedback>`) and `<access_code>` are **hard-stripped during Stage 2 parsing** and never exposed even if a quiz prompt is later approved. |
| **Discussions** (`type=topic`) | `AUTO_EXCLUDE` | Parsed into `CourseCatalog` & `CourseGraph` for completeness and provenance, excluded from V1 student RAG scope. |
| **Announcements** (`type=announcement`) | `AUTO_EXCLUDE` | Parsed and typed via `topicMeta/<type>`, excluded from V1 student RAG scope. |
| **Standalone Images** (`.png`, `.jpg`, `.jpeg`, `.gif`, `.svg`, `.webp`) | `AUTO_EXCLUDE` | Excluded as top-level indexed documents. **Exception for embedded visuals:** images embedded via `<img src>` inside included Canvas pages/assignments are preserved as `EmbeddedVisualRef` records on their parent unit (with decorative vs. educational hints). |
| **Notebooks** (`.ipynb`) | `AUTO_EXCLUDE` | Excluded in V1 (recorded in graph & audit log). |
| **CSV / Tabular Datasets** (`.csv`, `.tsv`, `.xlsx`) | `AUTO_EXCLUDE` | Excluded in V1 (link text retained on parent assignment/page). |
| **Nested ZIP Archives** (`.zip`) | `AUTO_EXCLUDE` | Never unpacked in V1. Safe read-only central-directory peek records member extensions/junk/safety signals for auditability only. |
| **Calendar Events** (`events.xml`) | `AUTO_EXCLUDE` | Parsed for audit (conferencing URLs redacted); excluded from V1 scope. |
| **External Links** (`http://`, `https://`) | `METADATA_ONLY` | Safe Links unwrapped, secrets redacted, stored as metadata on parent resources; never fetched. |

---

## 3. Pipeline Architecture (5 Stages)

```mermaid
flowchart LR
    IN["Input:<br/>.imscc ZIP or<br/>Extracted Dir"] --> S1

    subgraph IMPLEMENTED["Implemented (Stages 1–5)"]
        direction LR
        S1["Stage 1<br/>Safe Archive Extraction<br/>& Blob Staging"]
        S2["Stage 2<br/>Cartridge & Canvas<br/>Metadata Parsing"]
        S3["Stage 3<br/>Link Resolution, Redaction<br/>& Graph Reconstruction"]
        S4["Stage 4<br/>Deterministic Selection,<br/>Guardrails & Overrides"]
        S5["Stage 5<br/>Versioned Manifest &<br/>Audit Artifact Emission"]
        S1 --> S2 --> S3 --> S4 --> S5
    end

    CLS["Pluggable ContentClassifier<br/>(Protocol Ready; Model Deferred)"] -.-> S4
    OVR["Optional Instructor<br/>Overrides (JSON)"] -.-> S4
```

### Stage 1: Safe Archive Extraction & Content-Addressed Staging (`extractor.py`)
- Accepts either a `.imscc` ZIP archive or a pre-extracted directory.
- **ZIP security checks:** rejects path traversal (`..`, absolute paths, Windows drive prefixes, backslashes, NUL bytes), rejects symlinks and non-regular files via UNIX mode bits in `ZipInfo.external_attr`, enforces entry count, per-file byte limit, total uncompressed byte limit, and streaming decompression byte counters (preventing spoofed-header zip bombs and excessive compression ratios).
- **Content-addressed blob store:** writes immutable blobs to `<workspace>/blobs/<sha256[:2]>/<sha256>`. Eliminates OS filesystem incompatibilities (macOS NFD/NFC, Windows trailing spaces before `.pdf`, long paths) while automatically deduplicating identical bytes on disk.
- **Exact Unicode path preservation:** keeps exact literal archive POSIX paths (`U+202F`, trailing spaces, typos) and builds an NFC-normalized secondary lookup index without folding `U+202F` or stripping whitespace.
- **Read-only nested ZIP peek:** inspects central directory headers of nested `.zip` files under `web_resources/` without unpacking them.
- **Magic-byte MIME detection:** uses `filetype` with `mimetypes` fallback and explicit `.ipynb`/`.qti` mappings.

### Stage 2: Cartridge & Canvas Metadata Parsing (`parsers/`)
- Safe XML parsing via `defusedxml` with namespace-agnostic helpers covering IMS CC 1.1/1.2/1.3, QTI 1.2/2.1, and Canvas `cccv1p0`.
- **Manifest-first discovery (`imsmanifest.xml`):** parses LOM metadata, `<organizations>`, and `<resources>`, reconciling `<file href>` entries against staged files.
- **Course settings:** parses `context.xml`, `course_settings.xml`, `module_meta.xml` (authoritative over `<organizations>`, logging drift), `assignment_groups.xml`, `rubrics.xml`, `files_meta.xml` (visibility flags only — never an exclusion filter), and `events.xml`. Explicitly ignores `canvas_export.txt`.
- **Resources:**
  - Wiki pages (`wiki_content/*.html`): authoritative `workflow_state` and `front_page` from `<head><meta>`.
  - Assignments (`<id>/assignment_settings.xml` + HTML sibling).
  - Quizzes (`<id>/assessment_meta.xml` + `non_cc_assessments/<id>.xml.qti` via manifest `i…` dependency, with fallback to non-empty `assessment_qti.xml`): publication state from nested `<assignment><workflow_state>` (never `<available>`), plaintext `<access_code>` stripped immediately (retaining only `has_access_code: bool`), raw QTI `<resprocessing>`/`<respcondition>`/`<itemfeedback>` stripped and never persisted.
  - Discussions & announcements: paired via `<topic_id>`, unescaped HTML, classified by `<type>` (`announcement` vs. `topic`), indexing all three IDs (`topic_id`, `topic_meta_id`, `nested_assignment_id`).
  - File assets: cataloged from manifest `webcontent` entries under `web_resources/`, enriched with `files_meta.xml`.

### Stage 3: Link Resolution, Redaction & Course Graph Reconstruction (`graph.py`)
- **HTML parsing & link extraction (`BeautifulSoup` + `lxml`):** extracts `<a href>`, `<img src>`, `<iframe src>`, `<source src>`, `<object data>` along with nearest heading context, anchor/alt text, CSS classes, and `is_empty_anchor` detection. Unwraps Outlook Safe Links.
- **Placeholder resolution:**
  1. `$IMS-CC-FILEBASE$/...` → strip query/fragment → `unquote()` once → dual-key exact/NFC lookup under `web_resources/`.
  2. `$WIKI_REFERENCE$/pages/<id>` → wiki identifier lookup (with logged slug fallback).
  3. `$CANVAS_OBJECT_REFERENCE$/assignments/<id>` → priority order: assignment dir → quiz dir → graded discussion `topicMeta` nested assignment ID.
  4. Other `$CANVAS_OBJECT_REFERENCE$/<kind>/<id>` & `$CANVAS_COURSE_REFERENCE$/...`.
  5. Unrewritten Canvas URLs (`/courses/<cid>/...`): flags cross-course stale references (`cid != context.course_id`) vs. same-course unrewritten links (with optional non-binding filename candidate hint for diagnostics).
- **Credential & secret redaction:** redacts Zoom/Teams/Webex meeting IDs & passcodes, DataCamp `groups/shared_links/...` tokens, and sensitive query parameters (`pwd`, `passcode`, `token`, `access_token`, `verifier`), logging `RedactionEvent`s.
- **Embedded educational visual preservation:** maps `<img src>` references on pages/assignments to `EMBEDS_VISUAL` edges and `EmbeddedVisualRef` records on the parent unit, with conservative `VisualClassificationHint` (`LIKELY_DECORATIVE` vs. `POTENTIALLY_EDUCATIONAL`) ready for Stage 4 / optional AI classification.
- **Typed directed `CourseGraph`:** computes BFS reachability (`TIER_0_ROOT`..`TIER_5_UNPUBLISHED`, ignoring `is_empty_anchor` links), detects `course_layout_profile` (`module_driven` vs. `files_only`), links Canvas `-N` sibling filenames (`SIBLING_VERSION`), and performs **SHA-256 content-hash deduplication** (`DeduplicatedAssetGroup`) merging all multi-parent `ProvenanceRef`s onto a single canonical asset.

### Stage 4: Deterministic Content Selection, Guardrails & Overrides (`selection.py` + `classifier.py`)
- **Layer 1 (Hard Safety & Scope Guardrails):**
  - Enforces strict V1 exclusions (discussions, announcements, standalone images, `.ipynb`, `.csv`/`.tsv`/`.xlsx`, `.zip`, unpublished items, gradebook placeholders, calendar events).
  - **Duplicate-alias taint propagation:** if *any* duplicate member path, display name, nested ZIP central-directory peek, quiz edge, or inbound anchor text of a SHA-256 `DeduplicatedAssetGroup` matches a restricted exam/quiz/solution signal, the entire asset group is marked `is_restricted=True` and routed fail-closed (`effective_included=False`).
  - **Embedded reference & visual neutralization:** included Canvas pages/assignments strip `href` attributes pointing to unapproved restricted targets (`data-blocked-restricted="true"`) or excluded/non-included targets (`data-excluded-target="true"`), decompose restricted or decorative `<img>` tags, and ensure zero dangling `cognita://asset/` or `cognita://node/` URIs remain in emitted HTML/Markdown.
- **Layer 2 (Structural Rules + Advisory Signals + Pluggable `ContentClassifier`):**
  - Includes active `TIER_0..2` Canvas pages, published assignment instructions (merging attached rubric criteria into structured metadata and Markdown), and active `.pdf`/`.pptx`/`.doc`/`.docx` documents.
  - Routes ambiguous unlinked (`TIER_4`) instructional documents to `NEEDS_REVIEW` with advisory signals (`STALE_COURSE_OR_TERM_SIGNAL`, `SUPERSEDED_SIBLING_COPY`, `FILES_ONLY_COURSE_LAYOUT`).
  - **Pluggable AI classification (`classifier.py`):** `ContentClassifier` `Protocol` receives strictly sanitized `ClassificationInput` and may only escalate risk/review — never weaken Layer 1 safety or V1 scope. Ships with `NoOpClassifier`; concrete model integration is deferred pending evaluation of deterministic results.
- **Layer 3 (Instructor Overrides):** `OverrideManifest` (loaded via `load_override_manifest`) requires exact `(target_id, content_sha256)` hash verification, rejects out-of-V1-scope approvals, and mandates `explicit_restricted_approval=True` for any `is_restricted=True` resource.

### Stage 5: Versioned Output Contract Emission (`export.py` + `pipeline.py`)
- Runs belt-and-suspenders safety invariant checks (`_verify_export_safety_invariants`) verifying no unapproved restricted items or restricted `cognita://` URIs cross the export boundary.
- Emits versioned Pydantic v2 JSON/JSONL artifacts (`manifest.v1.json`, `canvas_native.v1.jsonl`, `course_graph.v1.json`, `review_queue.v1.json`, `exclusion_audit.v1.json`, `diagnostics.v1.json`) pointing to immutable staged blobs under `<workspace>/blobs/`.

---

## 4. Package Structure

```text
src/cognita/ingestion/canvas/
├── README.md                  # Module usage, artifacts & checkpoint status
├── __init__.py                # Public API exports (Stages 1–5)
├── models.py                  # Pydantic v2 contracts for Stages 1–5
├── classifier.py              # Decoupled ContentClassifier Protocol & NoOpClassifier
├── extractor.py               # Stage 1: Safe ZIP/dir extraction & blob staging
├── parsers/                   # Stage 2: Cartridge & Canvas XML/HTML metadata parsers
│   ├── __init__.py            # parse_course_catalog() entry point
│   ├── xml_utils.py           # Safe defusedxml parsing & namespace helpers
│   ├── manifest.py            # imsmanifest.xml parser & file reconciliation
│   ├── course_settings.py     # context, course_settings, modules, groups, rubrics, files_meta, events
│   └── resources.py           # wiki pages, assignments, quizzes/QTI, discussions/announcements, files
├── graph.py                   # Stage 3: HTML link resolution, redaction, visuals, CourseGraph & dedup
├── selection.py               # Stage 4: Deterministic V1 selection, taint guardrails & overrides
├── export.py                  # Stage 5: Belt-and-suspenders checks & versioned JSON/JSONL export
└── pipeline.py                # End-to-end ingest_canvas_course() & load_override_manifest()
```

---

## 5. Checkpoint Status, Validation Findings, Outstanding Work & Known Limitations

### Completed Implementation (Stages 1–5)
- **Full deterministic V1 pipeline implemented** in `src/cognita/ingestion/canvas/` (`extractor.py`, `parsers/`, `graph.py`, `selection.py`, `export.py`, `pipeline.py`, `classifier.py`, `models.py`).
- **Finalized V1 scope enforced:** includes active Canvas pages, published assignment instructions (with attached rubrics merged), and active `.pdf`, `.pptx`, `.doc`, and `.docx` documents; excludes discussions, announcements, standalone images, `.ipynb`, `.csv`/`.tsv`/`.xlsx`, `.zip`, unpublished items, gradebook placeholders, and calendar events.
- **Security & academic integrity invariants enforced across Stages 1–5:**
  - Safe ZIP extraction (zip-slip, symlink, entry-limit, and streaming compression-ratio checks) and XXE-safe XML parsing (`defusedxml`).
  - Hard stripping of QTI `<resprocessing>`, `<respcondition>`, `<itemfeedback>`, and plaintext quiz `<access_code>` in Stage 2; redaction of conferencing passcodes and shared invite tokens across attributes and text nodes in Stage 3.
  - Duplicate-alias taint propagation across all member paths, display names, nested ZIP central-directory peeks, quiz links, and inbound anchor texts of every SHA-256 `DeduplicatedAssetGroup`.
  - Neutralization of links to unapproved restricted (`data-blocked-restricted="true"`) and excluded (`data-excluded-target="true"`) targets plus removal of restricted/decorative `<img>` tags, guaranteeing zero dangling or restricted `cognita://` URIs in emitted HTML/Markdown.
  - Strict `OverrideManifest` enforcement (exact `content_sha256` match, out-of-V1-scope rejection, `explicit_restricted_approval=True` for restricted resources) and belt-and-suspenders Stage 5 export safety checks (`ExportSafetyError`).

### Test & Real-Export Validation Results
- **Unit & integration test suite (`tests/canvas_ingestion/`):** **30/30 passing** (`0.79s`, Python 3.14, pytest 9.2) covering safe extraction, Unicode/trailing-space path fidelity, nested ZIP read-only peek, XXE/zip-slip/symlink/zip-bomb defenses, QTI stripping, link resolution, redaction, tri-ID discussions, `.doc`/`.docx`/`.pptx` V1 scope, duplicate-alias & embedded-visual taint blocking, override hash/restricted/scope enforcement, pluggable classifier escalation vs. Layer 1 immutability, and Stage 5 versioned artifact & URI-closure invariants.
- **End-to-end validation on the local graduate ML Canvas export (kept local):** the `.imscc` is 413,693,812 bytes; the unpacked tree is 446,608,057 bytes (426 MiB). An earlier note called this “446 MiB,” which mixed decimal megabytes of the unpacked tree with mebibytes.
  - Runtime: ~1.7–1.9s end-to-end (Stages 1–5), with **identical summary and unit counts** between `.imscc` ZIP and unpacked directory inputs.
  - Aggregate counts: **454 evaluated items** → **90 `AUTO_INCLUDE`** (31 wiki pages, 37 assignments, 22 deduplicated file assets; 15 embedded visuals preserved across included pages), **116 `NEEDS_REVIEW`** (8 quizzes, 12 restricted exam/solution docs, 96 unlinked `TIER_4` instructional docs including 19 flagged `STALE_COURSE_OR_TERM_SIGNAL` and 9 flagged `SUPERSEDED_SIBLING_COPY`), and **248 `AUTO_EXCLUDE`** (91 calendar events, 121 out-of-scope/unpublished file assets including 13 restricted notebooks/archives caught even via nested ZIP central-directory peek, 14 rubrics, 8 announcements, 7 unpublished wiki pages, 6 discussions, 1 gradebook placeholder).
  - Safety checks: **0 secret/answer-key leaks** across all 6 emitted `*.v1.json`/`*.v1.jsonl` artifacts; **10 active Canvas units** had restricted solution/quiz links cleanly neutralized; **0 dangling `cognita://` URIs** across all 68 included Canvas-native units.

### Known Limitations & Representative Ambiguous Cases
- **Generic screenshot/photo filenames in embedded visuals:** OS screenshots (`Screenshot ...png`) and camera filenames (`IMG_....jpg`) on active pages cannot be deterministically proven decorative without inspecting pixels, so they default conservatively to `POTENTIALLY_EDUCATIONAL` (e.g., weekly synopsis header banners and an instructor photo were preserved alongside genuine diagrams).
- **Unlinked non-instructional PDFs in `TIER_4`:** Exported announcement PDFs or prior-term student presentations sitting unlinked in `web_resources/` land in `NEEDS_REVIEW` (`AMBIGUOUS_UNLINKED_INSTRUCTIONAL_DOC`) rather than `AUTO_EXCLUDE` (advisory `STALE_COURSE_OR_TERM_SIGNAL` helps surface prior-term items).
- **Heuristic document role labels:** Path/filename/heading heuristics occasionally assign an imprecise role label (e.g., project example PDFs labeled `textbook_or_reading`) without affecting inclusion/exclusion accuracy.
- **Instructor-authored duplicate links to distinct byte versions:** When an active page intentionally or accidentally links two distinct-hash versions of a slide deck (`name.pdf` and `name-1.pdf`), both are included because both are actively linked with distinct SHA-256 digests.
- **Conservative `QTI_ANSWER_KEY_STRIPPED` signal on essay quizzes:** Canvas QTI XML emits empty `<respcondition>` shells even on essay/survey quizzes, so `QTI_ANSWER_KEY_STRIPPED` reflects conservative XML stripping rather than confirming objective grading keys existed.
- **Stale cloned page titles:** Active front pages cloned from a prior course retain their original page title while holding current-term content (`default_view=wiki`), so title-only heuristics must remain advisory rather than auto-excluding active root pages.

### Outstanding Work (Deferred)
1. **AI-backed `ContentClassifier` implementation:** Integrate a concrete model behind `ContentClassifier` to triage ambiguous `TIER_4` documents, refine document role labels, and distinguish decorative banners/headshots from educational diagrams in `embedded_visuals`.
2. **Multi-course validation:** Validate against additional diverse Canvas exports (`files_only` courses without modules, heavy `.doc`/`.docx`/`.pptx` courses, QTI 2.1 exports, and multi-section templates).
3. **Downstream pipeline & UI integration:** Wire `manifest.v1.json` / `canvas_native.v1.jsonl` / `staged_files` into CogniTA's document-processing/chunking pipeline and connect `review_queue.v1.json` + `OverrideManifest` to an instructor triage workflow.
4. **Incremental / delta ingestion:** Add optional diffing across repeated exports of the same course using the existing SHA-256 content identity model.

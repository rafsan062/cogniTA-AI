# Development log

Work recorded for the CogniTA AI V1 baseline on 14 December 2026. Status words match `docs/design-docs/design_decisions.md`. The longer history, including the May design notes, the four locally stored papers (TutorBench, KELE, SOCREVAL, and the Agentic RAG survey), and the proof of concept in `cogniTA-AI-Demo`, is in `docs/project_history.md`. That file separates historical proposals from results measured here.

## Preliminary design

**Status: preliminary proposal.** Four design documents lived in `docs/design-docs/`. They are now in `docs/archive/preliminary-design/` with their text unchanged. See that folder’s README for the file list. They describe a future tutor. They do not describe the demo or experiment 01 as built.

## Demo tutor

**Status: implemented in the demo.** `demo_project/` is an untracked Streamlit tutor. It indexes curated Markdown with ChromaDB, embeds with Ollama `embeddinggemma` by default, retrieves the top 3 chunks, and answers with Ollama `qwen3.5:4b` under one Socratic prompt. Groq and FastEmbed are optional backends. It does not parse the Canvas cartridge or PDFs. Root dependencies are in `requirements.txt`. This log does not change that code.

The demo’s course folder contains curated Markdown for the syllabus, two Week 1 sessions, and a handful of Week 1 Canvas pages, plus three PDFs under `course/raw/pdfs/`. That set is separate from `data/extracted_course`.

## Canvas export analysis

**Status: completed inspection.** The extracted cartridge at `data/extracted_course` was inspected and written up in `data/canvas_export_analysis.md`. No file inside the export was modified. The write-up is private course documentation and is Git-ignored with the rest of `data/`.

Findings recorded there:

- IMS Common Cartridge 1.1 for CPSC 5310 01 26WQ Machine Learning, Canvas course 1631927, exported 2026-12-01 after the course window 2026-01-06 to 2026-03-21. 462 files, about 426 MiB. The license is private.
- Modules point at wiki pages. Assignments, quizzes, discussions, and files are reached from HTML placeholders (`$IMS-CC-FILEBASE$`, `$WIKI_REFERENCE$`, `$CANVAS_OBJECT_REFERENCE$`).
- `web_resources/Uploaded Media` and `Uploaded Media 2` are hidden in `files_meta.xml` and still contain the lecture PDFs linked from published pages.
- Exact duplicates should be collapsed by hash. The linked file can be a Canvas `-N` copy, and the same basename in two folders can differ in bytes.
- The export still contains CPSC 5305 / Fall 2021 material, unpublished pages, decorative images, and instructor-only files (answer keys, completed notebooks, `exam/`, and objective quiz response conditions). The analysis lists them and recommends keeping them out of a student index.
- A few page links do not resolve inside this cartridge, including DC8, a Reinforcement Learning assignment from an earlier course id, and a wiki reference whose id is the literal `ml`.

The analysis ends with an 11-step resolution order. When that sentence was written, the order was inspection guidance and no ingestion code existed. The 14 December engine on `feat/canvas-ingestion-engine` later implements the same conventions in course-agnostic form: hidden files stay eligible, hashes beat basenames, `-N` hrefs are followed, and answer-key structures and conferencing secrets are stripped. The private analysis file was not rewritten. A sanitized account is `docs/research/canvas_export_inspection.md`.

## Sample selection

**Status: completed.** 25 pages were chosen from lecture PDFs linked with `$IMS-CC-FILEBASE$` from published Canvas pages. Older decks under `web_resources/lectures/` were not sampled. 585 pages across 15 distinct linked decks were scored with extracted text, math-symbol and keyword counts, image area, and vector-drawing counts. Byte-identical Week 6 GMM copies were scored once. A shortlist was checked visually.

Counts: 4 text-heavy, 5 mathematical, 5 graphs, 4 diagrams, 3 tables, 4 mixed. Each page was exported as a one-page PDF and a 1920×1080 PNG under `data/experiments/document_processing/samples/`. Source path and page number are in `data/experiments/document_processing/sample_manifest.md` and in each sample PDF’s metadata subject. Originals were not modified. `combined_samples.pdf` concatenates S01–S25 in order.

## Experiment 01

**Status: completed run. Extractor choice is still pending.**

Script: `experiments/document_processing/run_experiment_01.py`, in a Python 3.13 virtualenv separate from the demo. Pins: PyMuPDF 2.2 and Docling 2.159.0.

- A: PyMuPDF `get_text("text")` and `get_text("dict")`, `sort=True`, no OCR.
- B: Docling standard PDF pipeline on MPS. Layout model Heron, TableFormer accurate, RapidOCR with ONNX Runtime (`ocrmac` was not installed). Formula enrichment, picture description, chart extraction, and the VLM pipeline were off.

S01 was run first, then all 25 samples. Every sample returned success. `errors.json` is empty. PyMuPDF total time was 0.202 s. Docling total time was 71.095 s, including about 5.1 s of model load on S01. Process high-water mark was 1630.7 MiB after RapidOCR, in a process that had already imported Torch.

Observed limits, from the report:

- Sorted PyMuPDF text interleaves two-column slides.
- With formula enrichment off, Docling writes `<!-- formula-not-decoded -->`. PyMuPDF returns formula glyphs with broken spacing.
- On the scanned S08 page, PyMuPDF returns the title only. Docling OCR recovers the prose and still drops the equations.
- Docling Markdown replaces figures with `<!-- image -->` and omits labels that the JSON still stores.
- S21’s rendered numeric matrix becomes a Markdown table under Docling and is mostly absent under PyMuPDF. S19’s comparison table is misaligned. S20’s numeric matrix is a clean table and its symbolic matrix is mis-headed.
- S14’s heatmap stays an image in Markdown. The JSON also contains OCR fragments of cell values.

The shareable report omits slide wording and cell values. Those remain only in the git-ignored raw outputs.

No method was selected. Raw outputs remain in `data/experiments/document_processing/results/experiment_01/`. The report copy used for this baseline is `docs/experiments/experiment_01/experiment_01_report.md`.

## Experiment 01B

**Status: stopped. Formula outputs exist for S05–S08. Picture and chart enrichment have no extraction outputs.**

Script: `experiments/document_processing/run_experiment_01b.py`, same Python 3.13 environment and Docling 2.159.0 pin as Experiment 01. No new packages. `mlx-vlm` and `bitsandbytes` are unavailable. Remote services stay off. The demo was not changed, and the offline demo tests were not re-run.

Formula enrichment uses `docling-project/CodeFormulaV2` through Transformers on CPU. AUTO_INLINE found no MLX export, then dropped MPS because that engine only lists CPU, CUDA, and XPU. Generation stayed under 1 token/s. One crop takes about a minute. S07 took 875.528 s because it ran two batches (5 crops, then 3). That CPU decode is the bottleneck. Experiment 01 left `<!-- formula-not-decoded -->` on these pages; the completed enriched files no longer contain that placeholder.

Three formula runs, kept separate in `docs/experiments/experiment_01b/experiment_01b_report.md`:

- Smoke S05, 101.1 s including model download, peak RSS 1241 MiB. `formula_metrics.json` is still this run. The Markdown was later overwritten.
- Batch 15:44:38–16:09:39. S05 68.832 s, S06 225.074 s, S07 875.528 s, S08 298.984 s. S09 was stopped as a 4-crop CPU batch started. No S09 file. S23–S25 were not started. Exit code unknown. One leaked semaphore.
- Batch 16:09:44–16:15:24. Rewrote S05 (71.742 s) and S06 (200.486 s), then stopped during S07. S07 and S08 on disk are the 15:44 files.

Accuracy against the page images: S05’s single loss formula matches the slide apart from split identifier tokens. S06 attaches the linear kernel formula to the polynomial section and collapses that formula’s left-hand side; the radial-basis formula matches. S07 duplicates the sigmoid, drops one partial, and emits a truncated product with unbalanced delimiters. S08 recovers the residual-sum formulas, drops the leading factor of the normal equation on a clipped scan line, and flattens inline hats in the prose.

Picture description on S15 downloaded `HuggingFaceTB/SmolVLM-256M-Instruct` in 69.72 s, loaded it on CPU in 0.23 s, and was stopped about 15 s after generation started. MLX was not installed, so AUTO_INLINE used Transformers and then removed MPS. No picture Markdown, JSON, or tokens/s measurement. Chart extraction (`ibm-granite/granite-vision-4.1-4b`, feasibility sample S10) was not started. An out-of-memory result on the 16 GB machine would be a real failure and is not a reason to call a paid API.

`formula.log` kept nine lines. Flushing it on the OneDrive tree raised `OSError: [Errno 11] Resource deadlock avoided`, the same errno as `.git/COMMIT_EDITMSG`. The script now logs under `/tmp/cognita_experiment_01b/`, checkpoints metrics after each sample, and writes each invocation under `runs/` so a resume does not drop samples already stored in the metrics file.

## Outstanding tasks

- Finish formula enrichment for S09, S23, S24, and S25. Leave S05–S08 in place unless a new timed copy is required.
- Finish picture description, starting again at S15, then S10, S16, S17, S18, S22, S24, and S25. Read S15 before the rest.
- Run chart extraction on S10 before S11–S14. Record an out-of-memory failure if it happens.
- Choose an extractor only after those runs. None is selected.
- Demo tests that need Ollama (`tests.test_retrieval`, `tests.test_socratic.LiveTutorTest`) or a FastEmbed download (`tests.test_backends.FastEmbedIndexTests`) are still unrun. Two local demo environments remain: `./venv` (Python 3.14.5, demo packages installed) and `./.venv` (Python 3.14.0, demo packages absent).

Resume commands are in `docs/experiments/experiment_01b/experiment_01b_report.md`.

## Canvas Ingestion & Content Selection Engine (V1 Stages 1–5)

**Status: Stages 1–5 deterministic pipeline implemented and validated on `feat/canvas-ingestion-engine`. Pluggable AI `ContentClassifier` model integration and incremental ingestion are deferred.**

Package: `src/cognita/ingestion/canvas/` (`pyproject.toml`, Pydantic v2 contracts). Full architecture, V1 scope, validation counts, and limitations are documented in `docs/design-docs/canvas_ingestion_design.md` and `src/cognita/ingestion/canvas/README.md`.

- **Implemented stages:**
  - **Stage 1 (`extractor.py`):** Safe `.imscc` ZIP and directory extraction with zip-slip/symlink/zip-bomb defenses, SHA-256 content-addressed blob staging (`<workspace>/blobs/`), exact + NFC Unicode path indexing (`U+202F`, trailing spaces), magic-byte MIME detection (`.doc`, `.docx`, `.pptx`, `.pdf`), and read-only nested `.zip` central-directory peeks without unpacking.
  - **Stage 2 (`parsers/`):** XXE-safe (`defusedxml`), namespace-tolerant parsing of manifest, course settings, modules, assignment groups, rubrics, files visibility metadata, calendar events, wiki pages, assignments, quizzes/QTI (stripping `<access_code>` and `<resprocessing>`/`<respcondition>`/`<itemfeedback>`), and tri-ID discussions/announcements.
  - **Stage 3 (`graph.py`):** HTML link resolution (`$IMS-CC-FILEBASE$`, `$WIKI_REFERENCE$`, `$CANVAS_OBJECT_REFERENCE$`), Outlook Safe Link unwrapping, conferencing/shared-token redaction across attributes and text nodes, `EmbeddedVisualRef` preservation with decorative vs. educational hints, BFS reachability (`TIER_0_ROOT`–`TIER_5_UNPUBLISHED`), `course_layout_profile` detection, `-N` sibling linking, and SHA-256 deduplication merging multi-parent provenance.
  - **Stage 4 (`selection.py`, `classifier.py`):** Deterministic V1 content selection (`.pdf`, `.pptx`, `.doc`, `.docx`, active pages, published assignments with merged rubrics), duplicate-alias taint propagation, restricted/excluded link and visual neutralization (zero dangling `cognita://` URIs), fail-closed `NEEDS_REVIEW` queue with advisory signals (`STALE_COURSE_OR_TERM_SIGNAL`, `SUPERSEDED_SIBLING_COPY`), hash-verified `OverrideManifest` (`explicit_restricted_approval=True` for restricted items), and decoupled `ContentClassifier` `Protocol` + `NoOpClassifier`.
  - **Stage 5 (`export.py`, `pipeline.py`):** Belt-and-suspenders export safety checks (`ExportSafetyError`) and versioned outputs (`manifest.v1.json`, `canvas_native.v1.jsonl`, `course_graph.v1.json`, `review_queue.v1.json`, `exclusion_audit.v1.json`, `diagnostics.v1.json`) via `ingest_canvas_course()`.
- **Tests & real-export validation:**
  - `tests/canvas_ingestion/`: **30/30 passing** (`0.79s` on Python 3.14, pytest 9.2).
  - Validated end-to-end against the local Canvas export (`.imscc` 413,693,812 bytes; unpacked tree 446,608,057 bytes, 426 MiB; ~1.7–1.9s; identical counts for the zip and the unpacked directory): 454 evaluated items → 90 `AUTO_INCLUDE` (31 wiki pages, 37 assignments, 22 deduplicated file assets; 15 embedded visuals preserved), 116 `NEEDS_REVIEW` (8 quizzes, 12 restricted exam/solution docs, 96 unlinked `TIER_4` docs), 248 `AUTO_EXCLUDE` (including 13 restricted notebooks/archives caught via filename and nested ZIP central-directory peek). Verified 0 secret/answer-key leaks, 10 active units with restricted links neutralized, and 0 dangling `cognita://` URIs across all 6 emitted artifacts.
- **Limitations & outstanding tasks:** Generic OS/camera image filenames (`Screenshot ...png`, `IMG_....jpg`) conservatively default to `POTENTIALLY_EDUCATIONAL`; unlinked non-instructional PDFs in `TIER_4` require review; heuristic role labels are advisory; concrete AI `ContentClassifier` model integration, multi-course validation, downstream pipeline/UI wiring, and incremental ingestion remain open.

## Documentation baseline

**Status: completed for this reorganization.** `docs/design-docs/architecture.md` and `design_decisions.md` replace the archived sketches as the current baseline. Literature copies are in `docs/research/literature_review/`. The originals in `ideas-notebook/Literature Review/` were left in place. `README.md` describes the demo, the experiment, and the local workflow. `.gitignore` also excludes demo course files, local research copies, third-party paper PDFs, and the team-lead registration form.

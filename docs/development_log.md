# Development log

Work recorded for the CogniTA AI V1 baseline on 14 December 2026. Status words match `docs/design-docs/design_decisions.md`.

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

The analysis ends with an 11-step resolution order. That order is inspection guidance. It is not implemented.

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

## Documentation baseline

**Status: completed for this reorganization.** `docs/design-docs/architecture.md` and `design_decisions.md` replace the archived sketches as the current baseline. Literature copies are in `docs/research/literature_review/`. The originals in `ideas-notebook/Literature Review/` were left in place. `README.md` describes the demo, the experiment, and the local workflow. `.gitignore` also excludes demo course files, local research copies, third-party paper PDFs, and the team-lead registration form.

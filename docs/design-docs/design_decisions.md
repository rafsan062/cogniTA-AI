# Design decisions

14 December 2026. Each item is marked with one status.

- **Confirmed.** A constraint or method choice already applied in the repository.
- **Implemented in the demo.** Present in `demo_project/`. This records the code as it stands. It is not, by itself, a decision to keep that design for V1.
- **Preliminary proposal.** Written earlier or in the literature reviews, and not adopted.
- **Pending investigation.** Called out as unfinished. No result is claimed.

## Confirmed

- Private course data stays out of Git. `.gitignore` ignores `data/`, which covers the Canvas export, `data/canvas_export_analysis.md`, and `data/experiments/`. Course-derived PDFs, PNGs, and the sample manifest are also ignored if placed back under `experiments/document_processing/`.
- `experiments/` is for experimental code and configuration. Datasets, the sample manifest, the combined PDF, and raw results stay under `data/experiments/document_processing/`.
- The Canvas export and the demo were left unmodified by the export inspection, the sample export, and experiment 01.
- Experiment 01 compared PyMuPDF native text extraction with Docling’s standard PDF pipeline on the 25 samples. VLM processing was left out of that run. Configuration, versions, timings, and observed issues are in `docs/experiments/experiment_01/experiment_01_report.md`.
- The 25 samples are single pages from lecture PDFs linked from published Canvas pages. Selection covered 4 text-heavy slides, 5 equation slides, 5 graphs, 4 diagrams, 3 tables, and 4 mixed pages, after programmatic scoring of 585 pages in 15 linked decks and a visual check. The manifest is `data/experiments/document_processing/sample_manifest.md`.
- The historical prototype is the latest commit of the private repository `cogniTA-AI-Demo` (`493123e`, 9 November 2026). `demo_project/` in this repository is a later related tree, not that prototype.
- TutorBench, KELE, SOCREVAL, and the Li et al. Agentic RAG survey are preliminary literature exploration. TutorBench, KELE, and SOCREVAL are research candidates. None of the four is a V1 method.
- **Canvas Ingestion Engine (V1 Stages 1–5):** Implemented as an independently testable Pydantic v2 library under `src/cognita/ingestion/canvas/` (`docs/design-docs/canvas_ingestion_design.md`), decoupled from PDF/Office extractors, LLMs, vector stores, and UI frameworks. Finalized V1 scope includes active Canvas pages, published assignment instructions (with merged rubric criteria), and active `.pdf`, `.pptx`, `.doc`, and `.docx` documents; excludes discussions, announcements, standalone images (while preserving embedded educational visuals on included pages/assignments), `.ipynb`, `.csv`/`.tsv`/`.xlsx`, `.zip`, unpublished items, gradebook placeholders, and calendar events. Quizzes, exams, solutions/answer keys, and ambiguous unlinked (`TIER_4`) instructional documents fail closed (`NEEDS_REVIEW`, `effective_included=False`) and require explicit hash-verified instructor overrides (`OverrideManifest`). Raw QTI answer keys, quiz access codes, and conferencing/shared invite secrets are stripped/redacted before downstream export; restricted taint propagates across SHA-256 duplicate aliases and neutralizes embedded links/visuals. Incremental ingestion and concrete AI model integration behind `ContentClassifier` are explicitly deferred for V1.

## Implemented in the demo

- Streamlit chat over a local ChromaDB index of curated Markdown.
- Heading-aware chunking with the token budgets in `tutor/chunking.py`.
- Ollama as the default embedding and chat backend (`embeddinggemma`, `qwen3.5:4b`), with FastEmbed and Groq as environment-selected alternatives.
- Top-3 retrieval.
- One Socratic system prompt in `tutor/socratic.py`.

## Preliminary proposals

Archived in `docs/archive/preliminary-design/`, unchanged:

- LlamaIndex as the orchestrator, Llama 3.1 8B via Ollama, ChromaDB, and `BAAI/bge-small-en-v1.5`, plus Docling with a local vision model for plot descriptions (`docs/archive/preliminary-design/prelim_design_doc.md`).
- LangChain or LlamaIndex, GPT-4o or a local model, and Pinecone, Weaviate, or ChromaDB (`docs/archive/preliminary-design/architecture.md`).
- A four-phase path from Canvas scraping to a professor dashboard (`docs/archive/preliminary-design/phases.md`).
- Lecture audio transcripts as a future knowledge source, and jailbreak resistance for the Socratic prompt (`docs/archive/preliminary-design/design_notes.md`).

The 14 December literature reviews propose further pilots (a 24-page sample, 30 prompts, MinerU, a vision reader, ColPali, and separate checks for extraction, reading, retrieval, and tutoring). Those pilots have not been run. The reviews are in `docs/research/literature_review/`.

## Pending investigations

- **Canvas ingestion follow-ups:** Multi-course validation across diverse Canvas exports (`files_only` layouts, QTI 2.1, heavy `.doc`/`.docx`/`.pptx`), optional AI-backed `ContentClassifier` integration for `TIER_4` document and embedded-visual triage, downstream handoff to the document-processing/chunking pipeline, and future incremental re-ingestion. (Deterministic V1 Stages 1–5 are implemented and validated; see `docs/design-docs/canvas_ingestion_design.md`.)
- Which extractor, if either, should feed the tutor. Experiment 01 recorded failures for both PyMuPDF and Docling and did not choose one.
- Formula recognition, picture description, and chart extraction as a V1 stage. Experiment 01 left them off. Experiment 01B stopped early: CodeFormulaV2 ran on CPU and saved S05–S08, with split tokens and broken math on the harder pages; picture description was stopped during S15 with no output; chart extraction was not started. See `docs/experiments/experiment_01b/experiment_01b_report.md`.
- Whether the demo’s Markdown chunking, embeddings, and top-3 retrieval are sufficient once real slide text is indexed.
- Which later tutor tree, if either, replaces the historical prototype. The prototype reference is the latest commit of `cogniTA-AI-Demo` (`493123e`), which has Socratic, Grounded, and Transparent modes. `demo_project/` in this repository is a related tree with one Socratic prompt and is not that prototype.
- Jailbreak resistance and process-based grading, which appear only in the archived notes.

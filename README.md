# CogniTA AI

Socratic teaching assistant for Seattle University CPSC 5310 Machine Learning.

This repository is the V1 development line for CogniTA AI. `main` is the 14 December baseline (`9f20586`). Later ingestion and Experiment 01B notes are on `feat/canvas-ingestion-engine`. The history, including the separate proof of concept at https://github.com/rafsan062/cogniTA-AI-Demo, is `docs/project_history.md`.

## Status

A Streamlit demo tutors from curated Markdown. The Winter 2026 Canvas export has been inspected, a 25-page extraction experiment (Experiment 01) and a partial formula-enrichment follow-up (Experiment 01B) have been run, and the deterministic V1 **Canvas Ingestion & Content Selection Engine** (Stages 1–5) is implemented and validated under `src/cognita/ingestion/canvas/`. Experiment 01 did not yet choose a PDF extractor, and AI-assisted classification model integration for Canvas ingestion is deferred behind the pluggable `ContentClassifier` protocol.

## Objectives

- Ingest the Canvas course while keeping answer keys, prior-term leftovers, and other private files out of the student index.
- Answer from course material, with citations, and teach by asking rather than handing over solutions.
- Keep course files, credentials, and generated indexes out of Git.

## Current capabilities

The demo in `demo_project/` loads Markdown from `course/processed/` and `course/raw/canvas/`, chunks it by heading and slide, embeds it, and retrieves the top 3 chunks from ChromaDB. The default models are Ollama `embeddinggemma` and `qwen3.5:4b`. `EMBED_BACKEND=fastembed` uses `BAAI/bge-small-en-v1.5`. `LLM_BACKEND=groq` uses Groq. One Socratic system prompt is implemented.

The demo does not read the IMS Common Cartridge or PDFs. Its course folder is a small curated Week 1 set, separate from `data/extracted_course`.

Experiment 01 compared PyMuPDF native text extraction with Docling’s standard PDF pipeline on 25 lecture pages. Both finished every sample. The report is `docs/experiments/experiment_01/experiment_01_report.md`. Experiment 01B then tried Docling’s formula, picture, and chart stages one at a time. Formula enrichment saved four pages and was stopped; picture description was stopped before it wrote a page; chart extraction was not started. Findings, failures, and resume commands are in `docs/experiments/experiment_01b/experiment_01b_report.md`. Raw outputs stay under `data/experiments/`.

## Layout

| Path | Role |
| --- | --- |
| `src/cognita/ingestion/canvas/` | Course-agnostic Canvas IMS CC ingestion & content selection library (V1 Stages 1–5) |
| `tests/canvas_ingestion/` | Synthetic unit and integration tests for the Canvas ingestion engine (30 tests) |
| `demo_project/` | Tutor application and tests |
| `experiments/` | Experiment scripts and pinned environments |
| `data/` | Private course export, analysis, samples, and raw results. Git-ignored. |
| `docs/design-docs/` | Current architecture and decision status |
| `docs/archive/preliminary-design/` | Earlier design notes, kept unchanged |
| `docs/research/` | Sanitized inspection, experiment record, validation evidence, and open questions |
| `docs/research/literature_review/` | 14 December 2026 reviews |
| `docs/experiments/experiment_01/` | Experiment 01 report |
| `docs/experiments/experiment_01b/` | Experiment 01B report and resume steps |
| `docs/project_history.md` | Full history, with historical notes separated from current results |
| `docs/development_log.md` | What has been completed |

## Development workflow

Install the demo dependencies into a virtual environment and run the app from `demo_project/`:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd demo_project
streamlit run app.py
```

Local defaults expect Ollama. For Groq, copy `demo_project/.env.example` to a git-ignored `.env` or to Streamlit secrets. Do not commit a real API key.

Offline tests, from `demo_project/`:

```bash
python -m unittest tests.test_ingestion tests.test_chunking tests.test_socratic.PromptTests tests.test_socratic.TutorTests tests.test_backends.BackendSelectionTests
```

## Outstanding checks

These tests were not run for this baseline:

- `tests.test_retrieval` and `tests.test_socratic.LiveTutorTest` call Ollama against the local course Markdown.
- `tests.test_backends.FastEmbedIndexTests` downloads the FastEmbed model.

This machine also has two ignored environments. `./venv` is Python 3.14.5 and already has the demo packages. `./.venv` is Python 3.14.0 and does not. The commands above create or reuse `.venv`. If that directory already exists without the demo packages, install into it or remove it before creating a new one. The experiment environment is separate: `experiments/document_processing/.venv` (Python 3.13).

Experiment 01B is stopped with formula pages S09 and S23–S25, all picture samples, and all chart samples still open. Resume commands are in `docs/experiments/experiment_01b/experiment_01b_report.md`. The offline demo tests above were not re-run for that experiment.

The document-processing experiment uses its own environment so it does not change the demo dependencies:

```bash
uv venv --python 3.13 experiments/document_processing/.venv
uv pip install --python experiments/document_processing/.venv/bin/python -r experiments/document_processing/requirements.txt
experiments/document_processing/.venv/bin/python experiments/document_processing/run_experiment_01.py
```

## What stays out of Git

`.gitignore` excludes `data/`, demo course files under `demo_project/course/raw/` and `demo_project/course/processed/` (the `.gitkeep` remains), `.env`, Streamlit `secrets.toml`, virtual environments, Chroma storage, `ideas-notebook/`, `untitled folder/`, and the team-lead registration PDF. Canonical literature copies live in `docs/research/literature_review/`. Third-party paper PDFs stay in the local `untitled folder/`.

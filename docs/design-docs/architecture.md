# CogniTA AI V1 — architecture baseline

14 December 2026. This file describes what is in the repository now. Earlier architecture sketches are archived in `docs/archive/preliminary-design/`. Decision status is in `design_decisions.md`.

CogniTA AI V1 is the course tutor and Canvas ingestion effort for Seattle University CPSC 5310 Machine Learning. An automated cartridge ingestion engine is not implemented yet. A Streamlit demo tutors from curated Markdown. A separate document-processing experiment has compared two PDF extractors on 25 lecture pages.

## Repository layout

| Path | Role |
| --- | --- |
| `demo_project/` | Working tutor. Untracked. Reads Markdown only. |
| `data/` | Private course material. Git-ignored. Canvas export, export analysis, experiment samples, and raw experiment outputs. |
| `experiments/` | Reusable experiment code and pinned environments. |
| `docs/` | Architecture, decisions, literature, experiment reports, and the development log. |

## Implemented demo

`demo_project/app.py` is a Streamlit chat UI. On startup it builds a ChromaDB index from Markdown under `course/processed/` and `course/raw/canvas/`.

| Piece | What the code does |
| --- | --- |
| Ingestion | `tutor/ingestion.py` loads `.md` and `.markdown` files. It does not read the IMS Common Cartridge or PDFs. |
| Chunking | `tutor/chunking.py` splits Markdown into heading sections, merges neighboring sections that share a slide, page, or topic, and splits oversized sections. Default budgets are 500 target tokens, 600 maximum, and 150 minimum, using 3.9 characters per token measured against `qwen3.5:4b`. |
| Embeddings | `tutor/embeddings.py`. Default is Ollama `embeddinggemma`. `EMBED_BACKEND=fastembed` uses `BAAI/bge-small-en-v1.5`. Each backend has its own Chroma directory. |
| Retrieval | `tutor/retrieval.py` stores chunks in ChromaDB and returns the top 3. |
| Generation | `tutor/llm.py`. Default is Ollama `qwen3.5:4b` with thinking off. `LLM_BACKEND=groq` uses Groq and `openai/gpt-oss-120b` unless `GROQ_MODEL` overrides it. |
| Tutoring | `tutor/socratic.py` uses one Socratic system prompt: short replies, one open question, citations to retrieved course material, and a direct answer for simple course facts. |
| Dependencies | Root `requirements.txt`: Streamlit 1.66.1, Groq 1.7.0, FastEmbed 0.9.1, ChromaDB 1.5.9, Ollama 0.6.3. |

The demo course folder holds a small set of curated Markdown files and three Week 1 PDFs. It is not the full Canvas export.

The literature synthesis discusses Grounded, Transparent, and Socratic modes. The demo implements the single Socratic prompt above.

## Course export, inspected

`data/extracted_course` is an IMS Common Cartridge 1.1 export of CPSC 5310 01 26WQ (Canvas course 1631927), exported 2026-12-01. The inspection write-up is `data/canvas_export_analysis.md`. No ingestion code consumes that cartridge yet.

## Document-processing experiment

`experiments/document_processing/run_experiment_01.py` runs in its own Python 3.13 environment (`experiments/document_processing/.venv`, pins in `experiments/document_processing/requirements.txt`). It does not import the demo.

- Approach A: PyMuPDF `Page.get_text`, sorted, with no OCR and no layout model.
- Approach B: Docling `StandardPdfPipeline` (Heron layout, TableFormer accurate, RapidOCR). Formula enrichment, picture description, chart extraction, and the VLM pipeline were off.

Samples, the manifest, and raw outputs stay under `data/experiments/document_processing/`. The Experiment 01 report is in `docs/experiments/experiment_01/`. Experiment 01B (`experiments/document_processing/run_experiment_01b.py`, report in `docs/experiments/experiment_01b/`) turned formula enrichment, picture description, and chart extraction on one at a time. That run is partial: formula outputs exist for four pages, picture description was stopped before it wrote a page, and chart extraction was not started.

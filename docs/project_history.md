# CogniTA AI project history

17 December 2026. This file records where the project came from and what evidence exists. It does not replace the status labels in `docs/design-docs/design_decisions.md`.

**Historical record** means a proposal, interview note, paper claim, or earlier repository state. **Current conclusion** means a result measured in this repository or a behavior present in committed code. A paper’s reported score is a historical finding about that paper, not a CogniTA result.

## Timeline

| When | What | Where the evidence is | Status |
| --- | --- | --- | --- |
| 29 May 2026 | Repository opened as `socratic-ta`. Preliminary design notes. | Git history, now `docs/archive/preliminary-design/` | Historical proposal |
| Undated interview-prep notes | A local pitch PDF exists and is git-ignored. It is not used as evidence of funding, a pilot, or a completed build | `untitled folder/` (git-ignored) | Not a project fact |
| 10 July 2026 (file dates) | Four papers saved locally: TutorBench, KELE, SOCREVAL, and the Agentic RAG survey | `untitled folder/Literature Review/` (git-ignored third-party PDFs) | Preliminary literature exploration. Not a methodological decision |
| 25 Oct 2026 | Proof of concept: Markdown ingestion, Chroma, one Socratic prompt, Streamlit, Groq cloud default | Private repo `rafsan062/cogniTA-AI-Demo`, commits `bc67f90` through `e8697e7` | Implemented there. Not this repository’s `demo_project/` |
| 9 Nov 2026 | Three tutoring modes, required mode selection, reasoning-effort control, chat auto-scroll | Same repo, `a864882` through `493123e` (`HEAD` and `origin/main`) | Historical prototype reference |
| 14 Dec 2026 | Canvas export inspection, 25-page sample, Experiment 01, documentation baseline | This repo, `main` at `9f20586` | Completed inspection and extraction comparison. No extractor chosen |
| 14 Dec 2026 | Canvas ingestion Stages 1–5 and tests; Experiment 01B stopped early | This repo, `feat/canvas-ingestion-engine` at `63811e6` | Current code and partial experiment. `main` does not contain the ingestion engine or the 01B stop record |

## Original motivation

The archived preliminary design (`docs/archive/preliminary-design/prelim_design_doc.md`) states the aim as a local, private teaching assistant for Seattle University’s Machine Learning course that would read formulas, tables, and plots and teach with the Socratic method rather than handing over answers. The proposed stack was LlamaIndex, Llama 3.1 8B through Ollama, ChromaDB, `BAAI/bge-small-en-v1.5`, Docling, and a local vision model (Llama 3.2-Vision or Moondream). A shorter sketch allowed LangChain and a hosted model. `phases.md` ends in an anonymized question dashboard. `design_notes.md` adds lecture audio and jailbreak resistance.

Those choices were not implemented as specified. The proof of concept dropped LlamaIndex and the vision loop. This repository’s later work uses Docling only inside Experiments 01 and 01B, and the Canvas ingestion engine does not call a vision model.

A git-ignored interview-prep PDF sits under `untitled folder/`. It is not evidence of funding, a completed pilot, or an approved schedule, and those statements are not repeated here. The first commit in `cogniTA-AI-Demo` is 25 October 2026.

## Initial literature: preliminary exploration

These four PDFs are third-party publications and stay out of Git. They are preliminary literature exploration. TutorBench, KELE, and SOCREVAL are research candidates, not finalized methodological decisions. The Agentic RAG survey is not a retrieval design. The paraphrases below identify the papers. None of the reported scores was reproduced on CogniTA data.

| Paper | Local file | What the paper says it contributes |
| --- | --- | --- |
| TutorBench (Srinivasa et al., Scale AI, arXiv:2510.02663) | `2510.02663v1.pdf` | A 1,490-item expert-curated benchmark of tutoring, aimed at high-school and AP curricula. Three tasks: adaptive explanations, feedback on student work, and hint generation. Sample-specific rubrics. |
| KELE (Peng et al., Findings of EMNLP 2025, pp. 16342–16362) | `2025.findings-emnlp.888.pdf` | A multi-agent framework, “Knowledge-Enlightened Learning Enhanced by LLMs,” for structured Socratic teaching. Motivated by the claim that Socratic teaching is hard to staff at scale. |
| SOCREVAL (He, Zhang, and Roth, Findings of NAACL 2024, pp. 2736–2764) | `2024.findings-naacl.175.pdf` | Reference-free evaluation of step-by-step reasoning that uses the Socratic method, so the metric does not require a single human-written gold chain and does not require fine-tuning on such chains. |
| Agentic RAG survey (Li et al., Findings of EMNLP 2025, pp. 12120–12145) | `2025.findings-emnlp.648.pdf` | A survey joining retrieval-augmented generation with multi-step reasoning. The abstract’s claim is that RAG alone is weak on multi-step problems and that reasoning-only systems can be ungrounded. |

The 14 December Gemini review (`docs/research/literature_review/RAG Teaching Assistant Literature Review.pdf`) does use TutorBench. As that review states it, citing arXiv:2510.02663, frontier models average below 60% overall on expert weighted rubrics (+5 critical pedagogy, +1 helpful, −5 spoiler), with the weakest reported areas being adaptive explanations (47.3% model average) and alternative examples or analogies (37.4%). The same review lists TutorBench among pedagogy benchmarks and warns that an uncalibrated LLM judge can mis-score teaching. Those figures are the review’s report of TutorBench. They are not CogniTA measurements.

That Gemini PDF does not name KELE or SOCREVAL. Its bibliography includes web articles whose titles contain “Agentic RAG.” Those articles are not the Li et al. survey above. The independent review and the 14 December synthesis (`CogniTA-Independent-Review.md`, `CogniTA-V1-Literature-Synthesis.md`) also do not cite these four papers. The synthesis does say to defer multi-agent review until recurring errors justify it, and it treats a reported tutor-leakage rate from a different study as a setting-specific figure, not as an estimate of ordinary student behavior.

## December reviews versus later experiments

Both December reviews say no CogniTA benchmark and no hardware measurement had been run at the time of writing. They propose a diagnostic pilot: on the order of 24 pages and 30 prompts, with separate checks for extraction, reading, retrieval, and tutoring, and with Grounded, Transparent, and Socratic scored on the same evidence. The synthesis also says the current text search should be tried with a vision-capable reader before adding a second index, and that MinerU, ColPali, and symbolic checks were candidates rather than decisions.

Experiment 01, run later the same day, was a different study: PyMuPDF versus Docling’s standard pipeline on 25 lecture pages. Every sample succeeded. PyMuPDF took 0.202 s in total. Docling took 71.095 s, with a process high-water mark of 1630.7 MiB. Formula enrichment, picture description, and chart extraction were off. No extractor was chosen. Details are in `docs/experiments/experiment_01/experiment_01_report.md`.

Experiment 01B then enabled those three Docling stages one at a time and was stopped. Formula enrichment on CPU saved S05–S08; S09 produced no file; picture description on S15 wrote nothing; chart extraction was not started. That is the current extraction evidence. It does not answer the December reviews’ questions about retrieval or tutoring quality. Resume steps are in `docs/experiments/experiment_01b/experiment_01b_report.md`.

## Historical prototype: latest commit of `cogniTA-AI-Demo`

Private repository: https://github.com/rafsan062/cogniTA-AI-Demo. The historical prototype reference is the latest committed `main`, `493123e` (9 November 2026). Uncommitted files in a local checkout are not part of that reference.

The committed README describes an early proof of concept for CPSC 5310, not a production system. The indexed material is Week 1 plus the syllabus, converted by hand to Markdown. The running app does not open PDFs. There is no authentication, no LMS connection, and no second course.

Committed behavior:

- Streamlit. Heading-aware chunks with a 500-token target, 600-token maximum, 150-token minimum, and 3.9 characters per token.
- ChromaDB, top 3 chunks.
- Cloud default: FastEmbed `BAAI/bge-small-en-v1.5` and Groq `openai/gpt-oss-120b`. Environment switches select Ollama EmbeddingGemma and a local Qwen model.
- From 25 October: one system prompt. Syllabus, deadlines, grading, and “what the course provides” are answered directly. Conceptual and exercise questions are Socratic: one open question, no answer inside the question, stronger help after repeated stuck turns, and a direct explanation if the student asks or is still stuck after about three tries. Course facts must be cited. Missing course material must be labeled as such.
- From 9 November: the student must choose a mode. **Socratic** uses the prompt above. **Grounded** answers directly from retrieved material only and does not fill gaps from outside knowledge. **Transparent** explains directly, may add general knowledge, and must label that addition so it is not cited as course material. A control raises Groq reasoning effort. The last commit makes the chat panel fill the viewport and auto-scroll.

Pins in the committed `requirements.txt`: `streamlit==1.66.1`, `groq==1.7.0`, `fastembed==0.9.1`, `chromadb==1.5.9`.

This repository’s `demo_project/` is a related tree with one Socratic prompt and Ollama as the default backend. It does not contain the three-mode UI and is not the historical prototype.

## Current conclusions in this repository

These are the results and implementations that exist now. They do not adopt the preliminary stack or the December pilot.

- Canvas ingestion Stages 1–5 are implemented under `src/cognita/ingestion/canvas/` and covered by 30 passing tests. A local full-export run is recorded in `docs/development_log.md`: 454 items classified, with answer-key and secret checks reported as clean on that run. AI classification and incremental ingestion are not implemented.
- Experiment 01 finished both extractors on 25 pages and chose neither.
- Experiment 01B showed that CodeFormulaV2 ran on CPU under about 1 token/s, and that the saved formula text is usable on one single-formula page and unreliable on the harder pages that were scored. Picture and chart quality are unknown because those runs did not finish.
- No tutoring benchmark, leakage study, or student trial has been run in this repository.
- Private course files and raw experiment outputs remain git-ignored under `data/`.

## Open questions

Questions that are not settled, and that do not block the record above, are listed in `docs/research/unresolved_questions.md`. Methodology, measurements, sample selection, the sanitized Canvas inspection, and validation counts are in `docs/research/`.

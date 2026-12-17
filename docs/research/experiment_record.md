# Document-processing experiments

Measurements below are the ones written down from the runs. Raw Markdown, JSON, logs, page images, and the sample manifest stay in git-ignored `data/experiments/document_processing/`. Slide wording and cell values are not repeated here. The narrative reports are `docs/experiments/experiment_01/experiment_01_report.md` and `docs/experiments/experiment_01b/experiment_01b_report.md`.

## Sample selection

Completed 14 December 2026, before either extractor was chosen.

The pool was lecture PDFs linked with `$IMS-CC-FILEBASE$` from a published Canvas page (wiki `workflow_state` `active`, or an assignment whose settings say `published`). Older decks under `web_resources/lectures/` are not linked from those pages and were not sampled.

Programmatic pass: 15 distinct linked decks, 585 pages. Two Week 6 copies that were byte-identical to a third were scored once. Each page was scored from extracted text length, math-symbol and keyword counts, image area, and vector-drawing counts. A shortlist was checked visually. Originals were not modified.

25 pages were exported. Counts: 4 text-heavy, 5 mathematical, 5 graphs, 4 diagrams, 3 tables, 4 mixed. Each sample is a one-page vector PDF whose metadata subject is the source path and 1-based page number, plus a 1920×1080 PNG. `combined_samples.pdf` concatenates S01–S25 in that order and does not alter the individual PDFs.

The local manifest maps each id to a source path, page, category, and a short visual description. Those descriptions quote slide titles and are not copied into Git.

## Experiment 01

**Question.** On these 25 pages, what do native text extraction and Docling’s standard pipeline each return, and what do they drop?

**Not the December literature pilot.** That pilot proposed about 24 pages and 30 tutoring prompts, plus MinerU, ColPali, and a vision reader. Experiment 01 did not run those.

Isolated environment: `experiments/document_processing/.venv`, Python 3.13.0. Pins in `experiments/document_processing/requirements.txt`: PyMuPDF 2.2 (MuPDF 1.28.6) and Docling 2.159.0. The demo requirements were not changed. Platform: macOS 26.6.2, arm64. Run started 2026-12-14T23:23:44Z. S01 was run first, then all 25.

| | A. PyMuPDF | B. Docling |
| --- | --- | --- |
| Call | `get_text("text")` and `get_text("dict")`, `sort=True`, flags 195 and 199 | `StandardPdfPipeline` |
| OCR | None | RapidOCR with ONNX Runtime. `ocrmac` was not installed |
| Layout | None | Heron (`docling-project/docling-layout-heron`) |
| Tables | None | TableFormer accurate, cell matching |
| Formulas, pictures, charts, VLM | Off | Off |
| Device | CPU text API | Accelerator `auto` resolved to MPS |
| Timeout | — | 600 s per document |

Every sample returned `success`. `errors.json` is empty. Docling recorded no conversion errors.

| | PyMuPDF | Docling |
| --- | ---: | ---: |
| Total time | 0.202 s | 71.095 s, plus 0.099 s to construct the converter |
| S01, including model load | 0.008 s | 5.126 s |
| Later text-only pages | a few milliseconds | about 0.16–0.18 s |
| Slowest page | S12, 0.029 s | S21, 11.473 s |

Per-page times and Markdown character counts are in the Experiment 01 report. Character count is not a quality score. A short Docling file is often a formula or figure placeholder.

Memory: `psutil` every 20 ms, plus `ru_maxrss`. Both methods ran in one process that had already imported Torch, so the PyMuPDF RSS includes that baseline. PyMuPDF stayed about 392–406 MiB. Docling rose to about 976 MiB on S01 and about 1.62 GiB when RapidOCR ran on S08. Process high-water mark: 1630.7 MiB.

Observed limits, without quoting the slides:

- Sorted PyMuPDF interleaves two-column slides (S02, S07). Docling keeps each column together.
- With formula enrichment off, Docling writes `<!-- formula-not-decoded -->` and empty formula items (S05–S09, S23–S25). PyMuPDF returns glyphs with broken spacing and a private-use bullet (U+F0A1). Docling keeps that bullet and adds a Markdown list marker.
- S08 is a cropped scan. PyMuPDF returns the title only (75 characters). Docling OCR recovers the prose and still drops the displayed equations.
- Docling Markdown replaces figures with `<!-- image -->`. Labels can remain in the JSON and be absent from the Markdown (S15–S18, S24). S18 Markdown is 65 characters; PyMuPDF’s text for that page is 1246 characters and scrambled.
- S21’s rendered numeric matrix becomes a 9×9 Markdown table under Docling and is mostly absent under PyMuPDF. S19’s comparison table is recognized and then misaligned. S20’s numeric matrix is clean and its symbolic matrix is mis-headed. S14’s heatmap stays an image. The JSON also holds about 188 OCR fragments of cell values.

No extractor was selected.

## Experiment 01B

**Question.** With the same Docling pipeline, what happens if formula enrichment, picture description, or chart extraction is turned on alone?

Remote services stayed off. No paid API. No new packages. `mlx-vlm` and `bitsandbytes` were not installed. Machine RAM is 16 GB. Previous Experiment 01 outputs were not overwritten. Script: `experiments/document_processing/run_experiment_01b.py`.

| Feature | Model | Samples intended | What finished |
| --- | --- | --- | --- |
| Formula | `docling-project/CodeFormulaV2` | S05–S09, S23–S25 | S05–S08 saved. S09 interrupted with no file. S23–S25 not started |
| Picture | `HuggingFaceTB/SmolVLM-256M-Instruct` | S10, S15–S18, S22, S24, S25 | S15 stopped during the first generation. No output file |
| Chart | `ibm-granite/granite-vision-4.1-4b` | S10–S14 | Not started |

`AUTO_INLINE` selected Transformers, then removed MPS, because that engine lists CPU, CUDA, and XPU. CodeFormulaV2 has no MLX export. SmolVLM has an MLX export that was not loaded because `mlx-vlm` is absent. Layout still used MPS. Chart extraction would also force picture classification inside the pipeline even if that flag stays false. That path was not executed.

Formula generation on CPU stayed under 1 token/s, about one minute per crop. Three formula runs are separate and must not be averaged:

| Run | Result |
| --- | --- |
| Smoke, 15:42–15:43 | S05 success, 101.123 s including model download, 330 characters, peak RSS 1241 MiB. `formula_metrics.json` is still this run. The Markdown was later overwritten |
| 15:44:38–16:09:39 | S05 68.832 s, S06 225.074 s, S07 875.528 s (5 crops, then 3), S08 298.984 s. S09 stopped as 4 crops were queued. Exit code unknown. One leaked semaphore. S07 and S08 on disk are this run |
| 16:09:44–16:15:24 | Rewrote S05 (71.742 s) and S06 (200.486 s). Stopped during a 5-crop batch on S07. Exit code unknown. One leaked semaphore |

Accuracy against the page images, for the files that exist: S05 matches the displayed loss aside from split identifier tokens. S06 places the linear kernel under the polynomial heading and collapses that formula’s left-hand side. S07 duplicates the sigmoid, drops one partial, and truncates a product. S08 recovers the residual-sum formulas, drops the leading factor of the normal equation on an already clipped line, and flattens inline hats in the prose. The `<!-- formula-not-decoded -->` placeholders from Experiment 01 are gone on these four pages.

Picture feasibility: SmolVLM downloaded in 69.72 s, loaded on CPU in 0.23 s, and the process ended about 15 s after generation started (`max_new_tokens` 200, one image). No tokens/s, no Markdown, no JSON. Chart extraction was not started, so an out-of-memory failure on the 4B model was not observed. It remains a risk on 16 GB and is not a reason to call a paid API.

Logging: `formula.log` on the synced results path kept nine lines. Flushing it raised `OSError: [Errno 11] Resource deadlock avoided`. Timings were recovered from the terminal logs. The script now logs under `/tmp/cognita_experiment_01b/`, writes metrics after each sample, and stores each invocation under `runs/` so a later resume does not drop samples already in the metrics file. The interrupted runs predate that change.

Resume commands are in the Experiment 01B report. They are optional continuation, not a condition for using the measurements above.

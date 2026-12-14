# Experiment 01: PyMuPDF vs Docling

Both methods ran on all 25 single-page samples after an S01 check. Every sample finished with status `success`. `errors.json` is empty, and Docling recorded no conversion errors.

## Setup

Isolated environment: `experiments/document_processing/.venv` (Python 3.13.0). The demo `requirements.txt` was left unchanged.

| Package | Version |
| --- | --- |
| PyMuPDF | 2.2 (MuPDF 1.28.6) |
| Docling | 2.159.0 |
| docling-core | 2.110.0 |
| docling-parse | 7.29.1 |
| docling-ibm-models | 4.0.5 |
| torch | 2.15.0 |
| RapidOCR | 3.10.1 |

Platform: macOS 26.6.2, arm64. Run started 2026-12-14T23:23:44Z.

**A — PyMuPDF.** `Page.get_text("text")` for Markdown and `Page.get_text("dict")` for the structured JSON. `sort=True`. Flags 195 (text) and 199 (dict). No OCR and no layout model. `pymupdf4llm` is installed with PyMuPDF 2.2 and was not called.

**B — Docling standard PDF pipeline.** Layout (`layout_object_detection`, Heron), OCR (`auto`), and TableFormer `accurate` with cell matching. Formula enrichment, code enrichment, picture description, picture classification, chart extraction, and the VLM pipeline were off. Markdown and JSON use image placeholders. Per-document timeout 600 seconds. Accelerator request `auto` resolved to **MPS**. OCR auto skipped `ocrmac` because that package is not installed and selected **RapidOCR with ONNX Runtime**.

## Timing and output size

PyMuPDF total 0.202 s. Docling converter construction 0.099 s. Docling conversion total 71.095 s. S01 includes loading the layout and TableFormer weights into memory (about 5.1 s). Later text-only pages took about 0.16–0.18 s. Pages with figures, OCR, or tables took about 0.3–11.5 s.

| Sample | A seconds | B seconds | A characters | B characters |
| --- | ---: | ---: | ---: | ---: |
| S01 | 0.008 | 5.126 | 456 | 457 |
| S02 | 0.006 | 0.179 | 900 | 625 |
| S03 | 0.008 | 0.177 | 1109 | 1074 |
| S04 | 0.012 | 0.171 | 1199 | 1189 |
| S05 | 0.004 | 0.164 | 309 | 265 |
| S06 | 0.004 | 0.164 | 341 | 340 |
| S07 | 0.005 | 0.166 | 773 | 373 |
| S08 | 0.002 | 1.654 | 75 | 1118 |
| S09 | 0.006 | 0.256 | 770 | 387 |
| S10 | 0.004 | 0.741 | 641 | 372 |
| S11 | 0.003 | 2.404 | 143 | 205 |
| S12 | 0.029 | 4.990 | 372 | 443 |
| S13 | 0.008 | 1.136 | 598 | 566 |
| S14 | 0.002 | 10.766 | 34 | 132 |
| S15 | 0.004 | 0.290 | 617 | 168 |
| S16 | 0.003 | 1.867 | 504 | 127 |
| S17 | 0.010 | 3.015 | 678 | 646 |
| S18 | 0.006 | 3.646 | 1246 | 65 |
| S19 | 0.005 | 0.992 | 619 | 729 |
| S20 | 0.017 | 5.907 | 186 | 850 |
| S21 | 0.013 | 11.473 | 164 | 1959 |
| S22 | 0.010 | 1.624 | 1909 | 1085 |
| S23 | 0.020 | 6.501 | 689 | 450 |
| S24 | 0.005 | 5.015 | 1080 | 188 |
| S25 | 0.005 | 2.653 | 1038 | 253 |

Character counts are the Markdown files. A smaller Docling count is often a formula or figure placeholder, not a faster failure.

## Memory

Peak RSS was sampled every 20 ms with `psutil`, and `ru_maxrss` was recorded as a process high-water mark. Both methods ran in one process that had already imported Docling and Torch, so the PyMuPDF figures include that baseline.

PyMuPDF stayed at about 392–406 MiB. Docling rose to about 976 MiB while loading the layout model on S01, then to about 1.62 GiB on S08 when RapidOCR ran, and the process high-water mark finished at **1630.7 MiB**. Later samples sit on that high-water mark, so their peaks are not separate per-page allocations.

## Extraction issues

Slide wording and cell values are omitted here. The git-ignored raw outputs still contain them.

**Reading order on multi-column slides.** On S02, sorted PyMuPDF text interleaves the two columns: a heading from the second column lands inside the first column’s bullets. Docling keeps each column as its own heading and list. The same column mixing shows up in the S07 derivation.

**Formulas.** With formula enrichment left off, Docling stores formula items with empty text and writes `<!-- formula-not-decoded -->` in Markdown (S05, S06, S07, S08, S09, S23, S24, S25). PyMuPDF returns the embedded glyphs, with broken spacing and private-use characters, including the single displayed loss on S05 and the multi-step derivation on S07.

**Scanned page.** S08 is a cropped textbook scan. PyMuPDF returns only the two-line title (75 characters). Docling OCR recovers the surrounding prose. The displayed equations are still empty formula items, and the OCR flattens subscripts and superscripts and substitutes characters in the notation.

**Figures.** Docling Markdown replaces a picture with `<!-- image -->` and omits labels the layout model placed inside that picture. The JSON still has those strings: the box labels on S15, the classifier names on S16, the neuron labels on S18, and the tree-node counts on S24. S18 Markdown is only the title plus an image placeholder (65 characters) while PyMuPDF dumps the labels in a scrambled order (1246 characters).

**Tables.** S21’s numeric matrix is a rendered image. PyMuPDF returns the title and two short callouts (164 characters). Docling rebuilds a 9×9 Markdown table. S20’s numeric matrix is a clean Markdown table. The symbolic matrix on the same slide has a corrupted header and a corrupted class label. S19’s comparison table is recognized as a table and then misaligned: two cell values share one cell, and later row labels shift into the value columns.

**Plots.** S14 Markdown keeps the title, the figure caption, and an image placeholder. The JSON also holds about 188 OCR fragments of heatmap cell values, not a table. S10–S13 keep short titles and callouts and treat the plot itself as a picture.

**Slide bullets.** Both methods keep the private-use bullet glyph (U+F0A1). Docling adds a Markdown list marker in front of it.

## Outputs

`data/experiments/document_processing/results/experiment_01/`

- `pymupdf/S01.md`–`S25.md` and matching `.json` (`get_text("dict")`)
- `docling/S01.md`–`S25.md` and matching `.json` (DoclingDocument)
- `metrics.json`, `run_metadata.json`, `errors.json`, `run.log`

Script: `experiments/document_processing/run_experiment_01.py`.

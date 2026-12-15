# Experiment 01B: Docling formula, picture, and chart enrichment

14 December 2026. Each feature is turned on alone, on the Experiment 01 standard PDF pipeline (RapidOCR, Heron layout, TableFormer accurate). Remote services stay off. No paid API is used. The demo is unchanged. Experiment 01 outputs were not overwritten.

Docling 2.159.0, docling-core 2.110.0, torch 2.15.0, transformers 5.27.1. Python 3.13.0 in `experiments/document_processing/.venv`. `mlx-vlm` and `bitsandbytes` are not installed. Machine RAM is 16 GB. Accelerator option is `auto`.

Script: `experiments/document_processing/run_experiment_01b.py`. Raw outputs: `data/experiments/document_processing/results/experiment_01b/` (git-ignored). This report does not quote slide text, formulas, or cell values.

## Formula enrichment

**Status: partial. S05–S08 have saved Markdown and JSON. S09 was interrupted with no file. S23, S24, and S25 were not started. No further samples were run after the picture feasibility test was stopped.**

Default preset `CodeFormulaVlmOptions`, repository `docling-project/CodeFormulaV2`. `do_formula_enrichment` true. Picture description, chart extraction, picture classification, and code enrichment stayed false.

### CPU fallback

`AUTO_INLINE` did not select MLX. The log says there is no MLX export or `supported_engines` entry for this model, and `mlx-vlm` is not installed. It selected the Transformers engine. That engine’s supported devices are CPU, CUDA, and XPU. On this Mac it removed MPS and loaded the model on CPU, bfloat16, `max_new_tokens` 2048. Layout still used MPS. No extra packages were installed.

### Performance bottleneck

Generation on CPU stayed under 1 token/s. One formula crop took about 61–73 seconds. Pages with several crops pay that cost once per crop, in sequential batches, and the sample is not saved until generation finishes.

| Sample | Crops in the logged batches | Generation | Sample elapsed |
| --- | --- | --- | --- |
| S05, smoke | 1 image, 57 tokens, 0.79 tok/s | 72.54 s | 101.123 s, including about 20 s to download the model |
| S05, 15:44 batch | 1 image, 57 tokens, 0.93 tok/s | 61.32 s | 68.832 s |
| S05, 16:09 batch | 1 image, 57 tokens, 0.89 tok/s | 63.93 s | 71.742 s |
| S06, 15:44 batch | 3 images, 149 tokens, 0.67 tok/s | 223.66 s | 225.074 s |
| S06, 16:09 batch | 3 images, 149 tokens, 0.75 tok/s | 199.44 s | 200.486 s |
| S07, 15:44 batch | 5 images then 3 images (350 tokens at 0.68 tok/s, then 223 tokens at 0.62 tok/s) | 514.80 s + 359.25 s | 875.528 s |
| S08, 15:44 batch | 4 images, 200 tokens, 0.68 tok/s | 293.76 s | 298.984 s |

Experiment 01 Docling, with enrichment off, took 0.164 s on S05. The added time is CPU decoding. S07 shows the bottleneck on a derivation slide: two batches and 875 s before the page was written. S09 of that same batch had already queued 4 crops when the process was stopped, so that page produced no file.

### Runs

Three artifacts are kept separate. They are not one metrics series.

| Run | What finished | Timing source | Files on disk |
| --- | --- | --- | --- |
| Smoke, 15:42–15:43 | S05 success, 330 characters, peak RSS 1241 MiB | `formula_metrics.json` still describes this run only | Markdown and JSON were replaced at 16:10. The replacement is also 330 characters. |
| Batch started 15:44:38, stopped 16:09:39 | S05 68.832 s, S06 225.074 s (498 characters), S07 875.528 s (1305 characters), S08 298.984 s (1304 characters). S09 interrupted. S23–S25 not started. | Terminal log of that process. `formula.log` does not contain these lines. Recovered copy: `formula_recovered_timings.json`. | S05 and S06 were overwritten by the next batch. S07 and S08 still have birth times 16:04:11 and 16:09:10. No S09 file. Exit code unknown. One leaked semaphore. |
| Batch started 16:09:44, stopped 16:15:24 | S05 71.742 s and S06 200.486 s. S07 interrupted during a 5-image CPU batch. S08–S25 not started by this process. | Terminal log. The on-disk `formula.log` kept only the first nine lines. | S05 and S06 on disk are this batch. S07 and S08 were not rewritten. Exit code unknown. One leaked semaphore. |

`formula.log` on the synced results path kept only the first nine lines. Each later log record raised `OSError: [Errno 11] Resource deadlock avoided` while flushing the file handler. The same errno showed up earlier on `.git/COMMIT_EDITMSG` in this OneDrive tree. Messages still reached the terminal, each followed by a logging traceback, so the run continued and the results log did not. The script now writes the live log under `/tmp/cognita_experiment_01b/` and copies it into the results directory after each sample, and it writes `*_metrics.json` after each sample so a stop keeps the timings that have finished.

### Accuracy on the files that exist

Compared with the sample page images. Experiment 01 had left `<!-- formula-not-decoded -->` on all four of these pages (1, 3, 7, and 4 placeholders). None of the enriched Markdown files still contain that placeholder.

- **S05** (one display formula, both timed runs). The loss expression matches the slide: a squared-error term plus a mix of an absolute-weight sum and a squared-weight sum. Identifier letters are split by spaces, so the LaTeX is not compact. The surrounding bullets match the slide. The private-use bullet glyph from Experiment 01 is still present.
- **S06** (three kernels, timed batch). Three formula regions, same count as the baseline placeholders. The linear kernel’s display formula is emitted under the polynomial heading, and the linear section keeps only its gloss. The polynomial left-hand side collapses the two inputs. The radial-basis formula matches the slide’s structure (exponential, scale, squared distance). Token spacing is split the same way as S05.
- **S07** (two-column derivation, 15:44 batch, 875.528 s). The linear predictor, the sigmoid, and the binary cross-entropy match the left column. The sigmoid block is duplicated and contains a broken text fragment inside the math. The partial of the pre-activation with respect to the weight, which the slide sets equal to the input, is missing as its own line. The product step is truncated and the delimiters do not balance. A second copy of the chain-rule block inserts alignment characters inside display math. The simplified gradient at the end is present twice. Column order is flattened, and right-column steps are merged into the left column.
- **S08** (scanned textbook page, 15:44 batch, 298.984 s). Four display formulas replace the four baseline placeholders. The residual-sum formula and the matrix form match the page, and the first two equation numbers are kept, with alignment characters inside the math. The normal equation drops the leading factor; that line is already clipped on the scan, and its equation number is dropped. The closed form for the coefficient vector matches the page; its equation number is dropped. Inline fitted-value notation in the following prose is flattened, and the hats are wrong. Those inline expressions were not separate formula items.

No formula run was treated as a reason to select an extractor.

## Picture description and chart extraction

**Status: not run yet in this report.** Feasibility is one sample each before the rest of the list: S15 for picture description (`HuggingFaceTB/SmolVLM-256M-Instruct`) and S10 for chart extraction (`ibm-granite/granite-vision-4.1-4b`). Chart extraction turns picture classification on inside the pipeline even when that flag stays false on the options object. The 4B chart model at the default scale is a memory risk on 16 GB; an out-of-memory failure will be recorded and will not be replaced with a paid API.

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

## Picture description

**Status: stopped during the S15 feasibility sample. No Markdown or JSON was written. The other picture samples were not started.**

Preset repository `HuggingFaceTB/SmolVLM-256M-Instruct`. `do_picture_description` true. Formula enrichment, chart extraction, picture classification, and code enrichment stayed false. The run began at 16:21:59 and the process was gone at 16:23:32. Exit code unknown. Shutdown warned of one leaked semaphore.

`AUTO_INLINE` logged that MLX is not available on Apple Silicon and selected Transformers. `mlx-vlm` is not installed. This is a different fallback from CodeFormulaV2, which has no MLX export; SmolVLM has an MLX export that this environment did not load. Transformers then removed MPS, because its supported devices are CPU, CUDA, and XPU, and loaded the model on CPU. Download took 69.72 s. Weight load took 0.23 s. Generation had just started on one image with `max_new_tokens` 200 when the process stopped, about 15 seconds later. No tokens/s measurement was recorded.

Local leftovers: `picture_metadata.json` and `picture.log`. There is no `picture_metrics.json` and no `picture/` output directory. The live log for this run was under `/tmp/cognita_experiment_01b/picture.log` and was copied into the results directory after the stop. Quality and hallucinations cannot be judged from this sample.

## Chart extraction

**Status: not started.**

The default preset is `ibm-granite/granite-vision-4.1-4b`. Enabling chart extraction also turns picture classification on inside the pipeline even when `do_picture_classification` stays false on the options object. The planned feasibility sample was S10. It was not run. On this 16 GB machine the 4B model, loaded beside the layout models at the default chart scale, may run out of memory. That failure was not observed, because the process never started. A later run must not replace an out-of-memory result with a paid API. `enable_remote_services` stays false.

## Logging failure

`formula.log` in the results directory kept only the first nine lines of the 16:09 batch. Flushing that file on the OneDrive tree raised `OSError: [Errno 11] Resource deadlock avoided`. The same errno appeared earlier on `.git/COMMIT_EDITMSG`. The 15:44 batch hit the same flush error on almost every log record. Messages still reached the terminal, each followed by a logging traceback, and conversion continued. The results log is not a complete record. Timings above were taken from the terminal logs and from `formula_metrics.json`.

The script now writes the live log under `/tmp/cognita_experiment_01b/`, copies it into the results directory after each finished sample, and writes metrics after each sample. A later invocation merges new sample records into `{feature}_metrics.json` and also writes that invocation alone under `results/experiment_01b/runs/`, so a resume does not drop samples already stored in the metrics file. These interrupted runs used the previous script, so they do not have `runs/` files.

## How to resume

Run one feature process at a time, from the repository root, with the experiment virtualenv. Do not install `mlx-vlm` or a paid client as part of repeating these runs. Do not re-run S05–S08 unless a new timed copy is required: S05 and S06 on disk are the 16:09 batch, and S07 and S08 are the 15:44 batch.

```bash
experiments/document_processing/.venv/bin/python experiments/document_processing/run_experiment_01b.py --feature formula --only S09 S23 S24 S25
experiments/document_processing/.venv/bin/python experiments/document_processing/run_experiment_01b.py --feature picture --only S15
experiments/document_processing/.venv/bin/python experiments/document_processing/run_experiment_01b.py --feature picture --only S10 S16 S17 S18 S22 S24 S25
experiments/document_processing/.venv/bin/python experiments/document_processing/run_experiment_01b.py --feature chart --only S10
```

Picture S15 has to finish and be read before the other picture pages. Chart S10 is the feasibility sample; S11–S14 wait on that result. Expect CPU generation near one minute per formula crop, and much longer on pages that contain several crops. If the chart model runs out of memory, record that and stop.

## Limitations still open

- No extractor is selected.
- Formula LaTeX from CodeFormulaV2 is structurally useful on the single-formula slide and unreliable on the multi-formula and two-column slides. Token spacing is split. S07 contains duplicated and truncated math.
- Picture description and chart extraction have no quality result.
- Both tested VLMs ran on CPU through Transformers. MPS was removed by the engine. MLX was not used.
- S09, S23, S24, and S25 have no formula output. S15 has no picture output.
- Demo tests that need Ollama or a FastEmbed download were not run again for this experiment. The offline demo tests from the V1 baseline were not repeated.
- Raw Markdown, JSON, logs, and sample pages stay under `data/` and are not in Git.

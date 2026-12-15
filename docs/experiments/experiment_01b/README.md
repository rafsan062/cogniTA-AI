# Experiment 01B

Docling formula enrichment, picture description, and chart extraction, each enabled alone on the Experiment 01 pipeline. Formula enrichment is a partial run. Picture description and chart extraction start with one feasibility sample each.

| Item | Location |
| --- | --- |
| Report | `experiment_01b_report.md` in this directory |
| Raw outputs | `data/experiments/document_processing/results/experiment_01b/` (git-ignored) |
| Recovered formula timings | `formula_recovered_timings.json` in that results directory. Kept separate from `formula_metrics.json`, which is still the S05 smoke run. |
| Script and pins | `experiments/document_processing/run_experiment_01b.py`, `experiments/document_processing/requirements.txt` |

The demo under `demo_project/` was not changed. No paid API is used.

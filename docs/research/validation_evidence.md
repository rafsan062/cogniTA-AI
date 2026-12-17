# Validation evidence

What was run, on what, and what was not run. Counts are copied from the development log and `docs/design-docs/canvas_ingestion_design.md`. Raw artifacts stay local.

## Canvas ingestion

Package: `src/cognita/ingestion/canvas/`. Tests: `tests/canvas_ingestion/`.

| Check | Result | Environment |
| --- | --- | --- |
| Unit and integration tests | 30/30 passed in 0.79 s | Python 3.14, pytest 9.2 |

The suite covers safe extraction, Unicode and trailing-space paths, a read-only nested-ZIP peek, XXE, zip-slip, symlink, and zip-bomb defenses, QTI stripping, link resolution, redaction, three-id discussions, `.doc` / `.docx` / `.pptx` scope, duplicate-alias and embedded-visual taint, override hash checks, the classifier protocol versus the deterministic layer, and Stage 5 URI closure.

End-to-end on the local export, both as a `.imscc` (413,693,812 bytes) and as the unpacked tree (446,608,057 bytes, 426 MiB). The two inputs produced the same summary and unit counts. Runtime about 1.7–1.9 s for Stages 1–5.

| Disposition | Count | Composition |
| --- | ---: | --- |
| Evaluated items | 454 | — |
| `AUTO_INCLUDE` | 90 | 31 wiki pages, 37 assignments, 22 deduplicated file assets. 15 embedded visuals kept on included pages |
| `NEEDS_REVIEW` | 116 | 8 quizzes, 12 restricted exam or solution documents, 96 unlinked tier-4 instructional documents (19 also flagged as an earlier term, 9 as a superseded sibling copy) |
| `AUTO_EXCLUDE` | 248 | 91 calendar events, 121 out-of-scope or unpublished file assets (13 restricted notebooks or archives caught from a ZIP central-directory peek), 14 rubrics, 8 announcements, 7 unpublished wiki pages, 6 discussions, 1 gradebook placeholder |

Safety checks reported for that run: 0 secret or answer-key leaks across the six emitted artifacts; restricted solution or quiz links neutralized on 10 active units; 0 dangling `cognita://` URIs across 68 included Canvas-native units.

Not validated: a second institution’s export, QTI 2.1, a `files_only` course, incremental re-ingest, or a real model behind `ContentClassifier`. Those are deferred in the design note. They do not retract the 30 tests or this one export run.

## Document processing

Experiment 01: 25/25 successes for PyMuPDF and for Docling. Empty `errors.json`. Times and the 1630.7 MiB high-water mark are in `experiment_record.md`.

Experiment 01B: formula files exist for S05–S08. S09, S23, S24, and S25 have no formula output. Picture and chart runs produced no extraction files. Exit codes for the stopped processes were not recovered (`unknown`), and each stopped formula or picture process warned of one leaked semaphore.

## Demo and prototype tests

`demo_project/` offline tests that do not call Ollama or download FastEmbed were run for the 14 December baseline: ingestion, chunking, prompt construction, backend selection, and the non-live tutor tests. The development log does not restate a new count for that day. These were not run again for Experiment 01B:

- `tests.test_retrieval`
- `tests.test_socratic.LiveTutorTest`
- `tests.test_backends.FastEmbedIndexTests`

Two local demo environments remain: `./venv` (Python 3.14.5, demo packages installed) and `./.venv` (Python 3.14.0, demo packages absent). The experiment environment is a third tree, Python 3.13.

The historical prototype is `cogniTA-AI-Demo` at `493123e`. This repository does not contain that repo’s test run from 9 November 2026, and none is claimed here.

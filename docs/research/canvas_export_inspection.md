# Canvas export inspection

14 December 2026. The full write-up, including filenames that identify answer keys and links that carry meeting secrets, stays in git-ignored `data/canvas_export_analysis.md`. This page keeps the structure and the counts. No course file was modified during the inspection.

## What was inspected

An IMS Common Cartridge 1.1 export of one Seattle University graduate machine-learning course, Canvas course 1631927, domain `seattleu.instructure.com`. The manifest date is 2026-12-01. Course settings give a window of 2026-01-06 through 2026-03-21, so the cartridge was exported after that window. Rights in the cartridge are private. `is_public` and `is_public_to_auth_users` are false.

The unpacked tree is 462 files, 75 directories, 446,608,057 bytes (426 MiB). The `.imscc` zip is 413,693,812 bytes. The manifest lists 461 `file href` entries. The one file on disk that the manifest does not list is `imsmanifest.xml`. No manifest entry was missing on disk.

`web_resources/` is 285 files and almost all of the bytes (about 425 MB). Wiki pages, assignments, quizzes, discussions, and settings together are under 1 MB.

| Extension | Files | Role in this export |
| --- | ---: | --- |
| `.pdf` | 138 | Slides, readings, syllabi, older exams, rubrics |
| `.zip` | 32 | Exercise bundles, including at least one answer-key archive |
| `.pptx` | 12 | Older student project decks |
| `.ipynb` | 35 | Labs and completed notebooks |
| `.png` | 32 | Screenshots and banners |
| `.jpg` / `.jpeg` | 17 | Photos and banners |
| `.csv` | 15 | Small teaching tables |
| `.docx` | 4 | Older exams and project reports |
| `.html` | 76 | 38 wiki pages and 38 assignment bodies |
| `.xml` | 92 | Manifest, settings, discussion pairs, quiz metadata |
| `.xml.qti` | 8 | Canvas-extended QTI with the quiz items |
| `.txt` | 1 | Placeholder body for the course-settings resource, not a manifest |

## How the cartridge is wired

Modules are wiki pages only. There are 12 modules, all `workflow_state` `active`, none locked, none requiring sequential progress, and none carrying a completion requirement. The organization tree in the manifest repeats those titles. Prefer `course_settings/module_meta.xml` if the two ever disagree. In this export they agree.

Wiki state lives in each page’s `<head>`: `identifier`, `workflow_state` (`active` or `unpublished`), and a front-page flag. Of 38 pages, 31 are active and 7 are unpublished. The unpublished pages are not module items. Active pages that are also outside the module list include the front page, logistics and policy pages, the textbook page, and the Python setup pages. A walk that follows only module items drops those pages. The front page’s title still names an earlier course, while the live course title is the machine-learning title in the manifest. The current syllabus page links the current-term syllabus file.

Each assignment directory holds `assignment_settings.xml` and one HTML body. Each quiz directory holds `assessment_meta.xml` and `assessment_qti.xml`. The quiz items are in `non_cc_assessments/{id}.xml.qti`. The `assessment_qti.xml` file in the quiz directory is an empty shell. Objective response conditions in the non-CC QTI are answer-key material and must stay out of a student index.

A graded discussion has three ids. Page links use `$CANVAS_OBJECT_REFERENCE$/assignments/{id}` with the assignment id nested inside `topicMeta`, not the topic id. Resolve that placeholder as assignment directory, else quiz directory, else the nested discussion assignment id.

`files_meta.xml` is not the file catalog. It marks two folders hidden (`Uploaded Media` and `Uploaded Media 2`) and 148 files hidden. Those 148 files are exactly the files in those two folders. Hidden means hidden in the student Files index. The current lecture PDFs linked from published pages are in the hidden `Uploaded Media 2` folder. Skipping hidden files drops the live lectures. The manifest’s 285 `webcontent` resources are the catalog.

`events.xml` has 91 events with titles and HTML descriptions only. No start or end time survived. The titles belong to an earlier offering. Descriptions contain conferencing join URLs. Redact those URLs. Do not treat this file as the current office-hour schedule.

`canvas_export.txt` is a placeholder body Canvas requires for the course-settings resource. The settings are the sibling XML files. Ignore the placeholder.

## Link conventions

Counted in HTML and XML bodies, excluding the manifest:

| Pattern | Count | Resolution |
| --- | ---: | --- |
| `$IMS-CC-FILEBASE$/…` | 96 refs, 80 unique files, 0 missing | Percent-decode, strip the query, prefix `web_resources/` |
| `$WIKI_REFERENCE$/pages/{id}` | 75 refs, 30 unique ids | Join `{id}` to wiki `<meta name="identifier">` |
| `$CANVAS_OBJECT_REFERENCE$/assignments/{id}` | 138 | Assignment directory, else quiz directory, else discussion assignment id |
| `$CANVAS_OBJECT_REFERENCE$/discussion_topics/{id}` | 3 | Two of the three topics are not in this export |
| `canvas_=1` or `canvas_qs_wrap` | 149 | Query decoration. Strip before resolving |
| YouTube links | 19 | External |

`data-api-endpoint` URLs use numeric file and assignment ids that are not in the export. Most name course 1631927. Others name earlier course ids (1593229, 1616951, 1599396, 1623430, 1596306) copied forward. When both a filebase placeholder and an API URL are present, the placeholder is the path that resolves. A few placeholders themselves point at objects that are not in this cartridge, including one wiki id that is the literal string `ml`.

External hosts that appear often, and that an ingester should treat as external rather than as files: the university conferencing host, DataCamp, the university site, and YouTube. Outlook Safe Link wrappers should be unwrapped or dropped. Conferencing URLs and DataCamp shared-link tokens should be redacted. No token or meeting secret is copied into this note.

Path rules this archive actually exercises:

1. Filebase paths are percent-encoded. Manifest hrefs for the same files contain raw spaces. Decode HTML. Do not encode manifest paths a second time.
2. Compare paths as Unicode. Nine screenshot names contain U+202F. Replacing it with a normal space misses the file.
3. Preserve trailing spaces and odd internal spaces.
4. 91 of 285 web-resource names contain a space. 68 names use a Canvas `-N` suffix immediately before the extension. The linked file can be the highest suffix, and that suffix can differ in bytes from the unsuffixed name.
5. The same basename in two folders can differ in bytes. Deduplicate by hash, not by basename.
6. Discussion topic HTML is escaped. Assignment and wiki bodies are real HTML. Unescape only the discussion prompt.
7. Wiki links use the `g…` resource id, not the page slug.

Of 285 web-resource files, 80 are targets of a filebase link. The other 205 are in the Files area only. A page-following ingest gets what the current modules name. A full-Files ingest also gets prior exams, answer keys, an older lecture set, and older project decks.

MD5 over all 462 files: 18 groups of exact duplicates, 21.4 MB that content-addressing would store once. Exact duplicates are mostly Canvas replacement copies or the same image under several names. There is no general rule that the unsuffixed name is the current file.

## What must stay out of a student index

The private analysis names the files. This note records only the classes:

- Names or path segments matching `key`, `answer`, `answers`, or `completed`, including keys that sit in folders that are not hidden.
- `web_resources/exam/`.
- Objective response conditions in the non-CC QTI. Those files are the answer keys for the current quizzes. Older quiz PDFs and zips are a separate, earlier sequence.
- Conferencing URLs and DataCamp shared-link tokens.
- Unpublished pages, unless an instructor later approves one.
- Calendar events from the earlier offering.

Strings from the earlier offering (`CPSC 5305`, Fall 2021, `20FQ`, and the older course title) occur inside an export whose course code is the current machine-learning code. Prefer a file that an active page actually links, inside an active module, over a file that only shares a week number in a folder name.

## Relation to the implemented engine

The inspection closed with an 11-step resolution order. That order was guidance. The engine later implemented on `feat/canvas-ingestion-engine` follows the same conventions without hardcoding this course’s ids or folder names. Scope and validation counts are in `docs/design-docs/canvas_ingestion_design.md` and `docs/research/validation_evidence.md`.

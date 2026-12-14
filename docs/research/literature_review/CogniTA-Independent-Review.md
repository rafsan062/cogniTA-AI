# CogniTA AI | Independent preliminary review

14 December 2026 · V1 research notes · Prepared before comparison with Gemini

**First experiment.** Take a slide that the tutor should use. Give the same vision-capable model the question with either the existing Markdown, the original slide image, or both. Then check whether the existing retriever could find that slide. This separates two decisions that can otherwise look identical when a student receives a wrong answer.

## 1. What the closest evidence says

[From Slides to Chatbots, §4.1 and Table 5](https://arxiv.org/html/2510.22272v2) is the first paper to read. Dinh and colleagues searched slide text using embeddings, then supplied the corresponding slide images to Qwen2-VL 72B. The visual experiment kept retrieval text-based. Selected exam scores out of 60 follow.

| Course | Slide text | Slide image | Difference |
|---|---:|---:|---:|
| Databases | 26.15 | 32.88 | +6.73 |
| Algorithms | 42.00 | 37.00 | −5.00 |
| Deep learning and neural networks | 45.38 | 41.85 | −3.53 |
| All six courses, mean | 40.87 | 42.50 | +1.63 |

The deep learning result matters for CogniTA. Even in a visually rich subject, a page image can lose to text. The study cannot tell us why, or how a local 4B model will behave. It covers one institution, measures exam answers, and uses extracted slide text. Our curated Markdown may already explain some visuals. Keep it as a separate reference condition so automation has to demonstrate what it preserves.

[MM-BizRAG, ACL Industry 2026](https://aclanthology.org/2026.acl-industry.134/) also separates the representation used to search from what the generator sees. It treats slides holistically and parses report layouts more explicitly. Its SlideVQA and enterprise evaluations justify testing different units for slides and textbooks. A portrait slide or landscape textbook page would defeat a rule based solely on orientation.

## 2. Where information can disappear

| Material | Likely failure | Candidate test |
|---|---|---|
| Exported slide | Selectable words survive while arrows, color and grouping disappear | Compare native text and a rendered page, including vector drawings |
| Scanned textbook | OCR misses symbols or interleaves columns | Check reading order and compare OCR with a specialist parser |
| Equation | A missing minus, transpose or subscript changes the lesson | Keep the crop and compare rendered LaTeX against it |
| Table or plot | Numbers detach from units, headers or legend | Ask for a named cell or series and require the supporting label |
| Progressive slide sequence | Near-duplicates fill the results or a later slide reveals the solution | Group related pages, retain distinct steps and test a hint request |
| Long derivation | A definition or assumption occurs on another page | Link the equation to its section and selectively add neighboring evidence |

**Hybrid preprocessing is plausible but has a blind spot.** Routing to OCR or vision only when text is missing skips mixed pages with perfectly legible labels. Compare that rule against a layout-aware pass and a whole-page reader. Audit some apparently clean pages. Count missed meaningful elements alongside processing time. OCR can recover labels without explaining which nodes an arrow connects.

### Candidates for a small comparison

- [Docling technical report](https://arxiv.org/abs/2408.09869) and [implementation](https://github.com/docling-project/docling). A reproducible baseline for layout, OCR, tables and structured export. Inspect the resulting order and figure links. A successful JSON export alone says little about extraction fidelity.
- [MinerU2.5](https://arxiv.org/abs/2509.22186). A specialist approach that analyzes layout at reduced resolution and recognizes selected regions at high resolution. Useful for dense formulas. Check whether cropping removes an outside legend or nearby definition.
- [Qwen3.5-4B model card](https://huggingface.co/Qwen/Qwen3.5-4B). A convenient general multimodal candidate for diagram questions. Confirm the deployed runtime actually accepts images with a visual-only test. Measure memory and latency on the 16 GB Mac before promising local performance. Use the same inputs with a stronger reader on misses to estimate the cost of model size.
- [PureDocBench](https://arxiv.org/abs/2605.07492) compares 40 models. Small specialists were competitive, degradation changed rankings and formulas remained difficult. Include clean exports and imperfect scans in separate groups. A parsing score cannot establish tutoring quality.

### Preservation experiment

For a single worked example, keep the original PDF version, page index, printed slide label, region coordinates, section, block type, source text and asset reference. Link generated descriptions to that region and mark their origin. Export Markdown for the existing tutor and compare it with a structured record plus images. Keep exact table headers and formula crops recoverable. If the tutor mistakes a curve for validation loss, the reviewer should be able to open the source and trace the error to extraction, description or generation.

## 3. Which retrieval improvements deserve a trial?

[ColPali](https://arxiv.org/abs/2407.01449) represents a page with multiple visual vectors and matches query tokens to local page features. This offers a more relevant document-search comparison than relying solely on a single CLIP-style image vector. It also adds storage and scoring work. For one course, measure actual index size and search time before introducing additional services.

[IRPAPERS](https://arxiv.org/abs/2602.17687) reports 78% Recall@5 for both text and image retrieval and 81% for their combination in one comparison over 180 scientific-paper questions. Different methods missed different pages. These are benchmark-specific results. Compare the actual missed questions before committing to two indexes.

| Question | Low-cost baseline | Escalation worth testing |
|---|---|---|
| “What does this course call L2 regularization?” | Current dense text search plus exact terms using BM25 | Combine ranks if the methods recover different evidence |
| “Why does the dashed curve turn upward?” | Search slide title, caption and prior conversation | Use the open slide ID if available, then compare page-image retrieval for unresolved cases |
| “Where did the second term come from?” | Locate equation and retrieve its surrounding explanation | Expand to the previous step when evidence spans pages |

**An overlooked control.** If students ask while viewing a PDF, compare search against simply supplying the current page reference. For an ambiguous “this curve” with no page context, asking which plot may be the best tutor behavior.

For slides, compare one slide per unit with the existing chunks. For textbooks, compare paragraph groups under headings with fixed-size chunks. Keep a worked example intact where possible. [Bennani and Moslonka](https://arxiv.org/abs/2601.14123) found no measurable benefit from overlap in their Natural Questions setup. That makes zero overlap a useful control. It does not settle the question for derivations. Hold total context budget constant and count distinct evidence pages.

## 4. A small course pilot

Suggested starting scale, adjustable to the available materials. Choose 24 pages across slides and textbook excerpts. Search the full available course corpus so similar pages compete. Prepare 30 prompts, five each for definitions, equations, plots, tables or diagrams, multi-page reasoning, and unsupported or ambiguous requests. Keep a few examples separate for tuning. Record acceptable pages, required regions, a short answer rubric and any forbidden answer reveal before running systems.

1. **Check preservation.** Inspect the 24 pages side by side. Count missing elements, wrong reading order, incorrect symbols and broken labels. Record conversion time and manual correction minutes per page.
2. **Check reading with known evidence.** On visual questions compare curated Markdown, automatically extracted text, original image, and text plus image with the same model and prompt. Record correctness and source support. If the correct page still produces a wrong answer, investigate rendering, representation or model limitations.
3. **Check search independently.** Start with current embeddings. Add lexical search, then test visual search on the same questions if important misses remain. Report hits at ranks 1 and 5, coverage of all required pages for multi-page prompts, and uniquely recovered cases. Accept equivalent slides where appropriate.
4. **Check the tutor.** Replay the strongest simple setup and its challenger end to end. Shuffle outputs for review. Track unsupported claims, correct abstentions, citation accuracy, median and slow-response latency, peak memory and cost. Report raw counts by category. Five examples per group can expose failures but cannot establish a reliable winner.

### One plot, three tutoring checks

Suppose a slide shows training loss falling while validation loss rises after a minimum.

- **Grounded** — Does the answer identify the two curves correctly and avoid inventing the epoch?
- **Transparent** — Does the cited page actually show the divergence, and is interpretation distinguished from visible evidence?
- **Socratic** — Does the first hint direct attention to the two trends without immediately giving away the diagnosis?

[MathDial](https://arxiv.org/abs/2305.14536) motivates checking premature solution disclosure separately from correctness. Its math dialogues do not establish learning gains for an ML course. A later student study would be needed for that claim.

## 5. Decision rules for the next discussion

- If text finds the page and the image fixes the answer, investigate selective visual input before adding a visual index.
- If text misses pages whose visual content answers the question, compare caption enrichment and visual retrieval. Check whether generated captions introduce unsupported facts.
- If both methods find the correct evidence but the tutor misreads it, compare crops, resolution and readers. More retrieval is unlikely to fix that case.
- If automatic conversion trails curated Markdown, measure correction time. A small set of manually reviewed exceptions may be practical for one course.

**Review scope.** Targeted reading of primary papers, benchmark reports, project documentation and a model card. The course study received the closest inspection. Several linked studies are preprints or author-reported evaluations. No local model, course files or benchmark was run. This is an independent first pass, with no Gemini results incorporated. For comparison, prioritize disagreements that change an experiment and check whether both reviews rely on the same underlying study.

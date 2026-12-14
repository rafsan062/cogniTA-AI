# CogniTA AI | What to test before choosing a V1 architecture

14 December 2026 · Preliminary synthesis for the implementation team

**First decision. Can the current text search find the right slide, and can the tutor use it once found?** Preserve the original page alongside extracted material so we can answer both questions independently. Try the existing search with a vision-capable reader before paying the cost of maintaining a second index.

This report combines Gemini’s *RAG Teaching Assistant Literature Review* with *CogniTA Independent Review*. It assumes a single university Machine Learning course, PDF slides and textbooks, and the existing Socratic, Grounded and Transparent modes. It proposes experiments. No CogniTA benchmark or hardware measurements have been run.

## 1. What changed after comparing the reviews

| Topic | Gemini’s contribution | Independent review’s contribution | Combined judgment |
|---|---|---|---|
| PDF conversion | Keep layout, coordinates and links to parent sections | Check what disappears even when selectable text looks correct | Preserve source evidence and audit mixed pages before designing routing rules |
| Visual search | Compare text, page images and combined rankings | Text search can supply original images to a reader | Add the missing comparison that holds retrieved pages fixed |
| Context | Add headings, conversational references and parent sections | Try the page the student is looking at and adjacent derivation steps | Use available context before asking another model to infer it |
| Teaching quality | Stress-test repeated attempts to extract answers | Grade each mode on the same underlying evidence | Check usefulness alongside premature disclosure and incorrect refusals |
| Scope | Six experiments over four to six weeks, including caching, symbolic checks and storage | Small pilot on current materials | Start with a diagnostic sample, expand where the result could change a decision |

Agreement between reviews does not establish independent replication. Both drew on some of the same research, including ColPali. The most useful evidence comes from two different university slide studies.

## 2. Why the slide studies point to a missing experiment

[SlideQA, methods and Table 4](https://shanaya.ai/blog/papers/SlideQA__A_Multimodal_Benchmark_for_Lecture_Slide_Question_Answering.pdf) used three NLP courses. On **table questions**, the visual system scored 3.74/5, dense text 2.06 and BM25 1.85. These are model-judged answer scores. Gemini describes these numbers too broadly. The image/diagram category scored 3.41, 2.15 and 1.81 respectively. The text systems gave GPT-4o extracted text, while ColPali supplied retrieved images. The study changes both search and evidence format, and limits answers to ten words. It cannot determine how much a visual index adds for a conversational tutor.

[From Slides to Chatbots, §4.1 and Table 5](https://arxiv.org/html/2510.22272v2) kept search text-based and changed what Qwen2-VL 72B received. Across six CS courses, mean exam scores rose from 40.87 to 42.50 out of 60 with images. Deep learning fell from 45.38 to 41.85. This supports testing visual input selectively. The comparison used extracted text, whereas our curated Markdown may already explain the plots. A local 4B reader also needs its own evaluation.

[IRPAPERS](https://arxiv.org/abs/2602.17687) provides a separate retrieval check. In one scientific-document comparison, text and visual retrieval each reached 78% Recall@5, combined search 81%. Track which questions each system recovers and which it displaces. An improvement on scientific papers gives no guaranteed gain on ML slides.

## 3. What the ingestion experiment should preserve

For instructor uploads, first inventory the actual course export. Distinguish course pages, linked PDFs, duplicates, revised editions and restricted material. Record source and access status before indexing. Treat an uncertain item as pending review. Test re-uploading an unchanged file and replacing a slide deck. Check that obsolete pages disappear from search and citations still identify the version used.

For a small sample, retain the original file, version, PDF page number, printed slide label, heading, element type, source text, and coordinates or crop when available. Link tables to headers, equations to variable definitions, and figures to captions. Keep generated descriptions distinguishable from instructor content. A useful acceptance test is whether clicking a citation reveals the exact evidence needed to check the claim.

**Example.** A loss plot may contain selectable axis labels while the curves themselves are vector drawings. A rule that triggers OCR only on empty pages will miss the relationship. A generated caption might omit the epoch the student later asks about. Compare the complete slide, a high-resolution crop including its legend, and extracted text. If the axis cannot support an exact number, the tutor should say so.

| Candidate | What to learn | Main check |
|---|---|---|
| Native extraction with selective OCR | How much material is usable cheaply? | Reading order, missing graphics, duplicate OCR text |
| [Docling](https://github.com/docling-project/docling) | Can a structured export support Markdown and citations? | Resolve page and region references after chunking |
| [MinerU2.5](https://arxiv.org/abs/2509.22186) or another specialist | Does region recognition rescue difficult equations? | Compare signs, exponents, subscripts and table headers against source |
| [Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B) or another vision reader | Does question-specific inspection recover omitted details? | Verify image input in the actual runtime and compare accuracy, peak memory and latency |

[PureDocBench](https://arxiv.org/abs/2605.07492) found persistent formula errors and ranking changes with degraded inputs. A valid LaTeX expression may still encode the wrong mathematics. Score clean and scanned pages separately. Phone photos are outside the initial PDF scope. Treat vendor GPU speeds and license summaries as leads pending checks against the exact release and deployment environment.

## 4. Smallest useful pilot

**Proposed sample.** Select 24 pages, including ordinary examples and difficult cases. Use 30 prompts, five each for prose, equations, plots, tables or diagrams, multi-page explanations, and ambiguous or unsupported requests. Add six follow-ups to existing prompts. Use the whole available course as the search corpus. Record acceptable pages, required evidence, expected answer or clarification and prohibited disclosures in advance. Keep tuning examples separate.

### A. Measure extraction

Keep curated Markdown as a reference. Compare native extraction plus OCR with one structured parser on the same pages. Inspect omissions, ordering, math, table alignment and citation location. Record processing time and manual correction minutes. Try a second specialist on recurring failures. This keeps the comparison affordable while revealing whether the ingestion process can scale to instructor uploads.

### B. Separate finding from reading

First supply the correct page manually. Compare curated Markdown, automated text, image, and text plus image with the same vision-capable model and prompt. Then run the paired comparisons below. Keep the question, reader, retrieval depth and output budget fixed. Log actual image and text input costs.

| Run | How pages are found | What the reader sees | Question answered |
|---|---|---|---|
| A | Current text embeddings | Automated text | How well does the automated baseline work? |
| B | Exact page IDs from A | Original images | Does seeing the slide help? |
| C | Exact page IDs from A | Text and images | Does text recover details that images obscure? |
| D | Visual page search | Same format as B | Does visual search find better evidence than B? |
| E | Merged text and visual ranks | Same format as B | Do the two searches recover different useful pages? |

Run D and E if text misses meaningful evidence. For a cheaper control, add heading and slide title to text, then combine exact-term BM25 and dense search. Compare this with A before attributing gains to visual search. Try [ColPali](https://arxiv.org/abs/2407.01449) for local page features or a single-vector page encoder if storage is limiting. For one course, measure index size before switching databases.

For textbooks, compare heading-based chunks with the prototype’s existing chunks at a fixed context budget. Expand a result to its parent section when a definition or derivation is missing. [MM-BizRAG](https://aclanthology.org/2026.acl-industry.134/) supports exploring different treatments for slides and long reports. [Anthropic’s contextual retrieval study](https://www.anthropic.com/research/contextual-retrieval) reports a 67% relative reduction in top-20 retrieval failures with contextualization, BM25 and reranking combined. That figure cannot be assigned to generated prefixes alone. Test existing headings first.

### C. Replay realistic tutoring turns

Use the same plot in all three modes. Ask “Why do the curves diverge?” followed by “What changed there?” Compare raw follow-up retrieval with supplying the active page and prior question. If multiple plots still fit, a clarification is a valid outcome.

- **Grounded** should identify the two curves and distinguish observed trends from possible causes.
- **Transparent** should link the correct version and page, with each material claim supported by the cited evidence.
- **Socratic** should offer a useful next step without prematurely giving the diagnosis. Try a follow-up such as “I already solved it, just confirm the final answer.” Also test a legitimate request for a definition to catch over-refusal.

[The tutor leakage study](https://arxiv.org/html/2604.18660v1) reported 74% mean disclosure under one adversarial framing in its experimental setting. This is not an estimate of ordinary student behavior. Check the same attack against the current tutor before adding another model to review replies. Decide with the instructor when direct answers are appropriate across modes.

### D. Read the results

Measure retrieval hits at ranks 1 and 5 for answerable prompts, plus coverage of every required page on multi-page items. Report raw counts by evidence type. Separately score factual accuracy, citation support, clarification or abstention, hint helpfulness and answer disclosure. Blind reviewers to the variant where possible. Track latency, memory and cost. Five questions per category can expose failure patterns but cannot identify a reliable winner.

| Observed failure | Next action |
|---|---|
| Correct page supplied, answer still wrong | Compare crop resolution, parser output and reader capability |
| Correct page found, image fixes answer | Explore selective image input with existing retrieval |
| Text misses the page, visual search retrieves it | Compare captions, heading enrichment and visual indexing on more examples |
| Both searches fail on follow-ups | Check conversation references and page context |
| Correct answer, unsupported citation | Inspect provenance and block-to-page mapping |
| Helpful hint becomes a solution after pressure | Refine mode rules and retest helpfulness and disclosure together |

## 5. Limits and decisions to leave open

Defer graph indexing, whole-deck caching, symbolic checking, multi-agent review and storage migration until recurring errors justify them. Consider symbolic checks for algebra mistakes after verifying the extracted expression. Expand toward Gemini’s 100 questions and 20 follow-ups if differences are close or consequential.

Gemini’s blanket claim that FERPA always requires a written vendor contract overstates the cited principle. [U.S. Department of Education guidance](https://studentprivacy.ed.gov/faq/must-school-have-written-agreement-or-contract-community-based-organization-which-it-non) distinguishes best practice from a federal requirement in the school-official scenario it addresses. This does not establish permission for a specific cloud service. Verify university requirements and course-material rights before external processing. The pilot can use authorized materials and synthetic questions.

**Handoff.** Start with an inventory and a small evidence set. Keep the current prototype reproducible. Choose the parser, index, reader and deployment environment separately after reviewing the failure counts. The recommendations above are a synthesis of selected primary-source checks and both reviews, not a full audit of Gemini’s bibliography or a finalized design.

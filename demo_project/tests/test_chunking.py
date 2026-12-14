import re
import unittest

from tutor.chunking import (
    ChunkConfig,
    chunk_document,
    chunk_documents,
    find_coverage_issues,
    parse_front_matter,
)
from tutor.ingestion import PROJECT_ROOT, Document, load_documents


def words(text):
    return len(text.split())


SMALL = ChunkConfig(
    target_tokens=40,
    max_tokens=60,
    min_tokens=10,
    overlap_tokens=15,
    count_tokens=words,
)


def make_doc(content, filename="lecture.md", source_type="processed_pdf"):
    return Document(
        doc_id="doc123",
        content=content,
        filename=filename,
        relative_path=f"course/processed/{filename}",
        source_type=source_type,
    )


def paragraph(count, prefix="w"):
    return " ".join(f"{prefix}{i}" for i in range(count))


def slide(number, body_words, title=None):
    title = title or f"Topic {number}"
    return f"## Slide {number:02d} — {title}\n\n{paragraph(body_words, f's{number}w')}\n\n"


def fence_lines(text):
    return re.findall(r"^ {0,3}```", text, re.MULTILINE)


class ChunkBoundaryTests(unittest.TestCase):
    def test_short_document_becomes_one_chunk(self):
        doc = make_doc("# Title\n\nA short page.\n", filename="ICE9.md", source_type="canvas")

        [chunk] = chunk_document(doc, SMALL)

        self.assertEqual(chunk.content, "# Title\n\nA short page.")
        self.assertEqual(chunk.chunk_index, 0)
        self.assertEqual(chunk.section_heading, "Title")
        self.assertEqual(chunk.heading_path, ("Title",))
        self.assertEqual(chunk.page_label, None)

    def test_unrelated_small_slides_are_not_merged_to_reach_target(self):
        doc = make_doc("# Lecture\n\n" + "".join(slide(n, 8) for n in range(1, 6)))

        chunks = chunk_document(doc, SMALL)

        self.assertEqual(find_coverage_issues(doc, chunks), [])
        self.assertEqual([(c.page_start, c.page_end) for c in chunks], [(n, n) for n in range(1, 6)])
        self.assertTrue(chunks[0].content.startswith("# Lecture"))
        for chunk in chunks[1:]:
            self.assertRegex(chunk.content, r"^## Slide ")

    def test_slides_sharing_a_title_topic_are_merged(self):
        doc = make_doc(
            "# Lecture\n\n"
            + slide(1, 8, "Why Python?")
            + slide(2, 8, "ML Application: Traffic")
            + slide(3, 8, "ML Application: Search")
            + slide(4, 8, "Unsupervised Learning: Overview")
            + slide(5, 8, "Unsupervised Machine Learning: Tasks")
        )

        chunks = chunk_document(doc, SMALL)

        self.assertEqual([c.page_label for c in chunks], ["Slide 1", "Slides 2–3", "Slides 4–5"])

    def test_section_divider_attaches_to_the_following_slide(self):
        doc = make_doc(
            "# Lecture\n\n"
            + slide(1, 8, "Break")
            + slide(2, 3, "Python Setup (Section Divider)")
            + slide(3, 8, "Why Python?")
            + slide(4, 3, "Coming Up (Transition)")
            + slide(5, 8, "Next Class")
        )

        chunks = chunk_document(doc, SMALL)

        self.assertEqual([c.page_label for c in chunks], ["Slide 1", "Slides 2–3", "Slides 4–5"])

    def test_continued_slide_joins_previous_slide(self):
        doc = make_doc("# L\n\n" + slide(1, 8, "Results") + slide(2, 8, "Summary (Continued)"))

        chunks = chunk_document(doc, SMALL)

        self.assertEqual([c.page_label for c in chunks], ["Slides 1–2"])

    def test_subsections_do_not_cross_unrelated_pdf_pages(self):
        doc = make_doc(
            "# Syllabus\n\n## PDF Page 01 — Info\n\n### Contact\n\nEmail.\n\n"
            "## PDF Page 02 — Grading\n\n### Quizzes\n\nFive quizzes.\n"
        )

        chunks = chunk_document(doc, SMALL)

        self.assertEqual([c.page_label for c in chunks], ["Page 1", "Page 2"])
        self.assertEqual(chunks[1].section_headings, ("PDF Page 02 — Grading", "Quizzes"))

    def test_nested_heading_path_and_inherited_slide_number(self):
        doc = make_doc(
            "# Doc\n\n## Slide 02 — Models\n\n"
            + paragraph(40)
            + "\n\n### Details\n\n"
            + paragraph(30, "d")
            + "\n"
        )

        chunks = chunk_document(doc, SMALL)
        details = next(chunk for chunk in chunks if chunk.content.startswith("### Details"))

        self.assertEqual(details.heading_path, ("Doc", "Slide 02 — Models", "Details"))
        self.assertEqual(details.section_heading, "Details")
        self.assertEqual((details.page_start, details.page_end), (2, 2))
        self.assertIn("Section: Slide 02 — Models > Details", details.context)

    def test_pdf_page_headings_are_detected(self):
        doc = make_doc("# Syllabus\n\n## PDF Page 03 — Grading\n\nWeights.\n")

        [chunk] = chunk_document(doc, SMALL)

        self.assertEqual(chunk.page_label, "Page 3")


class ChunkMetadataTests(unittest.TestCase):
    def test_chunks_carry_document_metadata_and_context(self):
        doc = make_doc("# Lecture\n\n" + "".join(slide(n, 15) for n in range(1, 5)))

        chunks = chunk_document(doc, SMALL)
        second = chunks[1]

        for chunk in chunks:
            self.assertEqual(chunk.doc_id, "doc123")
            self.assertEqual(chunk.filename, "lecture.md")
            self.assertEqual(chunk.relative_path, "course/processed/lecture.md")
            self.assertEqual(chunk.source_type, "processed_pdf")
            self.assertEqual(chunk.document_title, "Lecture")
            self.assertTrue(chunk.chunk_id.startswith("doc123-"))
            self.assertTrue(chunk.text.startswith(chunk.context))
            self.assertTrue(chunk.text.endswith(chunk.content))
        self.assertEqual([chunk.chunk_index for chunk in chunks], list(range(len(chunks))))
        self.assertIn("Source: Lecture\nFile: lecture.md", second.context)
        self.assertIn(f"Section: {second.section_heading}", second.context)
        self.assertIn(f"Location: {second.page_label}", second.context)

    def test_multi_slide_chunk_lists_every_slide_title_and_full_range(self):
        titles = ["Bad Data: Sampling", "Bad Data: Noise", "Bad Data: Features"]
        doc = make_doc("# L\n\n" + "".join(slide(n, 5, t) for n, t in enumerate(titles, start=4)))

        [chunk] = chunk_document(doc, SMALL)

        self.assertEqual(chunk.page_label, "Slides 4–6")
        self.assertEqual((chunk.page_start, chunk.page_end), (4, 6))
        self.assertEqual(
            chunk.section_headings,
            ("L", *(f"Slide {n:02d} — {t}" for n, t in enumerate(titles, start=4))),
        )
        self.assertIn("Location: Slides 4–6", chunk.context)


class FrontMatterTests(unittest.TestCase):
    CONTENT = (
        "---\n"
        'title: "Week 1"\n'
        'source_pdf: "Week 1-session 1-Introduction-4.pdf"\n'
        "source_pdf_pages: 46\n"
        "---\n\n"
        "# Week 1\n\n## Slide 01 — Title\n\nHello.\n"
    )

    def test_front_matter_becomes_metadata_and_is_left_out_of_chunk_text(self):
        doc = make_doc(self.CONTENT)

        chunks = chunk_document(doc, SMALL)

        self.assertEqual(find_coverage_issues(doc, chunks), [])
        self.assertTrue(chunks[0].content.startswith("# Week 1"))
        for chunk in chunks:
            self.assertNotIn("source_pdf_pages", chunk.text)
            self.assertEqual(chunk.source_pdf, "Week 1-session 1-Introduction-4.pdf")
            self.assertEqual(chunk.front_matter["source_pdf_pages"], 46)
            self.assertEqual(chunk.front_matter["title"], "Week 1")
        self.assertIn("File: Week 1-session 1-Introduction-4.pdf", chunks[0].context)
        self.assertEqual(doc.content, self.CONTENT)

    def test_unsupported_yaml_stays_in_content(self):
        content = "---\ntags:\n  - ml\n---\n\n# Notes\n\nBody.\n"
        doc = make_doc(content)

        chunks = chunk_document(doc, SMALL)

        self.assertEqual(parse_front_matter(content), ({}, 0))
        self.assertTrue(chunks[0].content.startswith("---\ntags:"))
        self.assertIsNone(chunks[0].source_pdf)
        self.assertEqual(find_coverage_issues(doc, chunks), [])

    def test_unclosed_front_matter_is_treated_as_body(self):
        content = "---\ntitle: Draft\n\n# Notes\n\nBody.\n"

        self.assertEqual(parse_front_matter(content), ({}, 0))
        chunks = chunk_document(make_doc(content), SMALL)
        self.assertTrue(chunks[0].content.startswith("---"))


class ContentPreservationTests(unittest.TestCase):
    def test_content_is_exact_source_slice(self):
        content = (
            "# Week 1\r\n\n## Slide 01 — Loss\r\n\n"
            "Loss: \\(L\\) — café ✓\n\n$$\nL(\\theta) = \\frac{1}{n}\\sum_i e_i^2\n$$\n"
        )
        doc = make_doc(content)

        chunks = chunk_document(doc, SMALL)

        self.assertEqual(find_coverage_issues(doc, chunks), [])
        joined = "".join(chunk.content for chunk in chunks)
        self.assertIn("\r\n", joined)
        self.assertIn("\\frac{1}{n}", joined)

    def test_table_with_lead_in_stays_together(self):
        table = "| Model | Error |\n|---|---:|\n" + "".join(f"| m{i} | 0.{i} |\n" for i in range(5))
        doc = make_doc(
            "# Doc\n\n## Slide 01 — Results\n\n"
            + paragraph(30)
            + "\n\nResults are shown below:\n\n"
            + table
        )

        chunks = chunk_document(doc, SMALL)
        holder = [chunk for chunk in chunks if "| Model | Error |" in chunk.content]

        self.assertEqual(len(holder), 1)
        self.assertIn("Results are shown below:", holder[0].content)
        self.assertIn("| m4 | 0.4 |", holder[0].content)
        self.assertEqual(find_coverage_issues(doc, chunks), [])

    def test_code_block_and_equation_are_not_split_when_they_fit(self):
        code = "```python\n" + "".join(f"x{i} = {i}\n" for i in range(10)) + "```\n"
        math = "$$\nE = mc^2 + \\alpha \\beta \\gamma\n$$\n"
        doc = make_doc(
            "# Doc\n\n## Slide 01 — Code\n\n"
            + paragraph(25)
            + "\n\n"
            + code
            + "\n"
            + paragraph(15, "m")
            + "\n\n"
            + math
        )

        chunks = chunk_document(doc, SMALL)

        self.assertEqual(find_coverage_issues(doc, chunks), [])
        for chunk in chunks:
            self.assertEqual(len(fence_lines(chunk.content)) % 2, 0, chunk.content)
            self.assertEqual(chunk.content.count("$$") % 2, 0, chunk.content)
            self.assertEqual((chunk.fence_open, chunk.fence_close), ("", ""))


class OversizedContentTests(unittest.TestCase):
    def test_oversized_section_is_split_with_limited_overlap(self):
        body = "\n\n".join(paragraph(12, f"p{i}_") for i in range(10))
        doc = make_doc(f"# Doc\n\n## Slide 05 — Long\n\n{body}\n")

        chunks = chunk_document(doc, SMALL)

        self.assertGreater(len(chunks), 2)
        self.assertEqual(find_coverage_issues(doc, chunks), [])
        overlapping = [chunk for chunk in chunks if chunk.overlap_chars]
        self.assertTrue(overlapping)
        for chunk in chunks:
            self.assertLessEqual(chunk.token_count, SMALL.max_tokens)
            self.assertFalse(chunk.oversized)
            self.assertEqual(chunk.page_label, "Slide 5")
        for chunk in chunks[1:]:
            self.assertEqual(chunk.section_heading, "Slide 05 — Long")
            self.assertIn("Section: Slide 05 — Long", chunk.context)
        for chunk in overlapping:
            repeated = doc.content[chunk.char_start : chunk.char_start + chunk.overlap_chars]
            self.assertLessEqual(words(repeated), SMALL.overlap_tokens)

    def test_oversized_table_splits_by_rows_and_repeats_header_in_context(self):
        rows = "".join(f"| r{i} | v{i} |\n" for i in range(40))
        doc = make_doc(f"# Doc\n\n## Slide 07 — Data\n\n| Name | Value |\n|---|---|\n{rows}")

        chunks = chunk_document(doc, SMALL)
        table_chunks = [chunk for chunk in chunks if "| r" in chunk.content]

        self.assertGreater(len(table_chunks), 1)
        self.assertEqual(find_coverage_issues(doc, chunks), [])
        for chunk in table_chunks[1:]:
            self.assertIn("| Name | Value |", chunk.context)
            self.assertRegex(chunk.content, r"^\| r\d+ \|")
        for chunk in chunks:
            self.assertLessEqual(chunk.token_count, SMALL.max_tokens)
        for i in range(40):
            self.assertEqual(sum(f"| r{i} |" in chunk.content for chunk in chunks), 1)

    def test_long_paragraph_splits_at_sentences(self):
        sentences = " ".join(f"{paragraph(9, f's{i}_')}." for i in range(15))
        doc = make_doc(f"# Doc\n\n{sentences}\n")

        chunks = chunk_document(doc, SMALL)

        self.assertGreater(len(chunks), 1)
        self.assertEqual(find_coverage_issues(doc, chunks), [])
        for chunk in chunks[1:]:
            self.assertRegex(chunk.content, r"^s\d+_0 ")

    def test_very_long_sentence_falls_back_to_word_boundaries(self):
        sentence = paragraph(200, "word") + "."
        doc = make_doc(f"# Doc\n\n{sentence}\n")

        chunks = chunk_document(doc, SMALL)

        self.assertGreater(len(chunks), 3)
        self.assertEqual(find_coverage_issues(doc, chunks), [])
        for chunk in chunks:
            self.assertLessEqual(chunk.token_count, SMALL.max_tokens)
            self.assertFalse(chunk.oversized)

    def test_split_code_block_text_keeps_valid_fences(self):
        code = "```python\n" + "y = value + 1\n" * 60 + "```\n"
        doc = make_doc(f"# Doc\n\n## Slide 03 — Code\n\nRun this:\n\n{code}\nDone.\n")

        chunks = chunk_document(doc, SMALL)
        code_chunks = [c for c in chunks if "y = value" in c.content]

        self.assertGreater(len(code_chunks), 2)
        self.assertEqual(find_coverage_issues(doc, chunks), [])
        for chunk in chunks:
            self.assertLessEqual(chunk.token_count, SMALL.max_tokens)
            self.assertEqual(len(fence_lines(chunk.text)) % 2, 0, chunk.text)
            self.assertNotRegex(chunk.content, r"\A```\s*\Z")
        self.assertEqual(code_chunks[0].fence_close, "```")
        for chunk in code_chunks[1:]:
            self.assertEqual(chunk.fence_open, "```python")
        self.assertEqual(code_chunks[-1].fence_close, "")
        self.assertIn("Done.", code_chunks[-1].content)

    def test_split_display_math_text_keeps_delimiters(self):
        lines = "".join(f"a_{i} + b_{i} + c_{i} \\\\\n" for i in range(40))
        doc = make_doc(f"# Doc\n\n$$\n{lines}$$\n")

        chunks = chunk_document(doc, SMALL)

        self.assertGreater(len(chunks), 1)
        self.assertEqual(find_coverage_issues(doc, chunks), [])
        for chunk in chunks:
            self.assertEqual(chunk.text.count("$$") % 2, 0, chunk.text)

    def test_unsplittable_line_is_kept_whole_and_flagged(self):
        equation = "$$ " + " + ".join(f"x_{i}" for i in range(60)) + " $$"
        code_line = "```\n" + " ".join(f"t{i}" for i in range(80)) + "\n```"
        doc = make_doc(f"# Doc\n\n{equation}\n\n## Code\n\n{code_line}\n")

        chunks = chunk_document(doc, SMALL)

        self.assertEqual(find_coverage_issues(doc, chunks), [])
        self.assertEqual(sum(equation in chunk.content for chunk in chunks), 1)
        self.assertEqual(sum(code_line in chunk.content for chunk in chunks), 1)
        oversized = [chunk for chunk in chunks if chunk.oversized]
        self.assertEqual(len(oversized), 2)
        for chunk in oversized:
            self.assertGreater(chunk.token_count, SMALL.max_tokens)


class MalformedMarkdownTests(unittest.TestCase):
    def test_unclosed_fence_and_odd_headings_are_handled(self):
        content = (
            "#NotAHeading\n\n# Top\n\n### Skipped Level\n\ntext\n\n"
            "```python\nprint('never closed')\n" + "y = 1\n" * 80
        )
        doc = make_doc(content)

        chunks = chunk_document(doc, SMALL)

        self.assertEqual(find_coverage_issues(doc, chunks), [])
        self.assertTrue(any(chunk.heading_path == ("Top", "Skipped Level") for chunk in chunks))
        self.assertNotIn("NotAHeading", " ".join(chunk.section_heading for chunk in chunks))
        self.assertEqual(chunks[-1].fence_close, "```")
        for chunk in chunks:
            self.assertEqual(len(fence_lines(chunk.text)) % 2, 0)

    def test_document_without_headings_uses_filename_as_title(self):
        doc = make_doc("Plain notes without headings.\n", filename="notes.md")

        [chunk] = chunk_document(doc, SMALL)

        self.assertEqual(chunk.section_heading, "notes")
        self.assertEqual(chunk.heading_path, ())

    def test_whitespace_only_document_has_no_chunks(self):
        self.assertEqual(chunk_document(make_doc("\n  \n"), SMALL), [])


class DeterministicIdTests(unittest.TestCase):
    def test_ids_are_repeatable_unique_and_survive_later_edits(self):
        original = "# Lecture\n\n" + "".join(slide(n, 20) for n in range(1, 7))
        edited = original.replace("s6w19", "s6w19 extra words added")

        first = chunk_document(make_doc(original), SMALL)
        again = chunk_document(make_doc(original), SMALL)
        changed = chunk_document(make_doc(edited), SMALL)

        self.assertEqual([c.chunk_id for c in first], [c.chunk_id for c in again])
        self.assertEqual(len({c.chunk_id for c in first}), len(first))
        self.assertEqual(first[0].chunk_id, changed[0].chunk_id)
        self.assertNotEqual(first[-1].chunk_id, changed[-1].chunk_id)


class CourseCorpusChunkingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = ChunkConfig()
        cls.documents = load_documents().documents
        cls.chunks = chunk_documents(cls.documents, cls.config)

    def test_every_document_is_fully_covered(self):
        for doc in self.documents:
            with self.subTest(doc=doc.filename):
                doc_chunks = [c for c in self.chunks if c.doc_id == doc.doc_id]
                self.assertTrue(doc_chunks)
                self.assertEqual(find_coverage_issues(doc, doc_chunks), [])

    def test_chunks_respect_token_budget_and_ids_are_unique(self):
        self.assertEqual(len({c.chunk_id for c in self.chunks}), len(self.chunks))
        for chunk in self.chunks:
            self.assertLessEqual(chunk.token_count, self.config.max_tokens, chunk.relative_path)
            self.assertFalse(chunk.oversized)

    def test_code_fences_and_display_math_are_never_split(self):
        for chunk in self.chunks:
            with self.subTest(chunk=f"{chunk.filename}#{chunk.chunk_index}"):
                self.assertEqual(len(fence_lines(chunk.text)) % 2, 0)
                self.assertEqual(chunk.text.count("$$") % 2, 0)

    def test_converted_pdfs_link_to_existing_source_pdf(self):
        for chunk in self.chunks:
            if chunk.source_type == "processed_pdf":
                with self.subTest(chunk=f"{chunk.filename}#{chunk.chunk_index}"):
                    self.assertIsNotNone(chunk.source_pdf)
                    self.assertTrue((PROJECT_ROOT / "course/raw/pdfs" / chunk.source_pdf).is_file())
                    self.assertFalse(chunk.content.startswith("---"))
                    self.assertNotIn("source_pdf:", chunk.text)
            else:
                self.assertIsNone(chunk.source_pdf)

    def test_page_ranges_match_slide_and_page_markers_in_content(self):
        heading = re.compile(r"^## (?:Slide|PDF Page) (\d+)\b", re.MULTILINE)
        source_line = re.compile(r"PDF page (\d+) of \d+")
        for chunk in self.chunks:
            if chunk.page_start is None:
                continue
            with self.subTest(chunk=f"{chunk.filename}#{chunk.chunk_index}"):
                headed = {int(n) for n in heading.findall(chunk.content)}
                cited = {int(n) for n in source_line.findall(chunk.content)}
                span = set(range(chunk.page_start, chunk.page_end + 1))
                self.assertLessEqual(headed | cited, span)
                if chunk.content.startswith("## "):
                    self.assertEqual(headed, span)
                slide_titles = re.findall(r"^## ((?:Slide|PDF Page) \d+.*)$", chunk.content, re.MULTILINE)
                self.assertLessEqual(set(slide_titles), set(chunk.section_headings))

    def test_lecture_chunks_have_slide_references(self):
        for chunk in self.chunks:
            if chunk.filename.startswith("Week_1_Session") and "Conversion Notes" not in chunk.content:
                with self.subTest(chunk=chunk.chunk_index):
                    self.assertIsNotNone(chunk.page_start)
                    self.assertTrue(chunk.page_label.startswith("Slide"))


if __name__ == "__main__":
    unittest.main()

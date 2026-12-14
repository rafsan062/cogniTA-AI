import tempfile
import unittest
from collections import Counter
from pathlib import Path

from tutor.ingestion import (
    DEFAULT_SOURCES,
    PROJECT_ROOT,
    discover_markdown_files,
    load_documents,
    make_doc_id,
)

SAMPLE_MARKDOWN = (
    "---\ntitle: Sample\n---\n\n"
    "# Week 1\r\n\n"
    "## Page 3\n\n"
    "Loss: $$L(\\theta) = \\frac{1}{n}\\sum_i (y_i - \\hat{y}_i)^2$$\n\n"
    "| Model | Error |\n|---|---|\n| Linear | 0.12 |\n\n"
    "Unicode — café ✓\n"
)


class IngestionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.processed = self.root / "course/processed"
        self.canvas = self.root / "course/raw/canvas"
        self.processed.mkdir(parents=True)
        self.canvas.mkdir(parents=True)

    def tearDown(self):
        self._tmp.cleanup()

    def load(self, sources=None):
        return load_documents(sources or DEFAULT_SOURCES, root=self.root)

    def test_loads_markdown_recursively_from_each_source(self):
        (self.processed / "lecture.md").write_text("# Lecture\n", encoding="utf-8")
        (self.canvas / "week1").mkdir()
        (self.canvas / "week1/ICE1.md").write_text("# ICE1\n", encoding="utf-8")
        (self.canvas / "notes.txt").write_text("not markdown", encoding="utf-8")

        result = self.load()

        by_path = {doc.relative_path: doc for doc in result.documents}
        self.assertEqual(
            set(by_path),
            {"course/processed/lecture.md", "course/raw/canvas/week1/ICE1.md"},
        )
        self.assertEqual(by_path["course/processed/lecture.md"].source_type, "processed_pdf")
        self.assertEqual(by_path["course/raw/canvas/week1/ICE1.md"].source_type, "canvas")
        self.assertEqual(by_path["course/raw/canvas/week1/ICE1.md"].filename, "ICE1.md")
        self.assertEqual(result.warnings, [])

    def test_preserves_markdown_content_exactly(self):
        path = self.processed / "lecture.md"
        path.write_bytes(SAMPLE_MARKDOWN.encode("utf-8"))

        [doc] = self.load().documents

        self.assertEqual(doc.content, SAMPLE_MARKDOWN)
        self.assertIn("\r\n", doc.content)

    def test_doc_id_is_stable_and_based_on_relative_path(self):
        (self.canvas / "ICE2.md").write_text("first", encoding="utf-8")
        first = self.load().documents[0].doc_id
        (self.canvas / "ICE2.md").write_text("edited", encoding="utf-8")
        second = self.load().documents[0].doc_id

        self.assertEqual(first, second)
        self.assertEqual(first, make_doc_id("course/raw/canvas/ICE2.md"))

    def test_skips_empty_files_with_warning(self):
        (self.canvas / "empty.md").write_text("  \n\n", encoding="utf-8")

        result = self.load()

        self.assertEqual(result.documents, [])
        self.assertIn("Skipped empty file: course/raw/canvas/empty.md", result.warnings)

    def test_skips_invalid_utf8_with_warning(self):
        (self.canvas / "bad.md").write_bytes(b"# Title\n\xff\xfe broken")
        (self.canvas / "good.md").write_text("# Good\n", encoding="utf-8")

        result = self.load()

        self.assertEqual([doc.filename for doc in result.documents], ["good.md"])
        self.assertEqual(len(result.warnings), 1)
        self.assertIn("bad.md", result.warnings[0])
        self.assertIn("not valid UTF-8", result.warnings[0])

    def test_strips_utf8_byte_order_mark(self):
        (self.canvas / "bom.md").write_bytes(b"\xef\xbb\xbf# Title\n")

        [doc] = self.load().documents

        self.assertEqual(doc.content, "# Title\n")

    def test_missing_directory_warns_and_continues(self):
        (self.canvas / "ICE1.md").write_text("# ICE1\n", encoding="utf-8")
        sources = {"canvas": Path("course/raw/canvas"), "extra": Path("course/missing")}

        result = self.load(sources)

        self.assertEqual(len(result.documents), 1)
        self.assertEqual(
            result.warnings,
            ["Missing source directory for 'extra': course/missing"],
        )

    def test_overlapping_sources_load_each_file_once(self):
        (self.canvas / "ICE1.md").write_text("# ICE1\n", encoding="utf-8")
        sources = {"canvas": Path("course/raw/canvas"), "all": Path("course")}

        result = self.load(sources)

        self.assertEqual(len(result.documents), 1)
        self.assertEqual(result.documents[0].source_type, "canvas")
        self.assertIn("Skipped duplicate input: course/raw/canvas/ICE1.md", result.warnings)

    def test_identical_content_in_different_files_is_kept_and_reported(self):
        (self.processed / "a.md").write_text("# Same\n", encoding="utf-8")
        (self.canvas / "b.md").write_text("# Same\n", encoding="utf-8")

        result = self.load()

        self.assertEqual(len(result.documents), 2)
        self.assertEqual(
            result.warnings,
            ["course/raw/canvas/b.md has the same content as course/processed/a.md"],
        )


class CourseCorpusTests(unittest.TestCase):
    def test_every_course_markdown_file_is_loaded_exactly_once(self):
        expected = [
            path.resolve().relative_to(PROJECT_ROOT).as_posix()
            for directory in DEFAULT_SOURCES.values()
            for path in discover_markdown_files(PROJECT_ROOT / directory)
        ]

        result = load_documents()
        loaded = [doc.relative_path for doc in result.documents]

        self.assertTrue(expected, "no course Markdown files found")
        self.assertEqual(Counter(loaded), Counter(expected))
        self.assertEqual(len({doc.doc_id for doc in result.documents}), len(loaded))
        self.assertEqual(result.warnings, [])

    def test_course_content_matches_files_on_disk(self):
        for doc in load_documents().documents:
            with self.subTest(doc=doc.relative_path):
                raw = (PROJECT_ROOT / doc.relative_path).read_bytes()
                self.assertEqual(doc.content, raw.decode("utf-8-sig"))


if __name__ == "__main__":
    unittest.main()

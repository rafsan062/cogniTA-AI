"""Indexing and retrieval against the real course chunks (needs Ollama running)."""

import tempfile
import unittest
from pathlib import Path

from tutor.chunking import chunk_documents
from tutor.ingestion import load_documents
from tutor.retrieval import build_index, retrieve


class IndexAndRetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.path = Path(cls._tmp.name)
        cls.chunks = chunk_documents(load_documents().documents)
        cls.collection = build_index(cls.chunks, cls.path)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def sources(self, question):
        return [
            (hit.metadata["filename"], hit.metadata.get("page_start"))
            for hit in retrieve(question, collection=self.collection)
        ]

    def test_every_chunk_is_indexed_with_metadata(self):
        stored = self.collection.get(include=["documents", "metadatas"])
        by_id = dict(zip(stored["ids"], zip(stored["documents"], stored["metadatas"])))

        self.assertEqual(len(stored["ids"]), len(self.chunks))
        self.assertEqual(set(by_id), {chunk.chunk_id for chunk in self.chunks})
        chunk = next(c for c in self.chunks if c.page_label == "Slides 20–21")
        text, metadata = by_id[chunk.chunk_id]
        self.assertEqual(text, chunk.text)
        self.assertEqual(metadata["source_pdf"], chunk.source_pdf)
        self.assertEqual((metadata["page_start"], metadata["page_end"]), (20, 21))

    def test_rebuild_replaces_index_without_duplicates(self):
        rebuilt = build_index(self.chunks[:5], self.path)
        self.assertEqual(rebuilt.count(), 5)

        rebuilt = build_index(self.chunks, self.path)
        self.assertEqual(rebuilt.count(), len(self.chunks))
        type(self).collection = rebuilt

    def test_returns_top_three_with_metadata_and_distances(self):
        hits = retrieve("What is machine learning?", collection=self.collection)

        self.assertEqual(len(hits), 3)
        self.assertEqual([h.distance for h in hits], sorted(h.distance for h in hits))
        for hit in hits:
            self.assertTrue(hit.text)
            self.assertIn("filename", hit.metadata)

    def test_week1_concepts_find_the_right_slides(self):
        session2 = "Week_1_Session_2_Types_Challenges_Testing.md"
        session1 = "Week_1_Session_1_Introduction.md"
        expectations = {
            "What is overfitting and how can I reduce it?": (session2, 20),
            "How is unsupervised learning different from supervised learning?": (session2, 7),
            "What is Tom Mitchell's definition of machine learning?": (session1, 19),
            "What is the difference between batch and online learning?": (session2, 13),
        }
        for question, expected in expectations.items():
            with self.subTest(question=question):
                self.assertIn(expected, self.sources(question))

    def test_syllabus_question_finds_grading_policy(self):
        files = [filename for filename, _ in self.sources("How much are quizzes worth in the final grade?")]
        self.assertIn("CPSC5310_Syllabus.md", files)


if __name__ == "__main__":
    unittest.main()

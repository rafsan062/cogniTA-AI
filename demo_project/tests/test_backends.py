"""Groq and FastEmbed backends. FastEmbed tests download a small ONNX model once."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from tutor.chunking import chunk_documents
from tutor.embeddings import embed_query, embed_texts
from tutor.ingestion import load_documents
from tutor.llm import stream_chat
from tutor.pipeline import max_distance
from tutor.retrieval import chroma_dir, ensure_index, retrieve


class BackendSelectionTests(unittest.TestCase):
    def test_indexes_for_each_model_stay_separate(self):
        with patch.dict(os.environ, {"EMBED_BACKEND": "ollama"}):
            self.assertEqual(chroma_dir().name, "chroma")
        with patch.dict(os.environ, {"EMBED_BACKEND": "fastembed"}):
            self.assertEqual(chroma_dir().name, "chroma-bge")

    def test_ollama_embeddings_keep_gemma_prefixes(self):
        response = MagicMock(embeddings=[[0.1, 0.2]])
        with patch.dict(os.environ, {"EMBED_BACKEND": "ollama"}):
            with patch("ollama.embed", return_value=response) as embed:
                embed_query("overfitting")
                embed_texts(["a chunk"])
        self.assertEqual(embed.call_args_list[0].kwargs["input"], ["task: search result | query: overfitting"])
        self.assertEqual(embed.call_args_list[1].kwargs["input"], ["title: none | text: a chunk"])
        self.assertEqual(embed.call_args.kwargs["model"], "embeddinggemma")

    def test_groq_streams_reply_text_at_low_effort(self):
        reply = MagicMock()
        reply.choices = [MagicMock()]
        reply.choices[0].delta.content = "Think about "
        reasoning = MagicMock()
        reasoning.choices = [MagicMock()]
        reasoning.choices[0].delta.content = None
        done = MagicMock()
        done.choices = []
        client = MagicMock()
        client.chat.completions.create.return_value = iter([reasoning, reply, done])

        env = {"LLM_BACKEND": "groq", "GROQ_API_KEY": "test-key"}
        with patch.dict(os.environ, env):
            with patch("groq.Groq", return_value=client):
                self.assertEqual(list(stream_chat([{"role": "user", "content": "hi"}])), ["Think about "])
        kwargs = client.chat.completions.create.call_args.kwargs
        self.assertEqual(kwargs["model"], "openai/gpt-oss-120b")
        self.assertEqual(kwargs["reasoning_effort"], "low")
        self.assertFalse(kwargs["include_reasoning"])

    def test_groq_requires_an_api_key(self):
        with patch.dict(os.environ, {"LLM_BACKEND": "groq"}):
            os.environ.pop("GROQ_API_KEY", None)
            with self.assertRaises(RuntimeError):
                list(stream_chat([{"role": "user", "content": "hi"}]))

    def test_unknown_backend_names_are_rejected(self):
        with patch.dict(os.environ, {"LLM_BACKEND": "cloud"}):
            with self.assertRaises(RuntimeError):
                list(stream_chat([]))
        with patch.dict(os.environ, {"EMBED_BACKEND": "openai"}):
            with self.assertRaises(RuntimeError):
                embed_query("hi")


class FastEmbedIndexTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._backend = os.environ.get("EMBED_BACKEND")
        os.environ["EMBED_BACKEND"] = "fastembed"
        cls._tmp = tempfile.TemporaryDirectory()
        cls.path = Path(cls._tmp.name)
        cls.chunks = chunk_documents(load_documents().documents)
        cls.collection = ensure_index(cls.path)

    @classmethod
    def tearDownClass(cls):
        if cls._backend is None:
            os.environ.pop("EMBED_BACKEND", None)
        else:
            os.environ["EMBED_BACKEND"] = cls._backend
        cls._tmp.cleanup()

    def test_fresh_directory_indexes_every_chunk(self):
        stored = self.collection.get(include=[])["ids"]
        self.assertEqual(len(stored), len(self.chunks))
        self.assertEqual(set(stored), {chunk.chunk_id for chunk in self.chunks})

    def test_documents_and_queries_share_the_bge_model(self):
        document = embed_texts(["overfitting means memorizing noise"])[0]
        query = embed_query("what is overfitting")
        self.assertEqual(len(document), 384)
        self.assertEqual(len(query), len(document))

    def test_startup_reuses_a_complete_index(self):
        with patch("tutor.retrieval.embed_chunks", side_effect=AssertionError("re-embedded")):
            again = ensure_index(self.path)
        self.assertEqual(again.count(), len(self.chunks))

    def test_overfitting_stays_under_the_distance_cutoff(self):
        hits = retrieve("What is overfitting?", collection=self.collection)
        kept = [hit for hit in hits if hit.distance <= max_distance()]
        self.assertTrue(any(hit.metadata.get("page_start") == 20 for hit in kept))

    def test_unrelated_question_is_above_the_distance_cutoff(self):
        hits = retrieve("Who won the 2022 World Cup?", collection=self.collection)
        self.assertTrue(hits)
        self.assertTrue(all(hit.distance > max_distance() for hit in hits))


if __name__ == "__main__":
    unittest.main()

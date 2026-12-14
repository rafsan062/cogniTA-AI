"""Socratic prompt building and the tutoring loop."""

import unittest
from unittest.mock import patch

from tutor.pipeline import MAX_TURNS, Tutor
from tutor.retrieval import RetrievedChunk
from tutor.socratic import NO_CONTEXT, REMINDER, SYSTEM_PROMPT, build_messages, format_context

SLIDE = RetrievedChunk(
    "c1",
    "Section: Slide 20 — Bad Algorithm: Overfitting\n\nOverfitting: model performs well on training data only.",
    {"filename": "Week_1_Session_2.md", "source_pdf": "Week 1-session 2.pdf", "page_label": "Slide 20"},
    0.4,
)
FAR = RetrievedChunk("c2", "Unrelated slide", {"filename": "Week_1_Session_1.md"}, 0.9)


class PromptTests(unittest.TestCase):
    def test_context_is_numbered_with_source_references(self):
        context = format_context([SLIDE])
        self.assertTrue(context.startswith("[1] Week 1-session 2.pdf, Slide 20\n"))
        self.assertIn("performs well on training data", context)

    def test_missing_context_is_stated(self):
        self.assertEqual(format_context([]), NO_CONTEXT)

    def test_messages_keep_history_and_put_context_in_latest_turn(self):
        history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "What do you know?"}]
        messages = build_messages(history, "What is overfitting?", [SLIDE])

        self.assertEqual(messages[0], {"role": "system", "content": SYSTEM_PROMPT})
        self.assertEqual(messages[1:3], history)
        self.assertEqual(messages[-1]["role"], "user")
        self.assertIn("[1] Week 1-session 2.pdf", messages[-1]["content"])
        self.assertTrue(messages[-1]["content"].endswith(f"Student: What is overfitting?\n\n{REMINDER}"))


@patch("tutor.pipeline.stream_chat", side_effect=lambda messages: iter(["Good ", "question?"]))
@patch("tutor.pipeline.retrieve", return_value=[SLIDE, FAR])
class TutorTests(unittest.TestCase):
    def test_reply_streams_and_is_saved_to_history(self, retrieve, stream_chat):
        tutor = Tutor()
        self.assertEqual(list(tutor.ask("What is overfitting?")), ["Good ", "question?"])
        self.assertEqual(tutor.history[-1], {"role": "assistant", "content": "Good question?"})

    def test_distant_chunks_are_dropped(self, retrieve, stream_chat):
        tutor = Tutor()
        list(tutor.ask("What is overfitting?"))
        self.assertEqual(tutor.sources, [SLIDE])

    def test_follow_up_retrieval_includes_previous_question(self, retrieve, stream_chat):
        tutor = Tutor()
        list(tutor.ask("What is overfitting?"))
        list(tutor.ask("It memorizes the data?"))
        self.assertEqual(retrieve.call_args.args[0], "What is overfitting? It memorizes the data?")
        sent = stream_chat.call_args.args[0]
        self.assertEqual([m["role"] for m in sent], ["system", "user", "assistant", "user"])
        self.assertEqual(sent[1]["content"], "What is overfitting?")

    def test_history_is_capped(self, retrieve, stream_chat):
        tutor = Tutor()
        for i in range(MAX_TURNS + 2):
            list(tutor.ask(f"question {i}"))
        self.assertEqual(len(tutor.history), 2 * MAX_TURNS)
        self.assertEqual(tutor.history[0]["content"], "question 2")


class LiveTutorTest(unittest.TestCase):
    """Runs the real model and index (needs Ollama and scripts/build_index.py)."""

    def test_tutor_asks_a_question_grounded_in_the_course(self):
        tutor = Tutor()
        reply = "".join(tutor.ask("What is overfitting?"))

        self.assertIn("?", reply)
        self.assertTrue(any(hit.metadata.get("page_start") == 20 for hit in tutor.sources))


if __name__ == "__main__":
    unittest.main()

"""Chat with the Socratic tutor in the terminal.

    python scripts/chat.py

LLM_BACKEND and EMBED_BACKEND select Ollama (the default) or Groq + FastEmbed.
The Ollama path needs a built index. Groq needs GROQ_API_KEY.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tutor.pipeline import Tutor  # noqa: E402
from tutor.socratic import source_label  # noqa: E402


def main() -> None:
    tutor = Tutor()
    print("Socratic tutor. Type 'reset' to start over, blank line to quit.")
    while message := input("\nYou: ").strip():
        if message == "reset":
            tutor.history.clear()
            print("(history cleared)")
            continue
        print("Tutor: ", end="", flush=True)
        for piece in tutor.ask(message):
            print(piece, end="", flush=True)
        print()
        for i, hit in enumerate(tutor.sources, start=1):
            print(f"  [{i}] {source_label(hit.metadata)} ({hit.distance:.2f})")
        if not tutor.sources:
            print("  (no matching course material)")


if __name__ == "__main__":
    main()

"""Call Qwen through Ollama, or GPT-OSS through Groq.

LLM_BACKEND=ollama is the default. LLM_BACKEND=groq uses GROQ_API_KEY and
openai/gpt-oss-120b at low reasoning effort. Only reply text is returned.
"""

import os
from collections.abc import Iterator

OLLAMA_MODEL = "qwen3.5:4b"
GROQ_MODEL = "openai/gpt-oss-120b"

# Qwen's recommended sampling for non-thinking mode; num_ctx fits prompt + context + history.
OLLAMA_OPTIONS = {
    "temperature": 0.7,
    "top_p": 0.8,
    "top_k": 20,
    "presence_penalty": 1.5,
    "num_ctx": 8192,
    "num_predict": 512,
}


def llm_backend() -> str:
    return os.environ.get("LLM_BACKEND", "ollama")


def model_name() -> str:
    if llm_backend() == "groq":
        return os.environ.get("GROQ_MODEL", GROQ_MODEL)
    return OLLAMA_MODEL


def stream_chat(messages: list[dict]) -> Iterator[str]:
    backend = llm_backend()
    if backend == "groq":
        yield from _stream_groq(messages)
    elif backend == "ollama":
        yield from _stream_ollama(messages)
    else:
        raise RuntimeError(f"Unknown LLM_BACKEND {backend!r}. Use 'ollama' or 'groq'.")


def _stream_ollama(messages: list[dict]) -> Iterator[str]:
    from ollama import chat

    for part in chat(model=OLLAMA_MODEL, messages=messages, think=False, stream=True, options=OLLAMA_OPTIONS):
        if part.message.content:
            yield part.message.content


def _stream_groq(messages: list[dict]) -> Iterator[str]:
    from groq import Groq

    if not os.environ.get("GROQ_API_KEY"):
        raise RuntimeError("GROQ_API_KEY is not set.")
    stream = Groq().chat.completions.create(
        model=model_name(),
        messages=messages,
        stream=True,
        temperature=0.7,
        top_p=0.95,
        max_completion_tokens=1024,
        reasoning_effort="low",
        include_reasoning=False,
    )
    for part in stream:
        if not part.choices:
            continue
        text = part.choices[0].delta.content
        if text:
            yield text

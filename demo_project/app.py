"""Streamlit chat UI for the Socratic tutor.

Local defaults are Ollama. For Streamlit Community Cloud set secrets:

    LLM_BACKEND = "groq"
    EMBED_BACKEND = "fastembed"
    GROQ_API_KEY = "..."
    GROQ_MODEL = "openai/gpt-oss-120b"

Point Cloud at this file (demo_project/app.py). The index is built on first
startup from the files in course/, so no local database has to be uploaded.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def _load_dotenv() -> None:
    for path in (ROOT / ".env", ROOT.parent / ".env"):
        if not path.is_file():
            continue
        for line in path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))
        return


_load_dotenv()

import streamlit as st

st.set_page_config(page_title="CPSC 5310 Tutor", page_icon=":mortar_board:")

try:
    for key, value in st.secrets.items():
        os.environ.setdefault(key, str(value))
except Exception:
    pass

from tutor.embeddings import embed_model_name
from tutor.llm import llm_backend, model_name
from tutor.pipeline import Tutor
from tutor.retrieval import ensure_index
from tutor.socratic import source_label


@st.cache_resource(show_spinner="Loading the course index…")
def course_index():
    return ensure_index()


def show_sources(sources: list[str] | None) -> None:
    if sources is None:
        return
    if not sources:
        st.caption("No matching course material.")
        return
    with st.expander("Sources"):
        for number, label in enumerate(sources, start=1):
            st.write(f"[{number}] {label}")


try:
    index = course_index()
except Exception as exc:
    st.error(f"Could not load the course index: {exc}")
    st.stop()

if "messages" not in st.session_state:
    st.session_state.messages = []
    st.session_state.tutor = Tutor(collection=index)

with st.sidebar:
    st.header("CPSC 5310")
    st.caption(f"Tutor: {model_name()} ({llm_backend()})")
    st.caption(f"Embeddings: {embed_model_name()}")
    if st.button("New Chat", use_container_width=True):
        st.session_state.messages = []
        st.session_state.tutor = Tutor(collection=index)
        st.rerun()

st.title("Socratic tutor")
st.caption("Ask about the course. I'll help you reason through it, using the class materials.")

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant":
            show_sources(message["sources"])

if prompt := st.chat_input("Ask about the course"):
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)
    sources = None
    with st.chat_message("assistant"):
        try:
            reply = st.write_stream(st.session_state.tutor.ask(prompt))
            sources = [source_label(hit.metadata) for hit in st.session_state.tutor.sources]
            show_sources(sources)
        except Exception as exc:
            reply = f"The tutor could not reply: {exc}"
            st.error(reply)
    st.session_state.messages.append({"role": "assistant", "content": reply, "sources": sources})

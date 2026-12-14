# Preliminary design archive

These four documents were moved here unchanged on 14 December 2026 from `docs/design-docs/`. Their text matches the versions previously tracked in Git. The only uncommitted change at the time of the move was the executable bit (`100644` in the index, `100755` in the working tree), and that bit was kept.

They are early proposals for a Seattle University machine-learning teaching assistant. They are not the V1 baseline. Current architecture and decision status are in `docs/design-docs/`.

| File | What it proposed |
| --- | --- |
| `prelim_design_doc.md` | Local multimodal RAG: LlamaIndex, Llama 3.1 8B via Ollama, ChromaDB, `BAAI/bge-small-en-v1.5`, Docling plus a local vision model, and a four-phase build |
| `architecture.md` | A shorter RAG sketch: LangChain or LlamaIndex, OpenAI or Ollama, Pinecone, Weaviate, or ChromaDB, and a React or chat-bot front end |
| `phases.md` | Data, RAG, pedagogy, then an anonymized question dashboard |
| `design_notes.md` | Lecture audio as a future knowledge source, and jailbreak resistance for the Socratic prompt |

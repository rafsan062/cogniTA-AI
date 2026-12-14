This report outlines the technical architecture, pedagogical philosophy, and implementation roadmap for the **SeattleU Socratic ML Assistant**. 

The project aims to provide a high-fidelity, privacy-preserving, and cost-effective AI Teaching Assistant for the Machine Learning course, utilizing state-of-the-art open-source models and local hardware.

---

# Project Report: Multimodal Socratic AI Teaching Assistant
**Prepared for:** Seattle University CS Department  
**System Type:** Local-First Multimodal RAG (Retrieval-Augmented Generation)

---

## 1. Executive Summary
The objective is to move beyond standard "Q&A" chatbots. This system will interpret complex Machine Learning course materials—including mathematical formulas, tables, and technical plots—and interact with students using the **Socratic Method**. By leveraging the M3 MacBook Air’s unified memory and SeattleU’s Linux infrastructure, the project achieves a zero-cost, private, and high-performance educational tool.

---

## 2. System Architecture (The "Nervous System")
The pipeline is built on **LlamaIndex**, chosen for its superior data-handling capabilities compared to other frameworks.

*   **LLM (The Brain):** **Llama 3.1 (8B)** via **Ollama**. Chosen for its 128k context window and high steerability for Socratic instruction-following.
*   **Orchestration:** **LlamaIndex**. Manages the flow between data ingestion, the vector database, and the user interface.
*   **Vector Database:** **ChromaDB**. A local, open-source store that keeps all course "knowledge" in a mathematical vector space.
*   **Embedding Model:** **BAAI/bge-small-en-v1.5**. A lightweight HuggingFace model that runs locally to convert text into searchable vectors.

---

## 3. Multimodal Data Ingestion Pipeline (The "Eyes")
Machine Learning materials are visually dense. Standard text extraction is insufficient. This pipeline uses a **Multimodal Hybrid Approach**:

1.  **Layout Analysis (Docling):** We utilize IBM’s **Docling** to parse PDFs. It identifies the "geometry" of the page, separating text from tables and images.
2.  **Vision-to-Text Loop:** When an image (plot/chart) is detected, the system crops it and sends it to a **Local Vision Model (Llama 3.2-Vision or Moondream)**. 
    *   *Task:* The vision model generates a technical description of the plot (e.g., "A graph of Bias-Variance tradeoff showing the optimal model complexity point").
3.  **Metadata Enrichment:** These AI-generated descriptions are attached to the text chunks as metadata. This allows the student to search for visual concepts (e.g., "Find the slide about the elbow method in K-Means") via text.
4.  **Persistence:** To save battery and compute on the M3 Mac, the "Parsing" happens once. The results are stored in a persistent `/storage` folder.

---

## 4. Socratic Logic & Pedagogy (The "Teacher")
Unlike ChatGPT, which provides answers, this system uses **System Prompt Engineering** to enforce the "CS50 Duck" philosophy:

*   **Constraint 1:** Never provide direct Python code or final numerical answers.
*   **Constraint 2:** If a student is stuck, respond with a hint or a diagnostic question (e.g., *"Before we look at the weights, what does the shape of your input matrix tell you about the first layer?"*).
*   **Constraint 3:** Use the retrieved course context to anchor the conversation in the professor's specific lecture style.

---

## 5. Hardware & Resource Strategy (The "Engine")
The project optimizes various platforms to ensure zero out-of-pocket costs:

*   **Development Platform (M3 MacBook Air):** Primary coding environment using **Antigravity**. The M3’s GPU handles the Llama 3.1 and Vision models via Ollama.
*   **Heavy Processing (Google Colab Pro):** If indexing thousands of pages, Colab’s A100 GPUs will be used to generate embeddings and vision-descriptions in bulk, then exported back to the Mac.
*   **Cloud Presence (Azure Education Hub):** The $100 credit will be used to host the **FastAPI backend** or a **ChromaDB instance** to allow multiple students to access the bot simultaneously.
*   **Production Hosting (SeattleU Linux Servers):** The final "always-on" version of the bot will live here, allowing the professor to monitor student interactions and common points of confusion.

---

## 6. Implementation Phases

### Phase 1: Prototype Ingestion
- [ ] Set up Ollama with Llama 3.1 and Llama 3.2-Vision.
- [ ] Implement Docling to extract text and images from "Lecture 1" PDF.
- [ ] Successfully generate text descriptions of ML plots using the vision model.

### Phase 2: RAG & Retrieval
- [ ] Create the ChromaDB index.
- [ ] Implement a query engine that retrieves both text and image-descriptions.

### Phase 3: Socratic Refinement
- [ ] Fine-tune the "System Prompt" to act as a SeattleU TA.
- [ ] Test the bot's ability to refuse to give answers.

### Phase 4: Deployment
- [ ] Transition the Python backend to the SeattleU Linux server.
- [ ] Build a simple web frontend for student login and interaction.

---

## 7. Research Potential (Master's Level Depth)
This pipeline offers several areas for academic evaluation:
1.  **Vision Model Comparison:** Comparing the accuracy of `Moondream` vs. `Llama 3.2 Vision` in describing ML-specific graphs.
2.  **Retrieval Accuracy:** Testing if Markdown-formatted tables lead to better student answers than raw text.
3.  **Instruction Following:** Measuring how often the model "breaks character" and gives an answer instead of a hint.

---
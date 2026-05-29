
### 1. RAG (Retrieval-Augmented Generation)
*   **Course Knowledge Base:** Collect all course materials (PDFs of slides, lecture transcripts, assignments, and even past forum posts from Canvas).
*   **Vector Database:** Convert the documents into "embeddings" (mathematical representations of meaning) using an embedding model (like OpenAI’s `text-embedding-3-small` or open-source ones like `HuggingFace`). These are stored in a database like **Pinecone, Weaviate, or ChromaDB**.
*   **Retrieval Loop:** When the query is like, *"How do I implement a Random Forest?"*, the system would searche the vector database for the most relevant chunks of your ML course slides.
*   **The Prompt:** The system sends a prompt to the LLM  that says: *"You are a teaching assistant for the SeattleU ML course. Based on these specific lecture notes [Retrieved Context], answer the student's question. Do not give the direct answer; guide them."*

### 2. Pedagogical Guardrails
*   **Socratic Method:** The chatbot is instructed via a "System Prompt" to never give the code or the final answer. Instead, it asks: *"What do you think that error message is telling you?"* or *"How would you describe the logic of your loop in plain English?"*
*   **Contextual Awareness:** It knows where the student is in the course. It won't use advanced concepts (like Neural Networks) to explain a basic linear regression problem if the student hasn't reached that module yet.
*   **Multi-Platform Access:** The chatbot cannot live inside the IDE (like VS Code) as an extension. We can try to include it in Jupyter Notebook or Google Colab as an extension but can  always be accessed on the course website, so help is always 24/7.

### 3. Using Prompts for Grading (Process-Based Assessment)
From **Result-Based Grading** (is the answer right?) to **Process-Based Grading** (did they think through it correctly?).
*   **Transcript Analysis:** Professors can use an LLM to analyze the *logs* of a student's conversation with the chatbot. The LLM can "grade" whether the student was asking high-quality questions or just "fishing" for answers.
*   **Feedback Loops:** A dashboard for the professor to see what students are struggling with in real-time. If 20 students ask the chatbot about "gradient descent" on Tuesday, the professor knows they need to re-explain it on Thursday.

### 4. The Tech Stack
*   **Backend:** Python (FastAPI or Flask) is the industry standard for LLM apps.
*   **Orchestration:** **LangChain** or **LlamaIndex**. These are libraries that "glue" the LLM, the database, and your logic together.
*   **LLM API:** OpenAI (GPT-4o) is the easiest to start with, but you could explore **Ollama** if you want to run a model (like Llama 3) locally on SeattleU servers for privacy.
*   **Vector DB:** **ChromaDB** (open source/local) or **Pinecone** (cloud).
*   **Frontend:** A simple React web app or even a Discord/Slack bot for the students.
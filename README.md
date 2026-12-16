# 📚 Bookophilic

### AI-Powered Personal Reading & Knowledge Management Platform

Bookophilic is an intelligent reading companion designed for readers, students, researchers, and lifelong learners who want to transform books from static content into searchable, memorable knowledge.

Rather than simply storing books in a digital library, Bookophilic helps users interact with their reading material through Artificial Intelligence, semantic search, automated flashcards, personalized recommendations, and scientifically backed memory retention techniques.

The platform combines modern web technologies with AI and Natural Language Processing (NLP) to create a personalized learning ecosystem where every book becomes a source of active knowledge rather than passive information.

---

## ✨ What Problem Does Bookophilic Solve?

Most readers face a common challenge:

* We read books but forget most of what we learn.
* Important ideas become difficult to find later.
* Notes remain scattered across multiple platforms.
* Revising key concepts becomes time-consuming.
* Discovering relevant books often relies on generic recommendations.

Bookophilic addresses these challenges by providing an AI-assisted environment that helps users organize, retrieve, revise, and expand knowledge from their personal library.

---

# 🚀 Core Features

## 📖 Ask My Library

Bookophilic allows users to upload their own reading materials and ask questions in natural language.

Instead of manually searching through hundreds of pages, users can simply ask questions and receive context-aware answers generated from their own collection.

The system processes uploaded documents, converts them into semantic embeddings, stores them locally, and retrieves the most relevant information before generating a response.

This creates a personalized Retrieval-Augmented Generation (RAG) experience where answers are grounded in the user's own library rather than generic internet knowledge.

---

## 🧠 Spaced Repetition Study Room

Learning is only valuable when information is retained.

Bookophilic includes a memory optimization system based on the SM-2 Spaced Repetition Algorithm, a proven technique used in modern learning platforms.

The system intelligently schedules future review sessions according to:

* Recall quality
* Previous performance
* Repetition count
* Memory strength

By reviewing information at scientifically optimized intervals, users can retain knowledge more effectively while spending less time revising.

---

## 🃏 AI Flashcard Generator

Readers often struggle to convert notes into effective revision material.

Bookophilic automates this process by transforming notes, summaries, and reading content into question-answer flashcards.

The flashcards are generated using local language models and natural language understanding techniques, allowing users to quickly create study material without manual effort.

This feature is particularly useful for students, competitive exam preparation, technical learning, and interview revision.

---

## 🎯 AI Book Matchmaker

Finding the next great book can be difficult.

Bookophilic analyzes reading preferences, genres, and content similarity to recommend books that align with a user's interests.

Recommendations are generated using a combination of:

* Genre similarity
* Semantic content embeddings
* Similarity scoring
* Duplicate filtering

The result is a recommendation engine that understands what users enjoy reading rather than relying solely on popularity metrics.

---

## 🏛️ Philosophical Mentors

Bookophilic introduces an interactive mentorship experience inspired by influential historical thinkers.

Users can engage in reflective conversations, receive philosophical insights, and explore timeless ideas through AI-powered interactions.

The platform currently includes a Stoic mentorship experience inspired by Marcus Aurelius, enabling users to learn through guided dialogue rather than passive reading.

Additional voice interaction capabilities provide a more immersive and engaging experience.

---

## 📚 Smart Knowledge Organization

Books, notes, and learning resources are automatically categorized into meaningful collections.

Rather than displaying content as a simple list, Bookophilic organizes information into structured shelves that help users navigate their personal knowledge base efficiently.

This creates a cleaner and more intuitive reading experience while reducing information overload.

---

## 🏷️ Theme & Keyword Intelligence

Bookophilic automatically identifies key themes and concepts from reading material.

Using NLP techniques, the platform extracts meaningful keywords and topics that help users understand the central ideas contained within their books and notes.

This feature improves discoverability and makes navigating large collections significantly easier.

---

# 🏗️ System Architecture

The platform follows a modern AI-powered full-stack architecture with both **Classic RAG** and an **Agentic RAG** layer orchestrated via LangGraph.

```mermaid
flowchart TD
    UI[React Frontend - RagWorkspace] --> API[FastAPI Backend /api/ai/agentic-rag]
    API --> INGEST[URL Ingest Guard - SSRF Safe]
    INGEST --> SUP[LangGraph Supervisor - Intent Classifier]
    SUP -->|library_rag| LIB[Library Search - Books, PDFs, Notes, Flashcards]
    LIB --> GRADE{Relevance Grader >= Threshold}
    GRADE -->|weak & retries left| REWRITE[Query Rewriter]
    REWRITE --> LIB
    GRADE -->|relevant| VERIFY[Synthesize & Verify Claims]
    GRADE -->|exhausted retries| FALLBACK[Web Search Fallback - Tavily / DuckDuckGo]
    FALLBACK --> VERIFY
    SUP -->|web_rag| WEBRAG[Web RAG Search - User Web Chunks]
    WEBRAG -->|relevant| VERIFY
    WEBRAG -->|empty| FALLBACK
    SUP -->|web_search| FALLBACK
    SUP -->|flashcards| FC[FlashcardService & SM-2]
    SUP -->|study_review| SM2[SM-2 Due & Weak Topics]
    SUP -->|recommend_books| REC[RecommendationService]
    SUP -->|mentor| MEN[InsightAgent / Mentor]
    SUP -->|general| GEN[Gemini Failover LLM]
    VERIFY --> API
```

---

## ⚙️ Setup & Environment Variables

1. **Backend dependencies** (Python 3.10+):
   ```bash
   pip install -r backend/requirements.txt
   ```
2. **Frontend dependencies**:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
3. **Environment variables** (see `.env.example` for all variable names):
   - Database & Auth: `DATABASE_URL`, `JWT_SECRET`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`
   - Gemini & Agentic RAG: `GEMINI_API_KEY`, `GEMINI_MODELS` (comma-separated failover order, e.g. `gemini-2.5-flash,gemini-2.5-flash-lite`), `EMBEDDING_PROVIDER` (`sentence_transformers` or `ollama`), `AGENT_MAX_RETRIES`, `RELEVANCE_THRESHOLD`
   - Optional Web Search & Local LLM Fallback: `TAVILY_API_KEY` (uses DuckDuckGo automatically when unset), `OLLAMA_BASE_URL`, `OLLAMA_MODEL`
   - Optional SMTP: `SMTP_SERVER`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM`
4. **One-time Vector Reindex** (recommended when switching from legacy 128-dim mock embeddings to 384-dim `all-MiniLM-L6-v2`):
   ```bash
   python ai-services/agentic_rag/reindex.py
   ```
   This automatically creates a timestamped backup of `dataset/embeddings/vectors.json` before rebuilding embeddings with model and dimension metadata.

---

## Deploying the backend on Render

If you configure your Render Web Service manually (matching `render.yaml`), use these service settings:
- **Root Directory**: `backend`
- **Python Version**: `3.11.8` (read automatically from `backend/.python-version`)
- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path**: `/api/health`

Set these environment variable **names** in the Render Dashboard (**Environment** tab):
- Required in production:
  - `ENVIRONMENT` = `production`
  - `JWT_SECRET` = strong random secret (see generation command below; the app refuses to start in production without it)
  - `DATABASE_URL` = hosted PostgreSQL or MySQL connection URL (if omitted, the backend starts in ephemeral local SQLite mode and reports `"db_persistent": false` on `/api/health`)
  - `ALLOWED_ORIGINS` = comma-separated allowed frontend origins (e.g. `https://bookophilic.vercel.app`)
- Recommended for AI & Agentic RAG features:
  - `GEMINI_API_KEY`
  - `GEMINI_MODELS` (e.g. `gemini-2.5-flash,gemini-2.5-flash-lite`)
  - `EMBEDDING_PROVIDER` (`gemini` on free/lightweight Render instances without PyTorch; `sentence_transformers` locally)
  - `GEMINI_EMBEDDING_MODEL` (e.g. `gemini-embedding-001`)
  - `AGENT_MAX_RETRIES` (default `2`)
  - `RELEVANCE_THRESHOLD` (default `0.35`)
- Optional:
  - `TAVILY_API_KEY` (DuckDuckGo is used automatically when omitted)
  - `OLLAMA_BASE_URL` (leave unset in cloud deployments)

**Generate a strong `JWT_SECRET`:**
```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

**Create a free PostgreSQL `DATABASE_URL` on Render:**
1. In the Render Dashboard, click **New + -> PostgreSQL**, select the **Free** plan, and create the database.
2. Open the database's **Info** / **Connect** page and copy its **Internal Database URL** (if hosted in the same Render region) or **External Database URL**.
3. Paste that connection string into your Web Service's `DATABASE_URL` environment variable (`postgres://` URLs are automatically normalized to `postgresql://` with `sslmode=require` for hosted databases).

---

## 🔌 Agentic RAG & Web RAG API Endpoints

All new endpoints require JWT authentication (`Authorization: Bearer <token>`) and isolate every vector, document, and tool call to `current_user.id`. Existing endpoints (including `POST /api/ai/rag`) remain unchanged.

| Method | Endpoint | Description |
| --- | --- | --- |
| `POST` | `/api/ai/agentic-rag` | Run LangGraph Supervisor (`query`, optional `chat_history`, `book_id`, `mentor`, `url`). Returns `answer`, `route`, `sources`, `trace`, `used_fallback`, `provider_used`. |
| `POST` | `/api/ai/web-rag/ingest` | Validate (with SSRF protection), fetch, chunk, embed, and index a public `http`/`https` URL for the current user. |
| `GET` | `/api/ai/web-rag/sources` | List all indexed Web RAG sources for the current user (including chunk counts and active status). |
| `DELETE` | `/api/ai/web-rag/sources/{doc_id}` | Remove an indexed Web RAG source for the current user. |

---

## 📊 Evaluation Results (Classic RAG vs. Agentic RAG)

Evaluated across 27 reading-domain questions (`tests/eval/eval_dataset.json`: 11 in-library, 8 multi-book comparisons, 8 out-of-library) using `tests/eval/run_eval.py` in offline fixture mode (384-dim `all-MiniLM-L6-v2` embeddings + mocked LLM/web fixtures; full breakdown in [docs/eval_results.md](docs/eval_results.md)):

| Metric | Classic RAG | Agentic RAG |
| --- | ---: | ---: |
| Correct / Expected Answer (27 total) | 0/27 (0%) | 23/27 (85%) |
| Groundedness (27 total) | 13/27 (48%) | 26/27 (96%) |
| Correct "Not Found" Abstention (8 out-of-library) | 0/8 (0%) | 8/8 (100%) |

To run tests and evaluation:
```bash
pytest -v
python tests/eval/run_eval.py          # offline fixture mode (0 API quota)
python tests/eval/run_eval.py --live   # optional live Gemini API run
```

---

## ⚠️ Known Limitations

- **JSON Vector Store (`SimpleVectorStore`):** Default vector storage uses `dataset/embeddings/vectors.json` behind the `VectorStore` interface (`ai-services/agentic_rag/vector_store.py`). This works well for personal libraries, though large multi-thousand-chunk collections should swap in Chroma, FAISS, or Pinecone via the `VectorStore` interface.
- **Windows Application Control Fallback for Embeddings:** If OS DLL policies (e.g., `WinError 4551`) block PyTorch/SciPy DLLs from loading `sentence-transformers`, `EmbeddingService` automatically falls back to a pure-NumPy + `safetensors` + `tokenizers` BERT encoder using the cached `all-MiniLM-L6-v2` weights.
- **Offline Evaluation Fixtures:** The metrics in `docs/eval_results.md` reflect offline fixture mode (deterministic LLM/web mocks with real 384-dim embeddings); run `python tests/eval/run_eval.py --live` with a valid `GEMINI_API_KEY` to benchmark live Gemini responses.
- **Frontend Build Prerequisites:** `frontend/node_modules` is not committed to the repository; run `npm install` inside `frontend/` before running `npm run build` or `npm run dev`.

---

# 🤖 Artificial Intelligence Components

Bookophilic is built around several modern AI concepts.

### Retrieval-Augmented Generation (RAG)

Provides context-aware question answering from user-uploaded documents.

### Semantic Search

Finds information based on meaning rather than exact keyword matches.

### Vector Embeddings

Transforms text into numerical representations that capture semantic relationships.

### Recommendation Systems

Identifies books similar to user interests and reading history.

### Natural Language Processing

Enables keyword extraction, flashcard generation, summarization, and intelligent content analysis.

### Memory Optimization

Implements spaced repetition techniques to maximize long-term retention.

---

# 🛠️ Technology Stack

### Frontend

* React (Vite)
* JavaScript
* Tailwind CSS
* CSS
* Lucide Icons

### Backend

* Python 3
* FastAPI

### Database

* SQLite

### AI & Machine Learning

* Ollama
* Sentence Transformers

### Security

* JWT Authentication
* Protected Routes
* Token-Based Access Control

---

# 🎓 Skills Demonstrated

This project showcases practical experience in:

* Full Stack Development
* AI Engineering
* Generative AI
* Retrieval-Augmented Generation (RAG)
* Natural Language Processing
* Recommendation Systems
* FastAPI Development
* React Development
* Database Design
* Authentication & Authorization
* Semantic Search
* Vector Databases & Embeddings
* Local LLM Deployment

---

# 🔮 Future Roadmap

Planned enhancements include:

* Multi-user collaboration
* Cloud-based vector databases
* Reading analytics dashboard
* AI-generated chapter summaries
* Mobile application support
* Personalized learning roadmaps
* Multi-language support
* Advanced recommendation algorithms

---

# 💡 Vision

Bookophilic was built around a simple belief:

**Books should not merely be collected—they should be understood, remembered, and applied.**

By combining modern AI systems with effective learning methodologies, Bookophilic transforms reading from a passive activity into an active knowledge-building experience.

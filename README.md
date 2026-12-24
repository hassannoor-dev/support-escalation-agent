<div align="center">

# Support & Escalation Agent

**Production-grade agentic backend for automated customer support, hybrid RAG, and human-in-the-loop ticket escalation.**

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![LangGraph](https://img.shields.io/badge/LangGraph-State_Machine-1C3C3C?style=for-the-badge)](https://langchain-ai.github.io/langgraph/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16_+_pgvector-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)](https://github.com/pgvector/pgvector)
[![Redis](https://img.shields.io/badge/Redis-7-DC382D?style=for-the-badge&logo=redis&logoColor=white)](https://redis.io/)
[![Gemini](https://img.shields.io/badge/Google_Gemini-API-8E75B2?style=for-the-badge&logo=google&logoColor=white)](https://ai.google.dev/)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![GitHub Actions](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?style=for-the-badge&logo=githubactions&logoColor=white)](https://github.com/features/actions)
[![Live Demo](https://img.shields.io/badge/Live_API-Swagger_Docs-success?style=for-the-badge&logo=render&logoColor=white)](https://support-escalation-agent.onrender.com/docs#/)

**[🚀 Live API Docs (Swagger UI)](https://support-escalation-agent.onrender.com/docs#/) · [🩺 Health Check](https://support-escalation-agent.onrender.com/health)**

</div>

---

## What This Project Solves

Most AI support demos are thin LLM wrappers that hallucinate policies, burn API credits on repeated questions, and execute risky actions without guardrails.

**Support & Escalation Agent** is architected to solve those production failures:
- **Zero Hallucinated Refunds or Actions:** High-risk intents (refunds, chargebacks, account compromises, legal threats) are deterministically routed to a **human-in-the-loop pause state** (`pending_human_approval`) before any resolution is finalized.
- **Lower Latency & Token Costs:** Frequent support queries are intercepted by a **Redis cache**, returning cached RAG answers in sub-millisecond time without re-querying PostgreSQL or calling the Gemini API.
- **Unified Data & Vector Stack:** Policy embeddings (`pgvector` cosine similarity) and transactional ticket audit logs live inside a single **PostgreSQL 16** database—eliminating extra vector database infrastructure and sync drift.
- **Auditable, Stateless Execution:** Every request flows through a typed **LangGraph state machine** behind a stateless **FastAPI** layer, persisting final state and cited sources to PostgreSQL.

---

## Architecture

```text
                                 ┌─────────────────────────┐
                                 │     Client / Swagger    │
                                 └────────────┬────────────┘
                                              │ HTTP / JSON
                                              ▼
                                 ┌─────────────────────────┐
                                 │       FastAPI API       │
                                 │  /tickets  /ingest      │
                                 │  /approve  /health      │
                                 └────────────┬────────────┘
                                              │
                                              ▼
                         ┌─────────────────────────────────────────┐
                         │         LangGraph State Machine         │
                         │                                         │
                         │            [classify_node]              │
                         │           /               \             │
                         │    FAQ / General      High-Risk         │
                         │         /                   \           │
                         │        ▼                     ▼          │
                         │   [rag_node]          [escalate_node]   │
                         │   (Cache -> RAG       (Pause for Human  │
                         │    -> Gemini)          Approval)        │
                         │         \                   /           │
                         │          ▼                 ▼            │
                         │            [persist_node]               │
                         └──────────┬─────────────────┬────────────┘
                                    │                 │
                         ┌──────────▼──────┐   ┌──────▼────────────┐
                         │     Redis 7     │   │  PostgreSQL 16    │
                         │  Response Cache │   │   + pgvector      │
                         │  (TTL-backed)   │   │  (kb_documents &  │
                         └─────────────────┘   │   tickets audit)  │
                                               └─────────▲─────────┘
                                                         │
                                               ┌─────────┴─────────┐
                                               │   Google Gemini   │
                                               │  Embeddings + LLM │
                                               └───────────────────┘
```

---

## Project Structure

```text
support-escalation-agent/
├── .github/workflows/ci.yml   # Automated CI: deps, compile check, Docker build
├── app/
│   ├── agent.py               # LangGraph workflow, Redis cache, Gemini generation
│   ├── config.py              # Pydantic environment configuration
│   ├── db.py                  # PostgreSQL + pgvector indexing, search, ticket store
│   └── main.py                # FastAPI routes & lifespan DB initialization
├── docker-compose.yml         # Local Postgres (pgvector) + Redis stack
├── Dockerfile                 # Production container image
├── requirements.txt           # Python dependencies
└── .env                       # Local environment variables (gitignored)
```

---

## Core Engineering Highlights

- **Typed State Machine Routing (`app/agent.py`):** Explicit `TicketState` schema with conditional branching between automated RAG resolution and human escalation.
- **Semantic Vector Search (`app/db.py`):** Uses `pgvector` cosine distance (`<=>`) over `gemini-embedding-001` (3072-dim) embeddings stored directly in PostgreSQL.
- **SQL-Injection-Safe DDL:** Dynamic schema initialization uses `psycopg.sql.SQL` and `sql.Literal` via FastAPI lifespan hooks.
- **Cache-Aside Pattern:** Redis stores serialized RAG responses and source citations with configurable TTL (`CACHE_TTL_SECONDS`).
- **Validated Configuration (`app/config.py`):** Strict startup environment validation powered by `pydantic-settings`.
- **Containerized Infrastructure & CI:** Local `docker-compose.yml` for PostgreSQL (`pgvector/pgvector:pg16`) and Redis (`redis:7-alpine`), production `Dockerfile`, and GitHub Actions workflow (`.github/workflows/ci.yml`) for dependency installation, syntax verification, and Docker image builds.

---

## API Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/health` | Verifies API, PostgreSQL, `pgvector` extension, and Redis connectivity. |
| `POST` | `/documents/ingest` | Embeds a policy document with Gemini and indexes it into `pgvector`. |
| `POST` | `/tickets` | Runs a ticket through classification, cache/RAG or escalation, and persistence. |
| `GET` | `/tickets/{ticket_id}` | Fetches persisted ticket state, status, response, and cited sources. |
| `POST` | `/tickets/{ticket_id}/approve` | Human-in-the-loop endpoint to approve or reject a paused escalation ticket. |

---

## Local Setup

### Prerequisites
- Python 3.12+
- Docker Desktop (with Compose)
- Google Gemini API Key

### 1. Clone & Install Dependencies
```bash
git clone [https://github.com/](https://github.com/)<your-username>/support-escalation-agent.git
cd support-escalation-agent

python -m venv .venv
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment
Create a `.env` file in the project root:
```env
DATABASE_URL=postgresql://postgres:password@localhost:5432/support_agent
REDIS_URL=redis://localhost:6379/0
GEMINI_API_KEY=your_gemini_api_key_here
GEMINI_CHAT_MODEL=gemini-3.8-flash
GEMINI_EMBED_MODEL=gemini-embedding-001
EMBEDDING_DIM=3072
CACHE_TTL_SECONDS=3600
```

### 3. Start PostgreSQL (`pgvector`) & Redis
```bash
docker compose up -d
docker ps
```

### 4. Run the API
```bash
uvicorn app.main:app --reload
```
Open interactive Swagger docs at `http://127.0.0.1:8000/docs`.

---

## Quick Verification

1. **Ingest a policy document** via `POST /documents/ingest`:
   ```json
   {
     "title": "Password Reset Policy",
     "content": "Users can reset their password via Settings -> Security -> Reset Password. Links expire in 15 minutes."
   }
   ```
2. **Submit an FAQ ticket** via `POST /tickets` twice and observe `cache_hit` flip from `false` to `true`:
   ```json
   {
     "ticket_id": "T-101",
     "message": "How do I reset my password?"
   }
   ```
3. **Trigger human escalation** via `POST /tickets`:
   ```json
   {
     "ticket_id": "T-102",
     "message": "I want a full refund right now"
   }
   ```
4. **Resolve the escalation** via `POST /tickets/T-102/approve`:
   ```json
   {
     "approved": true,
     "note": "Verified order #442 and issued refund."
   }
   ```
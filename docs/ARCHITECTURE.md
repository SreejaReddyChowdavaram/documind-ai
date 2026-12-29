# Architecture

DocuMind AI is a modular monolith composed of a React single-page application, a FastAPI backend API, a Celery background worker sharing the same service layer, PostgreSQL 17 with `pgvector` and full-text search, Redis, and local or S3-compatible file storage.

## 1. High-Level System Architecture

```mermaid
flowchart LR
  User["User / Browser"] --> Web["nginx (Docker) / Vite<br/>React 19 SPA"]
  MCP["MCP-Compatible Client"] -->|Bearer dm_ token| Web
  Web --> API["FastAPI Backend<br/>(app/api + app/services)"]
  API --> PG[("PostgreSQL 17<br/>pgvector HNSW + GIN FTS")]
  API --> Redis[("Redis 7<br/>Broker + Rate Limits")]
  API --> Store[("File Storage<br/>Local Disk or S3")]
  Redis --> Worker["Celery Worker<br/>(app/worker/tasks.py)"]
  Worker --> PG
  Worker --> Store
  Worker --> Iso["Isolated Subprocess<br/>(PyMuPDF / Office / RapidOCR)"]
  API --> AI["AIGateway<br/>(Quotas, Leases, Usage)"]
  Worker --> AI
  AI --> LLM["LLM Providers<br/>Ollama | Anthropic | OpenAI-compatible"]
  AI --> Emb["Embedding Providers<br/>Ollama bge-m3 | OpenAI-compatible"]
```

## 2. Backend Layering

| Module | Responsibility |
|---|---|
| `backend/app/api/` | HTTP routing, Pydantic validation, auth dependencies, SSE streaming (`auth`, `users`, `documents`, `collections`, `chat`, `generated`, `insights`) |
| `backend/app/services/` | Core domain logic: extraction, isolation, chunking, retrieval, chat orchestration, citation verification, summaries, quizzes, flashcards, analytics |
| `backend/app/providers/` | Adapter interfaces and implementations: Ollama native API, Anthropic SDK, OpenAI-compatible SDK, RapidOCR, FastEmbed CrossEncoder, Mock |
| `backend/app/worker/` | Celery app and task wrappers with PostgreSQL advisory locks, retries, and failure recording |
| `backend/app/db/` | SQLAlchemy 2.x ORM models, session management, Alembic migrations (`0001`, `0002`) |
| `backend/app/core/` | Settings (`pydantic-settings`), Argon2/JWT/TOTP crypto, error hierarchy, redacted JSON logging, Redis rate limiting, concurrency leases |
| `backend/mcp_server.py` | Standalone read-only stdio MCP server exposing `list_documents`, `search_documents`, and `ask` |

## 3. Core Data Flows

- **Ingestion:** Upload → magic-byte validation & optional ClamAV scan → random storage key → Celery job → PostgreSQL advisory lock → secret-free subprocess extraction (`isolation.py`) + OCR → page-bounded chunking (`chunking.py`) → batched `bge-m3` embeddings (`EMBED_BATCH = 16`) → persisted in `document_chunks` with HNSW and GIN indexes.
- **Question Answering:** SSE `POST` stream → short DB load (no session held during generation) → conditional query rewriting → SQL-isolated vector + full-text hybrid search → RRF (`k = 60`) → English-guarded cross-encoder reranking → XML-escaped passage generation (`NO_ANSWER` prefix buffering) → claim-level citation verification (`citations.py`) → persist message & citations.
- **Study Generation:** Cached intermediate chunk notes in `document_notes` reused across summary modes; quizzes and flashcards validate source support before returning.

## 4. Key Engineering Trade-offs

- **PostgreSQL as unified store:** Eliminates running a separate vector database; enables transactional deletes and SQL-level `user_id` ownership enforcement before HNSW/GIN ranking.
- **Native Ollama API:** Required to pass `num_ctx` (default `8192`) and `think: False` for predictable grounded-QA latency on local hardware.
- **No orchestration framework (LangChain/LlamaIndex):** Pipeline stages are plain typed Python functions, keeping verification, testing, and error handling transparent.
- **Local-first defaults:** Zero API keys required; document text remains on-machine when using Ollama. Trade-off is serial single-request execution (`llm_slots = 1`) and 4B-class reasoning limits.

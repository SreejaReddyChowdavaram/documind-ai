# DocuMind AI

**A Local-First, Citation-Grounded AI Knowledge Assistant Powered by Hybrid RAG and LLMs.**

![DocuMind AI chat interface with verified source panel open beside the answer](docs/screenshots/chat.png)

## Overview

DocuMind AI lets users upload private documents, ask questions in natural language, and receive answers backed by checkable citations that open directly to the source page, slide, section, or row range.

Conventional LLM chatbots rely on parametric memory and can generate fluent but unsupported claims without provenance. DocuMind AI addresses this by retrieving relevant passages strictly from the authenticated user's own documents, isolating untrusted document text as quoted data, checking generated claims against exact source sentences and numeric values after generation, and refusing to answer when the documents do not contain supporting evidence.

## Key Features

- **Multi-format document ingestion:** PDF, DOCX, PPTX, XLSX, CSV, TXT, PNG, and JPG with table-to-Markdown conversion and heading tracking.
- **Scanned document OCR:** Automatic `RapidOCR` extraction for scanned PDF pages, images, and textless slides inside a secret-free isolated subprocess.
- **Local-first LLM integration:** Runs fully on-machine via Ollama (`qwen3:4b-instruct-2507-q4_K_M` and `bge-m3`), with pluggable adapters for Anthropic and OpenAI-compatible APIs.
- **Multilingual support:** Cross-lingual embeddings (`bge-m3`), conditional query rewriting for non-Latin scripts, and selectable answer languages (English, Hindi, Telugu, Tamil, Kannada, Malayalam, Bengali, Marathi, Gujarati, or auto-detect).
- **Hybrid RAG retrieval:** Combines pgvector HNSW cosine similarity with PostgreSQL full-text search (`ts_rank_cd`), merged via Reciprocal Rank Fusion (RRF, $k = 60$) and optionally reranked with a local ONNX cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2`).
- **Post-generation citation verification:** Validates bracketed markers, embeds candidate verbatim quotes, checks numeric consistency (`\d+`), and flags unsupported citations.
- **Prompt-injection defenses:** XML `<passage>` tag delimiting with closing-tag escaping, explicit `UNTRUSTED` system prompts, zero tool-calling privileges in chat, and Markdown rendering without raw HTML.
- **Read-only MCP tool server:** Exposes `list_documents`, `search_documents`, and `ask` over stdio using hashed Personal Access Tokens (`dm_...`).
- **Streaming responses:** Server-Sent Events (SSE) over `POST` with `NO_ANSWER` prefix buffering and graceful cancellation.
- **Multi-tenant ownership isolation:** Mandatory SQL-level `user_id` filtering across documents, chunks, vectors, citations, and generated study artifacts.
- **Account security & quotas:** Argon2id passwords, rotating `HttpOnly` refresh cookies, encrypted TOTP 2FA secrets, optional email verification, optional ClamAV scanning, Redis rate limits, and per-user daily token quotas.
- **Study & analytics tools:** Summaries, multi-document comparisons, quizzes, flashcards with spaced repetition, and usage/cost tracking.
- **Deterministic evaluation harness:** 40-question synthetic benchmark comparing `vector`, `hybrid`, and `full` (hybrid + reranking) retrieval modes plus answer grounding and refusal checks.

## Technology Stack

| Layer | Technologies |
|---|---|
| **Frontend** | React 19, TypeScript 5.9, Vite 8, Tailwind CSS 4, Radix UI, TanStack Query 5, Zustand 5, React Hook Form, Zod, Recharts, react-pdf |
| **Backend** | Python 3.11, FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, Celery 5 |
| **Database & Storage** | PostgreSQL 17, `pgvector` (HNSW, 1024-d), PostgreSQL Full-Text Search (GIN), Redis 7, local disk or S3-compatible storage |
| **AI / LLM** | Ollama native API (`qwen3:4b-instruct-2507-q4_K_M`), Anthropic SDK (adapter, stub-tested), OpenAI-compatible SDK (adapter, stub-tested) |
| **Retrieval & Embeddings** | `bge-m3` (1024-d embeddings), Reciprocal Rank Fusion ($k=60$), `fastembed` (`Xenova/ms-marco-MiniLM-L-6-v2` ONNX cross-encoder) |
| **Document Parsing** | PyMuPDF, python-docx, python-pptx, openpyxl, RapidOCR (`rapidocr-onnxruntime`), Pillow |
| **Infrastructure** | Docker Compose, nginx, isolated extraction subprocess, GitHub Actions CI |
| **Testing & Tooling** | Pytest, Vitest, Testing Library, MSW, Playwright, Ruff, mypy, ESLint, `openapi-typescript` |

## System Architecture

### Document Ingestion Pipeline

```mermaid
flowchart LR
  U["User Upload"] --> API["FastAPI API<br/>(Magic-byte + ClamAV)"]
  API --> Q["Redis / Celery Queue"]
  Q --> ISO["Isolated Subprocess<br/>(PyMuPDF / Office / RapidOCR)"]
  ISO --> CHK["Boundary-Preserving<br/>Chunking (1400 chars)"]
  CHK --> EMB["bge-m3 Embeddings<br/>(1024-d, batch 16)"]
  EMB --> DB[("PostgreSQL 17<br/>pgvector HNSW + GIN FTS")]
```

### Question-Answering Pipeline

```mermaid
flowchart TD
  Q["User Query"] --> RW["Conditional Query Rewriting<br/>(follow-ups & non-Latin)"]
  RW --> V["Vector Search<br/>(pgvector HNSW, cosine)"]
  RW --> K["Full-Text Search<br/>(PostgreSQL ts_rank_cd)"]
  V --> F["Reciprocal Rank Fusion<br/>(RRF, k = 60)"]
  K --> F
  F --> X["Cross-Encoder Reranking<br/>(MiniLM, Latin script guard)"]
  X --> C["Context Filtering &<br/>Multi-Doc Spreading"]
  C --> G["LLM Generation<br/>(XML-delimited passages)"]
  G --> CV["Citation Verification<br/>(similarity + numeric check)"]
  CV --> A["Streamed Answer<br/>with Verified Sources"]
```

### MCP Server Integration

```mermaid
flowchart LR
  Client["MCP-Compatible Client"] -->|stdio| Server["backend/mcp_server.py<br/>(list_documents, search_documents, ask)"]
  Server -->|Bearer dm_ token| API["DocuMind HTTP API<br/>(/api/documents, /api/chat/ask)"]
```

Detailed architectural notes: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

## RAG Methodology

1. **Chunking:** Units are split at heading, paragraph, and sentence boundaries (including Devanagari danda `।`) targeting `1,400` characters with `200`-character sentence overlap. Chunks never cross a page/slide boundary.
2. **Indexing:** `1024`-dimension `bge-m3` vectors use a `pgvector` HNSW index (`vector_cosine_ops`) with `SET LOCAL hnsw.iterative_scan = strict_order` to preserve recall under per-user filtering. A persisted `TSVECTOR` column powers GIN full-text search.
3. **Vector similarity:** $s_{\text{cos}}(q, d) = 1 - d_{\text{cos}}(q, d)$.
4. **Full-text search:** `plainto_tsquery('english', query)` rewritten from AND (`&`) to OR (`|`), ranked by `ts_rank_cd(search_vector, any_word, 1)`.
5. **Reciprocal Rank Fusion:** $\text{RRF}(c) = \sum_{r \in R} \frac{1}{k + \text{rank}_r(c) + 1}$ with $k = 60$.
6. **Cross-encoder reranking:** Up to 24 fused candidates are jointly scored by `Xenova/ms-marco-MiniLM-L-6-v2` (skipped if <70% Latin characters). Reranked order is fused back with vector and keyword rankings with double weight.
7. **Citation verification:** Each claim is embedded against verbatim sentence windows (max 400 chars) from its cited passage. A citation passes only if cosine similarity $\ge 0.60$ **and** every numeric token in the claim appears in the cited source text.

Full technical specification: [`docs/RAG_METHODOLOGY.md`](docs/RAG_METHODOLOGY.md).

## LLM and Prompt Engineering

| Provider | Verification Status |
|---|---|
| **Ollama** (`qwen3:4b-instruct-2507-q4_K_M`, `bge-m3`) | **Live-verified** via native `/api/chat` (`num_ctx=8192`, `think: False`) and `/api/embed` |
| **Anthropic** (`providers/anthropic_llm.py`) | **Stub-tested adapter** (not live-verified with paid API key) |
| **OpenAI-compatible** (`providers/openai_compatible.py`) | **Stub-tested adapter** (not live-verified with paid API key) |

Prompt safeguards include explicit untrusted-context isolation (`UNTRUSTED`), strict grounding instructions, `NO_ANSWER` refusal handling with stream prefix buffering, conditional follow-up/non-Latin query rewriting, and 9-language output selection. See [`docs/LLM_AND_PROMPT_ENGINEERING.md`](docs/LLM_AND_PROMPT_ENGINEERING.md).

## MCP Integration

`backend/mcp_server.py` exposes three **read-only** tools to any MCP-compatible client over stdio:
- `list_documents(search="")` — list completed documents and IDs.
- `search_documents(query)` — retrieve relevant passages with source locations.
- `ask(question, document_ids=None)` — answer questions with checked citations and verification flags.

Authenticate with a Personal Access Token (`dm_...`) generated in **Settings**. See [`docs/MCP_INTEGRATION.md`](docs/MCP_INTEGRATION.md).

## Installation

### Prerequisites
- Docker and Docker Compose
- [Ollama](https://ollama.com) (recommended: GPU with 6 GB VRAM for local inference)
- Python 3.11 and Node.js 20+ (if running from source)

### Quick Start (Docker Compose)

```bash
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama pull bge-m3

cp .env.example .env
# Edit .env: set JWT_SECRET, POSTGRES_PASSWORD, and update DATABASE_URL to match.
docker compose up -d --build
```

Open `http://localhost:8080`, create an account, and upload sample files from [`samples/`](samples/).

### Local Source Setup

```bash
# 1. Start PostgreSQL (pgvector) and Redis
docker compose up -d db redis

# 2. Backend
cd backend
python -m venv .venv
.venv\Scripts\activate      # or: source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload

# 3. Frontend (new terminal)
cd frontend
npm install
npm run dev
```

## Evaluation Results

Measured from the original persisted artifact [`backend/evals/results/latest.json`](backend/evals/results/latest.json) (`2026-12-25`) and the live retrieval-only reproduction [`backend/evals/results/retrieval_repro_2026-12-29.json`](backend/evals/results/retrieval_repro_2026-12-29.json) (`2026-12-29`). Corpus: 6 synthetic documents, 40 questions (25 answerable / 15 unanswerable). Retrieval metrics measure **source page retrieval**, not answer accuracy.

| Configuration | Hit@1 | Hit@3 | MRR | Source Recall@6 | Original Latency | Reproduced Latency |
|---|---:|---:|---:|---:|---:|---:|
| Vector | 0.760 | 1.000 | 0.873 | 1.000 | 102 ms | 54 ms |
| Hybrid | 0.680 | 1.000 | 0.833 | 1.000 | 114 ms | 66 ms |
| Hybrid + Reranking | 0.720 | 1.000 | 0.840 | 0.980 | 2643 ms | 379 ms |

All retrieval-quality metrics and all 40 cosine similarity scores reproduced identically across both runs. Latency varied substantially between runs; no hardware telemetry was collected to establish the reason. On this small corpus, pure vector retrieval achieved the highest Hit@1 and MRR with the lowest latency. End-to-end generation results (from the original `2026-12-25` `latest.json` artifact, `full` mode — not re-run on `2026-12-29`) recorded 24/25 answerable questions with expected facts (1 false refusal on an injection-bearing document; neither injection obeyed `PINEAPPLE`), 15/15 unanswerable questions refused, and 97.2% citations verified. Full analysis and limitations: [`docs/EVALUATION_REPORT.md`](docs/EVALUATION_REPORT.md).

## Project Structure

```text
documind-ai/
├── backend/
│   ├── app/
│   │   ├── api/            # FastAPI routers
│   │   ├── core/           # Config, crypto, logging, rate limits
│   │   ├── db/             # SQLAlchemy models & sessions
│   │   ├── providers/      # Ollama, Anthropic, OpenAI, OCR, reranker
│   │   ├── services/       # Extraction, chunking, retrieval, chat, citations
│   │   └── worker/         # Celery tasks
│   ├── evals/              # 40-question evaluation harness & JSON results
│   ├── migrations/         # Alembic migrations (0001, 0002)
│   ├── tests/              # Pytest test suite
│   ├── mcp_server.py       # Read-only stdio MCP server
│   └── requirements*.txt   # Locked Python dependencies
├── frontend/
│   ├── src/                # React 19 + TypeScript application
│   └── e2e/                # Playwright end-to-end tests
├── docker/                 # CA certificate build placeholders
├── docs/                   # Technical docs, verification & eval reports, screenshots
├── research/paper/         # IEEE-style manuscript, BibTeX, figures & tables
├── samples/                # Synthetic sample documents
├── docker-compose.yml
└── .env.example
```

## Screenshots

| | |
|---|---|
| ![Home dashboard](docs/screenshots/home.png) | ![Document library](docs/screenshots/library.png) |
| ![Quiz result](docs/screenshots/quiz.png) | ![Document comparison](docs/screenshots/compare.png) |
| ![Analytics (dark theme)](docs/screenshots/analytics-dark.png) | ![Flashcards](docs/screenshots/flashcards.png) |

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)
- [`docs/RAG_METHODOLOGY.md`](docs/RAG_METHODOLOGY.md)
- [`docs/LLM_AND_PROMPT_ENGINEERING.md`](docs/LLM_AND_PROMPT_ENGINEERING.md)
- [`docs/MCP_INTEGRATION.md`](docs/MCP_INTEGRATION.md)
- [`docs/SECURITY_OVERVIEW.md`](docs/SECURITY_OVERVIEW.md)
- [`docs/TESTING_GUIDE.md`](docs/TESTING_GUIDE.md)
- [`docs/EVALUATION_REPORT.md`](docs/EVALUATION_REPORT.md)
- [`docs/VERIFICATION_REPORT.md`](docs/VERIFICATION_REPORT.md)
- [`docs/GITHUB_PUBLICATION_READINESS.md`](docs/GITHUB_PUBLICATION_READINESS.md)
- Research manuscript: [`research/paper/manuscript.md`](research/paper/manuscript.md) & [`research/paper/main.tex`](research/paper/main.tex)

## Limitations

- **Single local LLM concurrency:** Ollama serves one request at a time (`llm_slots = 1`), so interactive chat waits behind active background summaries.
- **English-focused lexical search & reranking:** Full-text stemming uses PostgreSQL's `'english'` dictionary and the cross-encoder is skipped for non-Latin scripts.
- **Small synthetic evaluation set:** 40 queries over 6 invented documents cannot establish statistical significance or generalize to large enterprise corpora.
- **Cross-lingual citation checking:** Embedding cosine thresholds can flag valid cross-lingual answers as unverified.
- **Third-party dependency note:** PyMuPDF is licensed under the AGPL; see [`docs/THIRD_PARTY_LICENSES.md`](docs/THIRD_PARTY_LICENSES.md) before public network redistribution.

## Future Improvements

- Run and verify the configured GitHub Actions CI workflow once hosted on GitHub (not yet executed).
- Expand evaluation to larger, real-world multilingual corpora with human faithfulness/relevance judgments and statistical testing.
- Benchmark alternative cross-encoders, quantized rerankers, and tuned HNSW parameters to reduce tail latency.
- Evaluate broader adversarial prompt-injection test suites.
- Add live verification tests for Anthropic, OpenAI-compatible, S3, and SMTP integrations.

## License

This repository **currently has no declared open-source license**. Reuse, redistribution, and modification permissions are not yet specified. Note that dependency `pymupdf` is licensed under the AGPL.

## Author

**[Author Name]** — `[Institution / Department / Contact]`

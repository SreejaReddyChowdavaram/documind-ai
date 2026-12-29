# Architecture

DocuMind AI is a modular monolith: one FastAPI codebase that runs as an API process and as a background worker, a React single-page app, PostgreSQL, and Redis.

```mermaid
flowchart LR
  B[Browser<br>React app] -->|HTTPS| W[nginx<br>static files, /api proxy]
  C[MCP client] -->|access token| W
  W --> A[FastAPI]
  A --> P[(PostgreSQL<br>pgvector + full text)]
  A --> R[(Redis<br>queue, rate limits)]
  A --> S[(File storage<br>disk or S3)]
  R --> K[Celery worker]
  K --> P
  K --> S
  A --> M[AI provider<br>Ollama, Anthropic or OpenAI-compatible]
  K --> M
```

## Backend layers

| Folder | Responsibility |
|---|---|
| `app/api` | HTTP only: validation, authentication, status codes |
| `app/services` | All behaviour: extraction, chunking, retrieval, chat, citations, study material, analytics |
| `app/providers` | One small interface per kind of model, with the implementations behind it |
| `app/worker` | Celery tasks: locking, retries, recording failures |
| `app/db` | SQLAlchemy models and sessions |
| `app/core` | Settings, errors, logging, security primitives, rate limits |

Routes call services; services call providers. Nothing in `services` knows which AI vendor is in use.

## From upload to searchable

1. The API streams the file to a temporary path, checks size, content signature, duplicate hash and quotas, stores it under a random key, saves a row and queues a job.
2. The worker takes a PostgreSQL advisory lock for the document, so a redelivered job never runs twice at once.
3. Text is extracted per page, slide, section or row range. Pages with almost no text are read with OCR.
4. Text is split into chunks of about 1,400 characters with a 200-character overlap. A chunk never crosses a page, which is what makes an exact page citation possible.
5. Chunks are embedded in batches and stored together with a full-text index.
6. Progress and any failure reason are written to the document row, which the browser polls.

## Answering a question

```mermaid
flowchart TD
  Q[Question] --> RW[Rewrite for search<br>follow-ups and non-Latin scripts only]
  RW --> V[Vector search<br>HNSW, cosine]
  RW --> K[Keyword search<br>PostgreSQL full text]
  V --> F[Reciprocal rank fusion]
  K --> F
  F --> X[Cross-encoder reranking]
  X --> T{Related enough?}
  T -->|no| N[Say it was not found<br>no model call]
  T -->|yes| G[Generate with numbered passages]
  G --> C[Check every citation]
  C --> D[Save and show]
```

- **Ownership is part of the query.** `retrieval._owned_chunks` adds `user_id` to every search. There is no variant without it.
- **Similarity threshold.** When the whole library is searched, passages under the threshold are dropped and the model is not called if none remain. When someone picks up to three documents, the best matches are kept whatever their score, because "explain every section" resembles no passage. The model can still decline.
- **Citation checking** (`services/citations.py`) runs after generation. For each cited sentence it finds the passage sentence that supports it by similarity, and requires every number in the claim to appear in the passage. The reader sees the actual quote, and sees when support was not confirmed. An uncited sentence gets a citation only when a passage demonstrably supports it.
- **Streaming** uses Server-Sent Events over `POST`. Closing the connection stops generation and saves what was written, marked as stopped.
- **Database sessions are never held while a model generates**, so slow answers do not exhaust the connection pool.

## Summaries, quizzes and flashcards

Short documents are sent whole. Long ones are first condensed into notes per batch of passages; notes are cached in `document_notes`, so a second summary is much faster. Quiz and flashcard items must name their source passage. Each item then passes three checks:

1. It must be close in meaning to a sentence of that passage, and not a repeat of an earlier item.
2. The model compares it with the passage in a separate call and rejects items with added or changed details. Similarity alone lets through a true fact with something invented attached. In a trial with eight prepared statements, repeated three times, this step judged all of them correctly.
3. Multiple-choice questions need four different options; the server decides their order.

Items that fail are replaced where possible, so a set can be smaller than requested.

## Frontend

React Router pages are loaded on demand. TanStack Query owns server state, Zustand holds only the session and theme, React Hook Form with Zod handles forms. API types are generated from the backend's OpenAPI file, so a contract change breaks the type check. The access token stays in memory and is renewed with an httpOnly cookie.

## Decisions and their costs

| Decision | Reason | Cost |
|---|---|---|
| PostgreSQL for vectors, keywords and data | One system to run; ownership filters and deletes are transactional | A dedicated vector store would scale further |
| Embeddings on `document_chunks`, not a separate table | Always read together, one to one | Changing vector width needs a migration |
| Local models by default | Works without keys; documents stay on the machine | Slower and less capable than hosted models |
| No LangChain or LangGraph | The pipeline is a few linear steps that are easier to test and explain as plain functions | Provider adapters are maintained here |
| PyMuPDF and RapidOCR, not Docling | Docling brings PyTorch and several gigabytes | Complex tables are extracted less faithfully |
| Synchronous SQLAlchemy | The API and the Celery worker share the same services | Each streaming answer occupies a thread |
| Rule-based citation check | Repeatable, free and explainable | Can miss support that is phrased very differently |
| Processing state in PostgreSQL, not Celery results | Survives a Redis loss; one source of truth | The browser polls |

## Known limits

- One local Ollama model handles requests in turn, so chat waits while a summary is being generated.
- Keyword search uses English stemming. Other languages rely on vector search and query rewriting.
- When a question or answer is in another language than the document, the citation check is stricter than it needs to be and often marks a correct source as "check this".
- The reranker is English only and is skipped for non-Latin queries.

# Database schema

PostgreSQL 17 with the `vector` extension. The schema is defined in `backend/app/db/models.py` and created by Alembic (`backend/migrations`). All ids are UUIDs and all times are `timestamptz`.

```mermaid
erDiagram
  users ||--o{ documents : owns
  users ||--o{ collections : owns
  users ||--o{ conversations : owns
  users ||--o{ summaries : owns
  users ||--o{ study_packs : owns
  users ||--o{ usage_records : has
  documents ||--o{ document_pages : has
  document_pages ||--o{ document_chunks : has
  documents ||--o{ document_notes : has
  collections }o--o{ documents : collection_documents
  conversations }o--o{ documents : conversation_documents
  conversations ||--o{ messages : has
  messages ||--o{ message_citations : has
  message_citations }o--|| documents : cites
  summaries }o--o{ documents : summary_documents
  study_packs ||--o{ quizzes : has
  study_packs ||--o{ flashcard_decks : has
  documents ||--o{ quizzes : source
  documents ||--o{ flashcard_decks : source
  quizzes ||--o{ quiz_questions : has
  quizzes ||--o{ quiz_attempts : has
  flashcard_decks ||--o{ flashcards : has
```

## Tables

| Table | Main columns | Notes |
|---|---|---|
| `users` | `email` unique, `password_hash`, `token_version`, `answer_language` | Raising `token_version` invalidates every access token |
| `refresh_tokens` | `token_hash` unique, `family_id`, `expires_at`, `used_at` | Reuse of a used token deletes the family |
| `password_reset_tokens`, `api_tokens` | `token_hash` unique | Only hashes are stored |
| `documents` | `title`, `file_type`, `sha256`, `storage_key`, `status`, `stage`, `progress`, `error_message`, `tags[]` | Unique `(user_id, sha256)` stops duplicate uploads |
| `document_pages` | `position`, `label`, `page_number`, `text`, `ocr` | A page, slide, section or row range |
| `document_chunks` | `user_id`, `chunk_index`, `section`, `text`, `embedding vector(1024)`, `embedding_model`, `search_vector` | `user_id` is repeated here so that searches filter by owner without a join |
| `document_notes` | `position`, `first_chunk`, `last_chunk`, `text` | Cached notes for summaries of long documents |
| `collections`, `collection_documents` | `name` unique per user | Deleting a collection keeps its documents |
| `conversations`, `conversation_documents` | `scope`: `library` or `selected` | |
| `messages` | `role`, `content`, `outcome`, `stopped`, `search_query`, `model`, `latency_ms` | `outcome`: `answered`, `not_found`, `unverified` |
| `message_citations` | `marker`, `page_number`, `label`, `quote`, `supported`, `support_score` | `chunk_id` becomes null when a document is reprocessed; the quote stays |
| `summaries`, `summary_documents` | `kind`, `length`, `language`, `content`, `citations` JSON, `status` | Also holds comparisons of several documents |
| `study_packs` | `document_id`, `difficulty` | Groups a summary, quizzes and flashcards made together |
| `quizzes`, `quiz_questions`, `quiz_attempts` | `kind`: `mcq` or `open`; `options`, `correct_index` | A check requires both options and the correct index, or neither |
| `flashcard_decks`, `flashcards` | `box`, `due_at`, `review_count` | Leitner boxes: 0, 1, 3, 7, 16 and 35 days |
| `usage_records` | `operation`, `provider`, `model`, tokens, `cost_usd`, `latency_ms`, `success` | Source for quotas and analytics |
| `activities` | `action`, `subject`, `link` | Recent activity |

## Deletion

Every table reaches `users` through `ON DELETE CASCADE`. Deleting an account or document removes its pages, chunks, vectors, citations and study material in one transaction. Stored files are then removed by a retried background job.

## Indexes that matter

- `ix_document_chunks_embedding`: HNSW with cosine distance. Searches set `hnsw.iterative_scan = strict_order`; otherwise the owner filter, applied after the index scan, could return too few rows.
- `ix_document_chunks_search`: GIN on the full-text vector.
- `ix_documents_tags`: GIN on the tag array.
- `(user_id, created_at)` on documents, usage records and activities.

## Migrations

```bash
cd backend
alembic upgrade head                              # apply
alembic revision --autogenerate -m "description"  # create after changing models.py, then read it
alembic downgrade -1                              # undo the last one
```

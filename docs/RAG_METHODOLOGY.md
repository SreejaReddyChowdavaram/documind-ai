# RAG Methodology

This document details the Retrieval-Augmented Generation (RAG) pipeline implemented in DocuMind AI. Every parameter and formula reflects the actual source code in `backend/app/services/`.

## 1. Document Ingestion and Unit Extraction

Implemented in [`backend/app/services/extraction.py`](../backend/app/services/extraction.py) and executed inside a secret-free subprocess via [`backend/app/services/isolation.py`](../backend/app/services/isolation.py) (when `ISOLATE_EXTRACTION=true`).

- **Supported formats:** PDF (`pymupdf`), DOCX (`python-docx`), PPTX (`python-pptx`), XLSX (`openpyxl`), CSV (`csv`), TXT, PNG, and JPG.
- **Scanned content / OCR:** PDF pages with fewer than `SCAN_TEXT_THRESHOLD = 40` characters of selectable text and embedded images/drawings are rendered at up to 200 DPI (capped at `MAX_PIXELS = 50,000,000`) and processed with `RapidOCR` (`rapidocr-onnxruntime`). Standalone images and textless PPTX slides also route to OCR.
- **Table preservation:** PDF vector tables, DOCX tables, PPTX tables, XLSX sheets (`ROWS_PER_UNIT = 40` rows per unit with repeated headers), and CSV rows are converted to Markdown tables.
- **Provenance:** Each extracted unit records a real source label (`Page N`, `Slide N`, heading section, sheet/row range, or line range). `page_number` is set only for paginated formats (PDF, PPTX).

## 2. Boundary-Preserving Chunking

Implemented in [`backend/app/services/chunking.py`](../backend/app/services/chunking.py).

- **Target size:** `TARGET_CHARS = 1400` characters.
- **Sentence overlap:** `OVERLAP_CHARS = 200` characters taken from trailing sentences of the previous chunk (disabled across headings and inside Markdown tables).
- **Page-boundary invariant:** A chunk **never** crosses a unit boundary. Therefore, every chunk belongs to exactly one `DocumentPage`, guaranteeing unambiguous page/slide attribution.
- **Table splitting:** Oversized Markdown tables repeat the header and separator lines on every split chunk.
- **Multilingual sentence boundaries:** Splits on `[.!?।]` (including the Devanagari danda `।`).

## 3. Embeddings and Indexing

- **Embedding model:** Default `bge-m3` via Ollama's native `/api/embed` endpoint (`EMBEDDING_DIM = 1024`). Optional OpenAI-compatible embeddings are supported (`dimensions=1024`).
- **Batch size:** `EMBED_BATCH = 16` chunks per request through `AIGateway`.
- **Vector index:** PostgreSQL 17 with `pgvector` HNSW index `ix_document_chunks_embedding` on `document_chunks.embedding` using `vector_cosine_ops` (default pgvector `m` and `ef_construction`).
- **Full-text index:** GIN index `ix_document_chunks_search` on a persisted generated column:
  ```sql
  to_tsvector('english', coalesce(section, '') || ' ' || text)
  ```
- **Model consistency guard:** Every chunk stores `embedding_model`. Search filters by `DocumentChunk.embedding_model == get_embedder().model` to prevent mixing incompatible vector spaces.

## 4. Hybrid Retrieval Pipeline

Implemented in [`backend/app/services/retrieval.py`](../backend/app/services/retrieval.py).

### 4.1 Ownership Enforcement

`_owned_chunks(user_id, document_ids)` injects mandatory `DocumentChunk.user_id == user_id`, `Document.user_id == user_id`, and `Document.status == 'completed'` predicates inside SQL before ranking. Before HNSW search, the transaction runs:

```sql
SET LOCAL hnsw.iterative_scan = strict_order
```

This prevents pgvector from returning fewer than `retrieval_candidates = 24` rows when other users' vectors occupy the nearest HNSW neighborhood.

### 4.2 Vector Similarity

For query embedding $q$ and chunk embedding $d$, cosine similarity is computed via pgvector cosine distance:

$$s_{\text{cos}}(q, d) = 1 - d_{\text{cos}}(q, d)$$

### 4.3 Full-Text Retrieval

The query is normalized with `plainto_tsquery('english', query)` and `&` operators are replaced with `|` so that *any* matching query term can retrieve a candidate chunk. Candidates are ordered by `ts_rank_cd(search_vector, any_word, 1)` (cover density ranking with length normalization).

### 4.4 Reciprocal Rank Fusion (RRF)

Candidate lists $R$ (vector ranking and keyword ranking) are fused using RRF with constant $k = 60$:

$$\text{RRF}(c) = \sum_{r \in R} \frac{1}{k + \text{rank}_r(c) + 1}$$

where $\text{rank}_r(c)$ is the 0-based position of chunk $c$ in ranking list $r$.

### 4.5 Cross-Encoder Reranking

When `mode == "full"` and `RERANK_PROVIDER=cross-encoder`:

1. **Script guard:** `mostly_latin()` checks whether >70% of alphabetic characters in the query and top 4 passages are Latin (`ord < 0x0250`). If not, reranking is skipped because the English cross-encoder emits noise on non-Latin scripts.
2. **Scoring:** Up to `retrieval_candidates = 24` fused passages (`section + "\n" + text`) are scored jointly against the query using `Xenova/ms-marco-MiniLM-L-6-v2` via `fastembed` (`threads = min(4, cpu_count)`).
3. **Double-weighted fusion:** The cross-encoder ordering is fused back with the original vector and keyword rankings via RRF, with the reranker ranking included twice: `rankings_final = [vec_kept, kw_kept, rerank, rerank]`.

### 4.6 Multi-Document Spreading and Filtering

- **Spreading (`_spread`):** When 2–`limit` documents are explicitly selected, each document receives at least one slot before remaining slots are filled by rank.
- **Similarity threshold:** For library-wide searches, passages with `similarity < min_similarity` (`0.40`) are dropped. For 1–3 explicitly selected documents, all top matches plus `chunk_index == 0` opening chunks are kept so broad questions (e.g., *"explain every section"*) still have context.

## 5. Grounded Generation and Citation Verification

Implemented in [`backend/app/services/chat.py`](../backend/app/services/chat.py) and [`backend/app/services/citations.py`](../backend/app/services/citations.py).

1. **XML-delimited quoting:** `render_passages()` wraps passages in `<passages><passage id="N" source="...">...</passage></passages>` and escapes embedded `</passage>` / `</passages>` tags so uploaded content cannot close its wrapper.
2. **Marker sanitization:** `clean_markers()` normalizes `[1, 2]` / `[1-3]` and strips any marker ID not present in the supplied passage map. Piles of 5+ consecutive markers are dropped.
3. **Claim-to-sentence verification (`SupportChecker`):**
   - Each passage is split into verbatim candidate sentence spans (plus adjacent sentence pairs within `MAX_QUOTE = 400` chars).
   - Candidate spans and generated claims are embedded using the configured embedding model (`operation="verify"`).
   - Cosine similarity selects the best supporting quote.
   - **Numeric consistency check:** Every numeric token (`\d+(?:[.,]\d+)*`) in the claim must appear (comma-normalized) in the cited passage text(s) combined with document title and section heading.
   - A claim is marked `supported = True` iff `score >= support_similarity (0.60)` **and** all numbers match.
4. **Uncited sentence attribution:** Uncited prose sentences (or table cells augmented with column/row headers) are matched against all retrieved passages and receive a bracketed marker only if a passage satisfies both the similarity and numeric checks.
5. **Passage-level outcome:** A citation is marked `supported` only if *every* claim citing that passage passes verification.

## 6. Known Limitations

- Keyword search uses the PostgreSQL `'english'` stemming dictionary; non-English documents rely on dense `bge-m3` embeddings and query rewriting.
- Cross-encoder reranking is English-only and adds substantial CPU latency on larger candidate pools.
- Embedding-based verification can flag valid cross-lingual paraphrases (e.g., Telugu answer citing English source) as unverified due to lower cross-lingual cosine scores.
- HNSW uses pgvector default build parameters (`m`, `ef_construction`); tuning has not been benchmarked at scale.

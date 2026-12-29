# GitHub Initial Publication Checklist

> **Prepared:** 2026-12-29  
> **Repository:** `C:\Users\SREEJA\Desktop\documind-ai`  
> **No git commit, remote, or push has been executed.** Review every item below before publishing.

---

## 1. Repository Metadata Recommendations

- **Repository Name:** `documind-ai`
- **Description:** `Local-first, citation-grounded AI knowledge assistant powered by hybrid RAG (pgvector + PostgreSQL FTS + RRF), cross-encoder reranking, deterministic citation verification, and a read-only MCP server.`
- **Recommended Topics / Tags:** `rag`, `llm`, `pgvector`, `fastapi`, `react`, `ollama`, `mcp`, `model-context-protocol`, `hybrid-search`, `information-retrieval`, `citation-verification`, `document-qa`, `postgresql`, `python`, `typescript`

---

## 2. Readiness Summary

| Area | Status | Notes |
|---|---|---|
| **README readiness** | **PASSED** | Rewritten with Mermaid diagrams, verified original + reproduced evaluation tables, limitations, editable author placeholder, and honest no-license statement. |
| **Source-code readiness** | **PASSED** | Clean modular monolith; `frontend/src/pages/auth.tsx:122` TypeScript narrowing fixed; core RAG pipeline untouched. |
| **Backend tests** | **PASSED** | `pytest -n 4`: **183 passed, 0 failed, 13 skipped (live provider opt-in), 0 errors**; `ruff check .` passed; `mypy app` passed (61 files); `tests/test_mcp.py` 2/2 passed. |
| **Frontend tests & checks** | **PASSED** | `npm run typecheck` (`tsc -b`) EXIT 0; `npm run lint` (`eslint .`) EXIT 0; `npm test` (`vitest run`) **24/24 passed**. |
| **Evaluation status** | **PASSED** | Live retrieval reproduction (`retrieval_repro_2026-12-29.json`) matched original (`latest.json`, `2026-12-25`) identically on all quality metrics. Both latencies documented (`full`: 379 ms repro / 2,643 ms orig). |
| **Security status** | **PASSED** | Zero leaked credentials; `.env`, `docker/extra-ca.pem`, `backend/models/`, `.claude/`, `.venv/`, `node_modules/` are ignored by `.gitignore`; synthetic eval/sample data only. |
| **Dependency license review** | **REQUIRES MANUAL REVIEW** | `pymupdf` 2.3 (AGPL-3.0 / Commercial) and `psycopg` 3.3.11 (LGPL-3.0-only) documented in [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md). Project-wide license intentionally left undecided. |
| **Author placeholders** | **REQUIRES MANUAL REVIEW** | Replace `[Author Name]` and `[Institution / Department]` in `README.md`, `research/paper/main.tex`, and `research/paper/manuscript.md` before publishing. |

---

## 3. Files to Include vs. Exclude

### Include (intended public assets)
- `backend/app/`, `backend/migrations/`, `backend/tests/`, `backend/evals/` (including `dataset.py`, `results/latest.json`, `results/retrieval.json`, `results/retrieval_repro_2026-12-29.json`), `backend/mcp_server.py`, `backend/requirements*.in|txt`, `backend/Dockerfile`, `backend/alembic.ini`, `backend/pyproject.toml`, `backend/openapi.json`
- `frontend/src/`, `frontend/e2e/`, `frontend/public/`, `frontend/scripts/`, `frontend/package*.json`, `frontend/Dockerfile`, `frontend/nginx.conf.template`, configs
- `docker/no-extra-ca.pem`, `docker-compose.yml`, `.github/workflows/ci.yml`, `.env.example`, `.gitignore`
- `samples/` (6 synthetic demo documents)
- `README.md`, `docs/`, `research/paper/` (and existing root docs if you choose to keep them)

### Exclude (verified ignored by `.gitignore`)
- `.env` and `.env.*` (except `.env.example`)
- `docker/extra-ca.pem`
- `backend/.venv/`, `backend/__pycache__/`, `backend/.mypy_cache/`, `backend/.pytest_cache/`, `backend/.ruff_cache/`, `backend/.coverage`
- `backend/models/` (downloaded ONNX cross-encoder weights)
- `frontend/node_modules/`, `frontend/dist/`, `frontend/public/pdfjs/`, `test-results/`, `playwright-report/`
- `data/`, `storage/`, `*.log`, `.claude/`

---

## 4. Suggested Initial Git Commit Message

```text
Initial release: DocuMind AI local-first hybrid RAG assistant

- FastAPI modular monolith with PostgreSQL 17, pgvector HNSW, and GIN FTS
- Isolated subprocess extraction with PyMuPDF, Office parsers, and RapidOCR
- Hybrid retrieval with RRF (k=60), script-guarded MiniLM reranking, and SQL user isolation
- Deterministic post-generation citation verification and XML-delimited prompt defenses
- Read-only stdio MCP server (list_documents, search_documents, ask)
- React 19 + TypeScript frontend with streaming SSE chat and source viewer
- 183 passing backend tests, 24 passing frontend tests, reproducible 40-query eval
- Technical documentation suite and IEEE-style research manuscript draft
```

---

## 5. Manual GitHub Publication Commands

Run these **only after** replacing author placeholders and reviewing your license decision:

```powershell
cd C:\Users\SREEJA\Desktop\documind-ai

# 1. Verify no secrets or large artifacts are untracked/staged
git status -s

# 2. Stage and commit
git add .
git status --short
git commit -m "Initial release: DocuMind AI local-first hybrid RAG assistant"

# 3. Create an empty GitHub repository manually in your browser, then connect and push:
git remote add origin https://github.com/<your-username>/documind-ai.git
git branch -M main
git push -u origin main
```

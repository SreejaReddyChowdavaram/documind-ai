# Testing Guide

This guide documents all test suites and quality gates in DocuMind AI. For results executed during the latest audit (2026-12-29), see [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md).

## Suite Overview

| Suite | Location | Scope | External Prerequisites |
|---|---|---|---|
| Backend unit & integration | `backend/tests/` | Auth, isolation, extraction, retrieval, citations, chat, study material, mail, MCP, providers | PostgreSQL 17 with `pgvector` (`localhost:5434`) |
| Backend live provider checks | `backend/tests/test_live_providers.py` | Opt-in smoke tests against real provider APIs | `LIVE_PROVIDERS` env var + provider keys/Ollama |
| Backend lint & type check | `backend/` | Code style (`ruff`) and static typing (`mypy app`) | `backend/.venv` only |
| Frontend unit & component | `frontend/src/` | Utilities, auth flows, upload, chat, citation UI, error states | Node.js (network mocked via MSW) |
| Frontend lint & type check | `frontend/` | ESLint and TypeScript (`tsc -b`) | Node.js only |
| Browser E2E | `frontend/e2e/` | Full user journeys through Docker stack | Running `docker compose` stack + Ollama |
| RAG evaluation | `backend/evals/run.py` | Deterministic 40-question retrieval & answer evaluation | PostgreSQL + pgvector + Ollama (`bge-m3`, `qwen3:4b`) |

## Running Commands

### 1. Start Infrastructure (Required for Backend, E2E, and Eval)

```bash
docker compose up -d db redis
```

### 2. Backend Quality & Tests

```bash
cd backend
ruff check .
mypy app
pytest -n 4
pytest -n 4 --cov=app --cov-report=term
```

### 3. Frontend Quality & Tests

```bash
cd frontend
npm test
npm run lint
npm run typecheck
```

### 4. Browser End-to-End Tests

```bash
docker compose up -d --build
cd frontend
E2E_URL=http://localhost:8080 npm run e2e
```

On Windows PowerShell:

```powershell
$env:E2E_URL="http://localhost:8080"
npm run e2e
```

*(If running repeatedly, temporarily set `RATE_LIMIT_ENABLED=false` in `.env` to avoid the 10-registrations/hour IP limit.)*

### 5. Reproducible RAG Evaluation

```bash
cd backend
python -m evals.run --retrieval   # retrieval comparison only (vector, hybrid, full)
python -m evals.run               # full retrieval + end-to-end answer evaluation
```

Results are written to `backend/evals/results/retrieval.json` and `backend/evals/results/latest.json`.

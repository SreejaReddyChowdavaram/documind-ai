# GitHub Publication Report

**Published Date:** 2026-12-29  
**Report Verified Date:** 2026-12-31  
**Repository URL:** https://github.com/SreejaReddyChowdavaram/documind-ai  
**Visibility:** Public  
**Branch:** `main`  
**Author:** `SreejaReddyChowdavaram`  
**Initial Release Commit:** `b030bbf24ab933294441003acb139a32ab019a57`  
**CI & Author Commit:** `1b870e670409ca8006f6d02c8f1daafcb589144d`  
**Latest Verified CI Run:** [`52464927701`](https://github.com/SreejaReddyChowdavaram/documind-ai/actions/runs/52464927701) — **`success`** (all 3 jobs passed)

---

## 1. Publication & Readiness Summary

| Item | Status | Verified Details |
|---|---|---|
| **Published files** | **PASSED** | **219 files** in initial release (`3.55 MB`; curated explicit staging — no `git add .`) |
| **Excluded local assets** | **PASSED** | `.env`, `docker/extra-ca.pem`, `backend/.venv/`, `backend/models/`, `frontend/node_modules/`, `frontend/public/pdfjs/`, `.claude/` (deleted from disk), caches/logs, `research/` (draft with placeholders), `DocuMind_AI_IEEE_Submission_Package*` |
| **Remote verification** | **PASSED** | `git ls-remote origin refs/heads/main` matched local `HEAD` (`1b870e670409ca8006f6d02c8f1daafcb589144d`) |
| **Contributor / author check** | **PASSED** | `SreejaReddyChowdavaram` is the sole Git author and README author; zero `Co-Authored-By: Claude` trailers; `.claude/` removed locally and never committed |
| **Security & secrets audit** | **PASSED** | Zero real secrets committed; `.gitignore` excludes `.env*` (except `.env.example`), `*.pem` (except `docker/no-extra-ca.pem`), model weights, DB files, and runtime storage |
| **GitHub Actions CI** | **PASSED** | Run [`52464927701`](https://github.com/SreejaReddyChowdavaram/documind-ai/actions/runs/52464927701) (`1b870e6`) completed with **`conclusion: success`** across `backend`, `frontend`, and `images` |
| **Dependency license review** | **REVIEW REQUIRED** | No project-wide `LICENSE` file declared yet. `pymupdf` 2.3 (dual AGPL-3.0 / Commercial) and `psycopg` 3.3.11 (LGPL-3.0-only) are documented in [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md) for legal/licensing review |

---

## 2. Verified GitHub Actions Run (`52464927701`)

Triggered by commit `1b870e670409ca8006f6d02c8f1daafcb589144d` (after initial run `52463732269` failed `pytest` due to a missing `redis:7-alpine` service in `.github/workflows/ci.yml`):

| Job | Status | Key Verified Steps |
|---|---|---|
| **`backend`** | **`success`** | `pip install`, `ruff check .`, `ruff format --check .`, `mypy`, `pytest -n auto --cov=app --cov-report=term` (against `pgvector/pgvector:pg17` + `redis:7-alpine`) |
| **`frontend`** | **`success`** | `npm ci`, `npm run lint`, `npm test`, `npm run build` (includes `tsc -b` type-checking) |
| **`images`** | **`success`** | `cp .env.example .env`, `docker compose build` |

*Note: Locally recorded test counts (2026-12-29) were 183 passed / 13 opt-in live-provider skipped / 0 failed (backend) and 24/24 passed (frontend).*

---

## 3. Published Repository Structure

- **Root:** `README.md`, `ARCHITECTURE.md`, `API_DOCUMENTATION.md`, `DATABASE_SCHEMA.md`, `SECURITY.md`, `PROJECT_STATUS.md`, `DEPLOYMENT_GUIDE.md`, `DEVELOPMENT_GUIDE.md`, `ENVIRONMENT_SETUP.md`, `TESTING_GUIDE.md`, `docker-compose.yml`, `.env.example`, `.gitignore`, `.github/workflows/ci.yml`
- **`backend/` (96 files):** `app/`, `tests/`, `migrations/`, `evals/` (including `latest.json`, `retrieval.json`, `retrieval_repro_2026-12-29.json`), `mcp_server.py`, `requirements*.in|txt`, `pyproject.toml`, `Dockerfile`, `.dockerignore`, `alembic.ini`, `openapi.json`
- **`frontend/` (82 files):** `src/`, `e2e/`, `public/`, `scripts/`, `package.json`, `package-lock.json`, configs, `Dockerfile`, `.dockerignore`, `nginx.conf.template`
- **`docs/` (20 files + this report):** 11 documentation guides + 9 application screenshots + `GITHUB_PUBLICATION_REPORT.md`
- **`docker/` (1 file):** `no-extra-ca.pem` (safe default build placeholder)
- **`samples/` (6 files):** 6 synthetic demo documents

---

## 4. Remaining Limitations & Manual Items

- **Project license:** Intentionally undecided pending legal/licensing review of `pymupdf` 2.3 (AGPL-3.0 / Commercial) and `psycopg` 3.3.11 (LGPL-3.0-only); see [`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md).
- **Cloud LLM adapters:** Anthropic and OpenAI-compatible adapters are stub-tested only; Ollama (`qwen3:4b-instruct-2507-q4_K_M`, `bge-m3`) is live-verified.
- **Research manuscript:** Kept untracked in local `research/` pending author affiliation details and further experiments.

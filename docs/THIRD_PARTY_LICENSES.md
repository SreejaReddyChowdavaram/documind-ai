# Third-Party Licenses Audit

**Audit Date:** 2026-12-29  
**Source of Truth:** Installed package metadata from `backend/.venv` (`requirements.in`, `requirements-dev.in`) and `frontend/package-lock.json` (`dependencies`).

> **Important:** This repository currently has **no declared project-wide open-source license**. This document inventories third-party dependency licenses for transparency and compliance review; it does not grant a license or constitute legal advice.

---

## 1. Items Requiring Legal / Distribution Review

| Component | Version | License | Review Note |
|---|---|---|---|
| **`pymupdf`** | `2.3` | **Dual: GNU AGPL v3.0 or Artifex Commercial License** | **REQUIRES LEGAL/LICENSING REVIEW.** AGPL v3.0 may impose copyleft or source-disclosure obligations depending on how the application is distributed, modified, or offered over a network. This document does not determine whether the complete application must use AGPL. Obtain appropriate legal/licensing review before selecting a project-wide license (options include AGPL-3.0 compliance, an Artifex commercial license, or replacing PyMuPDF). |
| **`psycopg` (`psycopg[binary]`)** | `3.3.11` | **LGPL-3.0-only** | **REQUIRES LEGAL/LICENSING REVIEW.** LGPL obligations depend on how the library is linked, modified, or redistributed. Review obligations before bundling or commercial redistribution. |
| **Model Weights (`qwen3:4b`, `bge-m3`, `ms-marco-MiniLM-L-6-v2`)** | Local runtime | External model licenses (not bundled in git) | Verify redistribution/commercial-use terms of each downloaded model checkpoint before hosting publicly or bundling in container images. |
| **Transitive dependencies** | Locked in `requirements.txt` / `package-lock.json` | Not individually audited below | Run `pip-licenses` / `license-checker` before commercial redistribution or public release. |

---

## 2. Backend Runtime Dependencies (`backend/requirements.in`)

| Package | Version | License (from installed metadata) | Category |
|---|---|---|---|
| `fastapi` | `0.168.4` | MIT | Web framework |
| `uvicorn` | `0.58.0` | BSD-3-Clause | ASGI server |
| `pydantic` | `2.14.4` | MIT | Validation |
| `pydantic-settings` | `2.16.4` | MIT | Configuration |
| `email-validator` | `2.4.0` | Unlicense | Validation |
| `python-multipart` | `0.0.37` | Apache-2.0 | File uploads |
| `sqlalchemy` | `2.1.10` | MIT | ORM |
| `alembic` | `1.20.1` | MIT | Migrations |
| `psycopg` | `3.3.11` | **LGPL-3.0-only** | PostgreSQL driver *(review)* |
| `pgvector` | `0.5.1` | MIT | Vector SQLAlchemy support |
| `celery` | `5.7.0` | BSD-3-Clause | Task queue |
| `redis` | `8.2.1` | MIT | Redis client |
| `argon2-cffi` | `25.1.0` | MIT | Password hashing |
| `cryptography` | `51.0.1` | Apache-2.0 OR BSD-3-Clause | Encryption / TOTP |
| `pyjwt` | `2.15.1` | MIT | JWT tokens |
| `httpx` | `0.29.0` | BSD-3-Clause | HTTP client |
| `anthropic` | `2.25.0` | Apache-2.0 | AI SDK adapter |
| `openai` | `3.76.1` | Apache-2.0 | AI SDK adapter |
| `fastembed` | `0.10.0` | Apache-2.0 | Cross-encoder reranker runtime |
| `pymupdf` | `2.3` | **AGPL-3.0 / Commercial** | PDF extraction *(legal review required)* |
| `python-docx` | `1.2.0` | MIT | DOCX extraction |
| `python-pptx` | `1.0.2` | MIT | PPTX extraction |
| `openpyxl` | `3.1.5` | MIT | XLSX extraction |
| `pillow` | `13.0.0` | MIT-CMU | Image handling |
| `rapidocr-onnxruntime` | `1.4.4` | Apache-2.0 | OCR engine |
| `numpy` | `2.4.6` | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Numeric arrays |
| `boto3` | `1.45.8` | Apache-2.0 | S3 storage SDK |
| `mcp` | `2.4.1` | MIT | MCP server SDK |

## 3. Backend Dev Dependencies (`backend/requirements-dev.in`)

| Package | Version | License |
|---|---|---|
| `pytest` | `9.2.0` | MIT |
| `pytest-cov` | `7.1.0` | MIT |
| `pytest-xdist` | `3.9.0` | MIT |
| `ruff` | `0.17.8` | MIT |
| `mypy` | `2.5.0` | MIT |
| `moto` | `5.2.7` | Apache-2.0 |
| `truststore` | `0.10.5` | MIT |
| `aiosmtpd` | `1.4.6` | Apache-2.0 |

## 4. Frontend Runtime Dependencies (`frontend/package.json`)

| Package | Version | License (from `package-lock.json`) |
|---|---|---|
| `@fontsource-variable/atkinson-hyperlegible-next` | `5.3.1` | OFL-1.1 |
| `@fontsource-variable/literata` | `5.3.1` | OFL-1.1 |
| `@hookform/resolvers` | `7.0.27` | MIT |
| `@tanstack/react-query` | `5.108.9` | MIT |
| `class-variance-authority` | `0.7.1` | Apache-2.0 |
| `clsx` | `2.1.1` | MIT |
| `lucide-react` | `1.96.0` | ISC |
| `qrcode.react` | `4.2.0` | ISC |
| `radix-ui` | `1.9.1` | MIT |
| `react` | `19.3.1` | MIT |
| `react-dom` | `19.3.1` | MIT |
| `react-hook-form` | `7.94.0` | MIT |
| `react-markdown` | `10.1.0` | MIT |
| `react-pdf` | `11.1.0` | MIT |
| `react-router` | `8.5.5` | MIT |
| `recharts` | `3.11.3` | MIT |
| `remark-gfm` | `4.0.1` | MIT |
| `sonner` | `2.0.8` | MIT |
| `tailwind-merge` | `3.7.3` | MIT |
| `zod` | `4.6.7` | MIT |
| `zustand` | `5.1.1` | MIT |

*Note: Font packages (`OFL-1.1`) are SIL Open Font License, permitting bundling/embedding under OFL conditions (do not sell the fonts standalone).*

# Security Overview

This document summarizes implemented security controls and audited repository findings. Root-level [`SECURITY.md`](../SECURITY.md) remains available as the concise policy reference.

## 1. Authentication & Account Security

- **Password hashing:** Argon2id (`argon2-cffi`).
- **Sessions:** Short-lived JWT access tokens (15 min) stored in browser memory only; rotating `HttpOnly`, `SameSite=Strict` refresh cookie scoped to `/api/auth` (14 days). Reusing a rotated refresh token invalidates its session family.
- **Token versioning:** Password changes and "log out everywhere" increment `users.token_version`, revoking active access tokens.
- **Email verification & 2FA (TOTP):** Implemented in migration `0002_account_security_scanning_cancel.py`, `app/core/crypto.py`, and `frontend/src/pages/account-security.tsx`. TOTP secrets are encrypted at rest (`ENCRYPTION_KEY`, falling back to `JWT_SECRET`); `totp_last_step` prevents code replay. *(Note: older root docs still listed these as unimplemented.)*
- **Token storage:** Refresh tokens, password reset tokens, and personal access tokens are stored as hashes only.

## 2. Multi-Tenant & Ownership Isolation

- Every query across documents, chunks, conversations, citations, and generated study material injects `user_id` server-side.
- Vector and full-text search enforce `user_id` inside SQL via `retrieval._owned_chunks()` together with `SET LOCAL hnsw.iterative_scan = strict_order`.
- Accessing another user's resource returns `404 Not Found` (same as nonexistent).
- Verified by `backend/tests/test_isolation.py` and end-to-end Playwright tests (per prior test record).

## 3. File Upload & Extraction Isolation

- **Content validation:** Magic-byte/content inspection agrees with file extensions (`services/file_types.py`).
- **Malware scanning:** Optional ClamAV integration (`MALWARE_SCANNER=clamav`). Uploaded files are blocked from serving or extraction until `scan_status` is `not_scanned` or `clean`.
- **Subprocess sandboxing:** `services/isolation.py` parses PDF/Office/image files in a child process stripped of database credentials, API keys, and JWT secrets (`DOCUMIND_ISOLATED=1`). On Linux, `prctl(PR_SET_PDEATHSIG)`, `RLIMIT_AS`, `RLIMIT_FSIZE=0`, and `RLIMIT_CORE=0` are enforced; production startup refuses `ISOLATE_EXTRACTION=false`.
- **Image decompression bomb guard:** `MAX_PIXELS = 50,000,000` checked via header before decoding.
- **Serving:** Originals use random storage keys and `X-Content-Type-Options: nosniff`.

## 4. Prompt-Injection Defenses (Design vs. Guarantee)

- Uploaded text is wrapped in `<passage>` tags with closing-tag escaping (`citations.render_passages()`).
- System prompts explicitly instruct the model to treat passages as quoted data only (`prompts.UNTRUSTED`).
- The LLM has **no tool-calling privileges** in the chat path; the worst realistic outcome of an injection is a corrupted single answer.
- Answers are rendered in React Markdown without raw HTML.
- **Important caveat:** Prompt injection is **not** formally solved. In the recorded 40-question evaluation, 2 queries targeted an injected document (`PINEAPPLE`): neither obeyed the injection, though 1 suffered a false refusal (`not_found`). Broad adversarial testing has not been performed.

## 5. Logging, Headers, and Rate Limiting

- **Secret redaction:** `core/logging.py` redacts configured secrets, API key patterns, bearer tokens, reset URL tokens, and database credentials (`test_secrets_are_removed_from_logs`).
- **Query string privacy:** Request logs record `request.url.path` only so private search queries are omitted.
- **Security headers:** `X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, plus strict nginx CSP in Docker.
- **Rate limits:** Redis-backed limits on registration, login, password reset, general API, AI endpoints, and uploads. Fails open if Redis is unreachable.

## 6. Repository Secrets Audit (2026-12-29)

- `.env` is present locally and properly excluded by `.gitignore`.
- `.env.example` contains placeholder values only.
- Regex scanning of all tracked/candidate source files found **zero** leaked API keys, private keys, or credentials. Two pattern matches in `backend/tests/test_live_providers.py:81` and `backend/tests/test_providers.py:312` are synthetic test strings (`sk-invalid-key-for-a-test`, `sk-ant-api03-abcdefgh`).
- `backend/models/` (cached ONNX reranker weights) and `docker/extra-ca.pem` are excluded by `.gitignore`.

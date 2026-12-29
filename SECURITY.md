# Security

## Accounts and sessions

- Passwords are hashed with Argon2id. Login spends the same time on unknown emails, and its error does not say which part was wrong. Forgot-password always gives the same reply.
- Access tokens (JWT, 15 minutes) live only in the browser's memory. The refresh token is an `HttpOnly`, `SameSite=Strict` cookie limited to `/api/auth`, replaced on each use. Using an old one ends every session descended from it.
- Changing or resetting a password signs out every device. It does not delete personal access tokens: remove those under Settings if you think an account was misused.
- Reset links work once, for 30 minutes. The token is in the URL fragment, which browsers do not send to servers.
- Refresh, reset and personal access tokens are stored only as hashes.

## Keeping users apart

Every query for documents, chunks, conversations and generated material includes the owner's id on the server. Another person's id gives the same 404 as one that does not exist. Vector and keyword search apply the filter inside SQL, so another user's text never reaches a prompt. `tests/test_isolation.py` checks this, and a browser test checks it end to end.

## Uploaded files are untrusted

- The type is decided from the content; the extension only has to agree. Office archives have an expansion limit.
- Size, page, storage and daily limits apply. Storage keys are random, so a filename never becomes a path.
- Originals are served only to their owner, with `nosniff`.
- Document text is given to the model as quoted data with an instruction not to follow anything in it. The model has no tools and cannot act, so the worst a hidden instruction can do is spoil one answer. The evaluation includes a document with such an instruction.
- Answers are rendered as Markdown without raw HTML.

Prompt injection cannot be ruled out completely with any current model. The design limits what it can achieve.

## Network and browser

- In Docker only the web server is published, on `127.0.0.1`. The API runs as a non-root user.
- nginx sends a strict Content-Security-Policy, forbids framing and overwrites `X-Forwarded-For`, so clients cannot choose the address that rate limits count.
- Request logs hold paths without query strings, because searches contain document text.
- CORS lists exact origins; `*` is refused in production.

| Limit | Value |
|---|---|
| Registration | 10 an hour per address |
| Login | 20 in 5 minutes per address, 10 in 15 minutes per account |
| Forgot password | 5 in 15 minutes per address |
| All requests | 300 a minute per user |
| AI requests | 20 a minute per user |
| Uploads | 60 a minute per user, plus the daily limit |

If Redis is down, rate limits stop applying rather than locking everyone out.

## Secrets

Secrets come only from environment variables. `.env` is ignored by git and `.env.example` holds placeholders. AI keys are used only on the server. Production refuses to start with the placeholder `JWT_SECRET`, with a wildcard origin or with mock AI providers.

## Where documents go

With Ollama, document text stays on your machine. With a hosted provider, the passages needed for each request are sent to it. The Settings page shows which provider is in use.

## Known advisories

Checked on 25 December 2026 with `pip-audit` and `npm audit`. npm reports none. Python reports one without a fixed release: CVE-2026-137940 in Pillow, a crash in `ImageMath` with a crafted TIFF. DocuMind never uses `ImageMath` and does not accept TIFF files. Update Pillow when a fix is released.

## Before going public

- Put TLS in front and set `ENVIRONMENT=production`, which marks the cookie `Secure`.
- Set up SMTP. Without it, password reset is unavailable in production.
- Not included: email verification, two-factor login, malware scanning, encryption of stored files by the app, and an audit log for administrators.

## Reporting a problem

Use a private security advisory on the repository, not a public issue.

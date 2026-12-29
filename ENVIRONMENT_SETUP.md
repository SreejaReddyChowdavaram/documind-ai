# Environment setup

Copy the example and edit it. Never commit `.env`.

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # use the output as JWT_SECRET
```

## Required

| Variable | Meaning |
|---|---|
| `JWT_SECRET` | Signs access tokens; at least 32 characters |
| `POSTGRES_PASSWORD` | Password of the bundled database |
| `DATABASE_URL` | Must contain the same password. Used when the backend runs outside Docker |

## AI providers

| Setting | Local, free | Anthropic | OpenAI or compatible |
|---|---|---|---|
| `LLM_PROVIDER` | `ollama` | `anthropic` | `openai` |
| `LLM_MODEL` | `qwen3:4b-instruct-2507-q4_K_M` | `claude-opus-5-6` | a model your account offers |
| Key | none | `ANTHROPIC_API_KEY` | `OPENAI_API_KEY`, optionally `OPENAI_BASE_URL` |

Anthropic has no embedding model, so embeddings always use `ollama` or `openai`. Claude Opus 5.6 needs 30-day data retention on the Anthropic organisation. Only the local setup has been run against real models in this project; the hosted adapters are covered by tests with stubbed responses.

For the local setup:

```bash
ollama pull qwen3:4b-instruct-2507-q4_K_M
ollama pull bge-m3
```

`EMBEDDING_MODEL` must return 1,024 numbers. After changing it, reprocess every document and measure `MIN_SIMILARITY` and `SUPPORT_SIMILARITY` again with `python -m evals.run`: the values are specific to `bge-m3`.

## Optional

| Variable | Default | Meaning |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` enforces safe settings and JSON logs |
| `FRONTEND_URL`, `CORS_ORIGINS` | `http://localhost:5173` | Used in reset links and CORS |
| `REDIS_URL` | `redis://localhost:6379/0` | Queue and rate limits |
| `STORAGE_BACKEND` | `local` | `s3` needs `S3_BUCKET`; `S3_ENDPOINT_URL` supports R2 and MinIO |
| `RERANK_PROVIDER` | `cross-encoder` | `none` saves memory, with slightly different ranking |
| `OCR_PROVIDER` | `rapidocr` | `none` turns off reading of scanned pages |
| `MODEL_CACHE_DIR` | `./models` | Where the reranker is downloaded |
| `OLLAMA_CONTEXT_TOKENS` | `8192` | Lower it if the GPU runs out of memory |
| `AI_TIMEOUT_SECONDS` | `180` | Limit for one model call |
| `MAX_UPLOAD_MB` | `50` | Above 50, also set `MAX_BODY_SIZE` on the web container |
| `STORAGE_QUOTA_MB`, `DAILY_TOKEN_LIMIT`, `DAILY_UPLOAD_LIMIT` | `1024`, `2000000`, `100` | Per user |
| `LLM_INPUT_PRICE_PER_MTOK` and similar | `0` | Used to estimate cost in Analytics |
| `SMTP_*` | empty | Without it, development prints reset links to the API log |

## Docker only

| Variable | Default | Meaning |
|---|---|---|
| `DOCKER_FRONTEND_URL` | `http://localhost:8080` | Public address of the site |
| `DOCKER_OLLAMA_BASE_URL` | `http://host.docker.internal:11434` | Ollama on the host |
| `EXTRA_CA_FILE` | an empty file | A CA certificate, for builds behind antivirus or a proxy that inspects HTTPS |

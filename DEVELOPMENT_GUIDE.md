# Development guide

Needs Python 3.11 or later, Node 24, Docker and Ollama. Set up `.env` first: [ENVIRONMENT_SETUP.md](ENVIRONMENT_SETUP.md).

## Run from source

```bash
docker compose up -d db redis

cd backend
python -m venv .venv
.venv\Scripts\activate            # Linux and macOS: source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
alembic upgrade head
```

Then three terminals:

```bash
cd backend && uvicorn app.main:app --reload --port 8000
cd backend && celery -A app.worker.celery_app worker --pool=solo --loglevel=INFO
cd frontend && npm install && npm run dev
```

`--pool=solo` is needed on Windows. Elsewhere, use `--concurrency=2` instead. Open http://localhost:5173; API docs are at http://localhost:8000/api/docs.

The dev server and the containers can share the database, but not the queue: a containerised worker cannot read files stored by an API running on the host. Stop the other containers first with `docker compose stop api worker web`.

## Layout

```
backend/
  app/            see ARCHITECTURE.md
  migrations/     Alembic
  tests/          pytest, against a real PostgreSQL
  evals/          answer quality with real models
  mcp_server.py   lets an MCP client search and ask
frontend/
  src/api         generated types and the HTTP client
  src/components  shared parts; ui/ holds the basic controls
  src/pages       one file per page, loaded on demand
  src/lib         small pure functions
  src/stores      session and theme
  e2e/            Playwright
samples/          invented documents used by the browser tests
```

## Common changes

**An endpoint.** Schema in `app/schemas.py`, behaviour in `app/services`, route in `app/api`. Then regenerate the frontend's types:

```bash
cd backend && python -c "import json; from app.main import app; print(json.dumps(app.openapi(), indent=2))" > openapi.json
cd ../frontend && npm run gen:api
```

**A table or column.** Edit `app/db/models.py`, run `alembic revision --autogenerate`, read the result, apply it. Tests build their database from the migrations.

**An AI provider.** Implement the interface in `app/providers/base.py`, register it in `registry.py`, and add tests to `tests/test_providers.py`. If it speaks the OpenAI protocol, set `OPENAI_BASE_URL` instead.

**A prompt.** Edit `app/services/prompts.py`, then run `python -m evals.run` before and after. Unit tests cannot tell you whether a prompt became worse.

**A dependency.** Edit `requirements.in`, then:

```bash
uv pip compile --universal --python-version 3.11 requirements.in -o requirements.txt
```

## Conventions

- Comments explain why, not what.
- Routes contain no behaviour, and services do not import FastAPI.
- Raise the errors in `app/core/errors.py`; their messages are shown to people.
- Every query on user data takes `user_id`. Add a case to `tests/test_isolation.py` for each new resource.
- Do not hold a database session open during a model call.

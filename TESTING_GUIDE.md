# Testing guide

| Suite | Checks | Needs |
|---|---|---|
| Backend | API, permissions, extraction, search, citations, study material, providers | PostgreSQL with pgvector |
| Frontend | Forms, navigation, upload, chat, citations, error and empty states | Nothing; the network is simulated |
| Browser | Whole journeys through the running application | The stack and real models |
| Evaluation | Whether answers are correct, cited and declined when they should be | Real models |

## Backend

```bash
docker compose up -d db
cd backend
pytest -n 4                                  # one database per process
pytest tests/test_chat.py -k citation        # part of it
pytest -n 4 --cov=app --cov-report=term
ruff check . && ruff format --check . && mypy
```

The tests use a real PostgreSQL and build it with the migrations. AI models are replaced by deterministic stand-ins that copy text from the passages, so tests are repeatable and cost nothing. They say nothing about answer quality; that is what the evaluation is for.

## Frontend

```bash
cd frontend
npm test
npm run lint && npm run typecheck
```

## Browser

```bash
docker compose up -d --build
cd frontend
E2E_URL=http://localhost:8080 npm run e2e
```

On Windows PowerShell: `$env:E2E_URL="http://localhost:8080"; npm run e2e`

- Set `E2E_BROWSER=msedge` or `chrome` to use an installed browser. Otherwise run `npx playwright install chromium` once.
- Each test makes its own account and registration is limited to ten an hour per address, so set `RATE_LIMIT_ENABLED=false` in `.env` for a test run, and remove it afterwards.
- Tests that use the model run one at a time. On a machine with little free memory, do not run other suites next to them.

## Evaluation

```bash
cd backend
python -m evals.run               # everything
python -m evals.run --retrieval   # search only
```

It indexes six invented documents in a separate database and asks 40 questions: direct, reworded, about several documents, in Hindi and Telugu, about a document containing a hidden instruction, and 15 that the documents do not answer. Checks are fixed rules: expected facts, expected pages, refusals and quote support. No model grades another.

## Latest results

Run on 25 December 2026 on Windows 11, Core i7-13620H, RTX 3050 6 GB, with `qwen3:4b-instruct-2507-q4_K_M` and `bge-m3`.

| Suite | Result |
|---|---|
| Backend | 151 passed, 95% line coverage |
| Frontend | 24 passed |
| Browser, against the containers in Microsoft Edge | 15 passed |
| Ruff, mypy, ESLint, TypeScript | No findings |

### Evaluation

| Measure | Result |
|---|---|
| Answerable questions answered correctly | 24 of 25 |
| Unanswerable questions declined | 15 of 15 |
| Cited every expected page | 92% |
| Citations confirmed against the quoted text | 97% |

| Search | Right page first | In the first three | Mean reciprocal rank |
|---|---|---|---|
| Vector only | 0.76 | 1.00 | 0.87 |
| Vector and keywords | 0.68 | 1.00 | 0.83 |
| With reranking | 0.72 | 1.00 | 0.84 |

How to read this:

- **The set is small and invented.** It catches regressions. It does not predict accuracy on your documents.
- **The one failure is a wrong refusal.** "How many litres does the new water tank hold?" was declined although the text describes a "600 litre rainwater tank". Asked again, the model sometimes answers it. An earlier run of the first 33 questions had no failures, so expect a few points of variation.
- **Combining searches did not beat vector search here.** With six short documents every method finds the page within three results. Keyword search is kept for exact codes and names in larger libraries, but that benefit has not been measured.
- **Time per answer depends on power.** The median was 1.4 s in one run on mains power and 8 s in a run on a laptop that was charging from nearly empty with other programs open.

## Problems found by testing the real thing

Kept as examples of what unit tests alone had missed:

| Found by | Problem |
|---|---|
| Browser tests against the containers | nginx sent the PDF worker with the wrong type, so no PDF could be shown outside the development server |
| The same failure | An unreadable PDF replaced the entire page with an error |
| A slow GPU | A stopped answer vanished from the screen until the page was reloaded |
| A real MCP client | The MCP server did not start with the installed SDK version |
| Reading generated quizzes | Short pages were skipped, facts repeated, and one question contained an invented detail |
| Reading the web server's log | It recorded search text |

Each has been fixed, and all but the last have an automated test.

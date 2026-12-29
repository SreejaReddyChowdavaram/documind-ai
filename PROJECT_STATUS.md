# Project status

Last updated: 25 December 2026.

## Starting point

There was no existing application: the project was built from an empty folder. Python 3.11, Node 24, Docker and an RTX 3050 with 6 GB of memory were available, which is why the default models are ones that fit that GPU.

## Phases

| Phase | State |
|---|---|
| 0 Inspection and decisions | Done |
| 1 Foundation: accounts, database, API | Done |
| 2 Document management | Done |
| 3 Extraction, OCR, chunking, background work | Done |
| 4 Embeddings and vector search | Done |
| 5 Chat with citations | Done |
| 6 Summaries, comparison, quizzes, flashcards | Done |
| 7 Hybrid search, reranking, query rewriting, languages, study packs, MCP, evaluation, quotas | Done |
| 8 Testing | Done; results in [TESTING_GUIDE.md](TESTING_GUIDE.md) |
| 9 Docker and CI | Images built and run locally. The CI workflow is written but has never run |
| 10 Final review | Done |

## Implemented and verified by running it

- Every page, against the containers and real local models: registration, login, reset, home, library, collections, viewer, chat with one or many documents, summaries, comparison, study, quiz, flashcards, analytics, profile, settings, help, legal pages.
- Extraction of PDF, DOCX, PPTX, XLSX, CSV, TXT and images, including OCR of a scanned page.
- Hybrid search, reranking, query rewriting, citation checks and refusals, measured with real models.
- Isolation between users, in backend tests and in a browser.
- The MCP server, with a real MCP client over stdio.
- Docker Compose: build, migrations, health checks, restart after Docker itself was stopped.

## Implemented, not fully verified

| Part | What was checked | What was not |
|---|---|---|
| Anthropic and OpenAI adapters | Requests, streaming and errors, with stubbed responses | A real call |
| S3 storage | Against an emulator | A real bucket |
| Reset email | Link creation, expiry, use; printed link in development | Sending through a real SMTP server |
| GitHub Actions | The same commands pass locally | The workflow itself |
| Languages | Hindi and Telugu questions and answers on a small sample | Quality judged by native readers; scanned Indian scripts |
| Load | Nothing beyond a few users | Many users at once |

## Needs something from you

- `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` for hosted models.
- SMTP details for password reset in production.
- A server, domain and TLS for public access.

## Not implemented

Email verification, two-factor login, social login, sharing between users, an administrator area, malware scanning, billing.

## Decisions

Recorded with their costs in [ARCHITECTURE.md](ARCHITECTURE.md#decisions-and-their-costs).

## Known problems

- One local model answers one request at a time. A question asked while a summary is being written waits for it.
- A laptop on battery ran the model at about a third of its usual speed; a five-question quiz took two minutes instead of under one.
- With a local 4B model, a flashcard can still contain a mild generalisation that the document does not state. The quoted source is shown with every item.
- Answers in another language than the document are often marked "check this" although they are right.
- Complex tables in PDFs can lose their structure.
- OCR reads Latin and Chinese scripts. Scanned Hindi or Telugu pages are not read correctly. Digital text in those languages works.
- Quizzes can contain fewer questions than requested, because questions without support in the source are dropped.

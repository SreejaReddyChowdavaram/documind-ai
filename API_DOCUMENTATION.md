# API

Interactive reference: `/api/docs` on a running server. Machine-readable: [backend/openapi.json](backend/openapi.json).

All paths start with `/api`. Bodies are JSON unless noted.

## Signing in

`POST /api/auth/login` returns an access token and sets the refresh cookie.

```bash
curl -c cookies.txt http://localhost:8080/api/auth/login \
  -H 'Content-Type: application/json' -d '{"email":"you@example.com","password":"..."}'
# {"access_token":"...","user":{...}}
```

Send `Authorization: Bearer <token>` with every other request. After 15 minutes, `POST /api/auth/refresh` with the cookie returns a new one.

For scripts and MCP clients, create a personal access token (`dm_...`) under Settings. It can only read documents, search and ask with `/chat/ask`; every other endpoint answers 401.

## Errors

```json
{ "error": { "code": "invalid_input", "message": "This file is empty.", "details": null } }
```

`message` can be shown to people. `details.fields` lists problems per field for invalid input.

| Status | Codes |
|---|---|
| 401 | `unauthorized`, `invalid_credentials` |
| 404 | `not_found`, also for things that belong to someone else |
| 409 | `conflict`, `email_taken` |
| 413 | `file_too_large` |
| 422 | `invalid_input`, `wrong_password`, `invalid_reset_token` |
| 429 | `rate_limited`, with a `Retry-After` header |
| 503 | `service_unavailable`, `ai_unavailable` |

Lists take `limit` (1 to 100) and `offset`, and return `{ "items": [], "total": 0, "limit": 20, "offset": 0 }`.

## Accounts

| Method | Path | |
|---|---|---|
| POST | `/auth/register` | `name`, `email`, `password`. Signs in as well |
| POST | `/auth/login` | |
| POST | `/auth/refresh` | Uses and replaces the cookie |
| POST | `/auth/logout` | |
| POST | `/auth/forgot-password` | Same reply whether or not the account exists |
| POST | `/auth/reset-password` | `token`, `password` |
| POST | `/auth/change-password` | Signs out all other devices |
| GET, PATCH | `/users/me` | Name and answer language |
| POST | `/users/me/delete` | Needs the password. Permanent |
| GET, POST | `/users/me/tokens` | The token itself is returned only once |
| DELETE | `/users/me/tokens/{id}` | |

## Documents

| Method | Path | |
|---|---|---|
| POST | `/documents/upload` | Multipart field `file`. Returns 202; poll the document |
| GET | `/documents` | Filters: `search`, `status`, `file_type`, `tag`, `collection_id`, `sort` |
| GET | `/documents/search?q=` | Passages by meaning and keywords. `document_id` can be repeated |
| GET | `/documents/tags` | |
| GET, PATCH, DELETE | `/documents/{id}` | |
| POST | `/documents/{id}/reprocess` | |
| GET | `/documents/{id}/pages` | Extracted text by page, slide, section or rows |
| GET | `/documents/{id}/sections` | |
| GET | `/documents/{id}/file` | The original |

`status` goes from `queued` to `processing` to `completed` or `failed`. A failure has a readable `error_message`.

```bash
curl http://localhost:8080/api/documents/upload -H "Authorization: Bearer $TOKEN" -F "file=@report.pdf"
```

## Collections

`GET` and `POST /collections`; `GET`, `PUT` and `DELETE /collections/{id}`; `POST /collections/{id}/documents`; `DELETE /collections/{id}/documents/{document_id}`. Deleting a collection keeps its documents.

## Chat

| Method | Path | |
|---|---|---|
| POST | `/chat/ask` | One question, complete answer |
| POST | `/chat/{conversation_id}` | Streams the answer |
| GET, POST | `/conversations` | `document_ids` limits it to those documents; empty means the whole library |
| GET, PATCH, DELETE | `/conversations/{id}` | |

```bash
curl http://localhost:8080/api/chat/ask -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -d '{"question":"How many days of annual leave do employees get?"}'
```

```json
{
  "role": "assistant",
  "content": "Employees receive 25 days of paid annual leave each calendar year [1].",
  "outcome": "answered",
  "citations": [
    { "marker": 1, "document_title": "Leave Policy 2025", "page_number": 2, "label": "Page 2",
      "quote": "Employees receive 25 days of paid annual leave each calendar year.",
      "supported": true, "support_score": 1.0 }
  ]
}
```

`outcome` is `answered`, `not_found` (the documents do not cover it) or `unverified` (no source could be tied to the answer, or it was stopped). Markers are search ranks, so they need not start at 1. `supported: false` means the cited passage does not clearly back the sentence.

The stream is Server-Sent Events, one JSON object per `data:` line:

| `type` | Contains |
|---|---|
| `question` | `message`: the saved question |
| `status` | `text`: what is happening |
| `token` | `text`: the next piece |
| `done` | `message`: the final answer with checked citations. Replace the streamed text with it |
| `error` | `code`, `message` |

Closing the connection stops the answer and saves what was written.

## Summaries, comparison and study material

Each `POST` returns 202 with `status: "queued"`; poll the item.

| Path | Body |
|---|---|
| `/summaries` | `document_ids`, `kind`, `length`, `language`, `focus` |
| `/quizzes` | `document_id`, `kind` (`mcq` or `open`), `difficulty`, `count`, `section` |
| `/flashcards` | `document_id`, `difficulty`, `count`, `section` |
| `/study/packs` | `document_id`, `difficulty`. Makes a summary, quiz, questions and flashcards |

- One document: `kind` is `short`, `detailed`, `chapters`, `bullets`, `concepts`, `definitions`, `executive`, `academic`, `revision` or `explanation`.
- Several: `combined`, `compare`, `common`, `differences` or `conflicts`.
- All four support `GET` (list), `GET /{id}` and `DELETE /{id}`. The first three have `POST /{id}/retry` for failed items.
- `POST /quizzes/{id}/attempts` scores answers on the server. Correct answers are not sent before that.
- `POST /flashcards/cards/{id}/review` takes `knew_it` and sets the next review date.
- `GET /study/progress` returns scores over time and cards due.

## Insights and system

| Path | |
|---|---|
| `GET /analytics/dashboard` | Totals for the home page |
| `GET /analytics?days=30` | Usage over time, answer outcomes, most used documents |
| `GET /analytics/activity` | Recent activity |
| `GET /usage` | Tokens, estimated cost and what remains of the limits |
| `GET /health` | Public. 503 when the database is down |
| `GET /info` | Public. Upload limit and the AI provider in use |

## MCP

`backend/mcp_server.py` offers `list_documents`, `search_documents` and `ask` to MCP clients such as Claude Desktop. It needs Python with `mcp` and `httpx`:

```json
{
  "mcpServers": {
    "documind": {
      "command": "python",
      "args": ["/path/to/documind-ai/backend/mcp_server.py"],
      "env": { "DOCUMIND_URL": "http://localhost:8080", "DOCUMIND_TOKEN": "dm_..." }
    }
  }
}
```

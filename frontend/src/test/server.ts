import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import * as data from "./data";

export const failure = (status: number, code: string, message: string) =>
  HttpResponse.json({ error: { code, message, details: null } }, { status });

export const guest = http.post("/api/auth/refresh", () => failure(401, "unauthenticated", "Log in to continue."));

/** A signed-in person with one document. Tests replace only the answers they are about. */
export const server = setupServer(
  http.post("/api/auth/refresh", () => HttpResponse.json(data.session)),
  http.get("/api/info", () => HttpResponse.json(data.info)),
  http.get("/api/analytics/dashboard", () => HttpResponse.json(data.dashboard())),
  http.get("/api/documents", () => HttpResponse.json(data.paged([data.doc()]))),
  http.get("/api/documents/tags", () => HttpResponse.json([])),
  http.get("/api/documents/d1", () => HttpResponse.json(data.doc())),
  http.get("/api/documents/d1/pages", ({ request }) => {
    const offset = Number(new URL(request.url).searchParams.get("offset"));
    const text = "Annual leave\n\nEmployees receive 25 days of annual\nleave. Ask your manager first.";
    return HttpResponse.json({
      items: [{ position: offset + 1, label: `Section ${offset + 1}`, page_number: null, ocr: false, text }],
      total: 2,
      limit: 1,
      offset,
    });
  }),
  http.get("/api/collections", () => HttpResponse.json([])),
  http.get("/api/conversations", () => HttpResponse.json(data.paged([data.conversation()]))),
  http.get("/api/conversations/c1", () => HttpResponse.json(data.conversation([data.question, data.message()]))),
);

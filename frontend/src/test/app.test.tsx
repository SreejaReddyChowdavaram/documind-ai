import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { delay, http, HttpResponse } from "msw";
import { expect, test } from "vitest";
import * as data from "./data";
import { open } from "./render";
import { failure, server } from "./server";
import { screenWidth } from "./setup";

const stream = (...events: object[]) =>
  new HttpResponse(events.map((e) => `data: ${JSON.stringify(e)}\n\n`).join(""), { headers: { "Content-Type": "text/event-stream" } });

/** The question box, once the chat behind it has loaded. */
async function questionBox() {
  await waitFor(() => expect(screen.getByLabelText("Your question")).toBeEnabled());
  return screen.getByLabelText("Your question");
}

test("the dashboard shows the numbers the server sent", async () => {
  open("/dashboard");
  expect(await screen.findByRole("link", { name: "Leave Policy" })).toHaveAttribute("href", "/library/d1");
  expect(screen.getByText("Questions asked").nextSibling).toHaveTextContent("17");
  expect(screen.getByRole("meter", { name: "Storage" })).toHaveAttribute("aria-valuetext", "4.1 KB of 1.0 GB");
});

test("a new account is asked for its first document", async () => {
  server.use(http.get("/api/analytics/dashboard", () => HttpResponse.json(data.dashboard({ documents_total: 0, recent_documents: [] }))));
  open("/dashboard");
  expect(await screen.findByText(/Start by adding a document/)).toBeVisible();
});

test("a failed request explains itself and can be retried", async () => {
  server.use(http.get("/api/analytics/dashboard", () => failure(503, "unavailable", "The database is not responding."), { once: true }));
  const { user } = open("/dashboard");
  expect(await screen.findByText("The database is not responding.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: /try again/i }));
  expect(await screen.findByRole("link", { name: "Leave Policy" })).toBeVisible();
});

test("the menu leads to every section", async () => {
  const { user } = open("/dashboard");
  const menu = await screen.findByRole("navigation", { name: "Main" });
  const names = within(menu).getAllByRole("link").map((link) => link.textContent.trim());
  expect(names).toEqual(expect.arrayContaining(["Home", "Library", "Collections", "Chat", "Summaries", "Compare", "Study", "Analytics"]));
  await user.click(within(menu).getByRole("link", { name: "Collections" }));
  expect(await screen.findByRole("heading", { level: 1, name: "Collections" })).toBeVisible();
});

test("on a phone the menu opens from a button and closes after a choice", async () => {
  screenWidth.value = 390;
  const { user } = open("/dashboard");
  await user.click(await screen.findByRole("button", { name: "Open menu" }));
  const sheet = await screen.findByRole("dialog", { name: "Menu" });
  await user.click(within(sheet).getByRole("link", { name: "Collections" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Menu" })).not.toBeInTheDocument());
});

test("a failed document shows why and can be tried again", async () => {
  let retried = false;
  server.use(
    http.get("/api/documents", () => HttpResponse.json(data.paged([data.doc({ status: "failed", error_message: "This PDF needs a password." })]))),
    http.post("/api/documents/d1/reprocess", () => {
      retried = true;
      return HttpResponse.json(data.doc({ status: "queued" }), { status: 202 });
    }),
  );
  const { user } = open("/library");
  expect(await screen.findByText("This PDF needs a password.")).toBeVisible();
  await user.click(screen.getByRole("button", { name: /try again/i }));
  await waitFor(() => expect(retried).toBe(true));
});

test("uploading sends the file and refuses types that can't be read", async () => {
  const received: string[] = [];
  server.use(
    http.post("/api/documents/upload", async ({ request }) => {
      received.push(/filename="([^"]+)"/.exec(await request.text())![1]!);
      return HttpResponse.json(data.doc({ status: "queued" }), { status: 202 });
    }),
  );
  const { user } = open("/library");
  await user.click(await screen.findByRole("button", { name: "Add documents" }));
  const dialog = await screen.findByRole("dialog", { name: "Add documents" });
  const input = dialog.querySelector<HTMLInputElement>("input[type=file]")!;
  fireEvent.change(input, { target: { files: [new File(["hello"], "notes.txt"), new File(["x"], "setup.exe")] } });
  expect(await within(dialog).findByLabelText("Uploaded")).toBeInTheDocument();
  expect(within(dialog).getByText("setup.exe")).toBeVisible();
  expect(received).toEqual(["notes.txt"]);
});

test("deleting asks first", async () => {
  let deleted = false;
  server.use(
    http.delete("/api/documents/d1", () => {
      deleted = true;
      return new HttpResponse(null, { status: 204 });
    }),
  );
  const { user } = open("/library");
  await user.click(await screen.findByRole("button", { name: /Actions for Leave Policy/ }));
  await user.click(await screen.findByRole("menuitem", { name: /Delete/ }));
  const dialog = await screen.findByRole("alertdialog");
  expect(deleted).toBe(false);
  await user.click(within(dialog).getByRole("button", { name: /Delete/ }));
  await waitFor(() => expect(deleted).toBe(true));
});

test("an answer arrives, is numbered in reading order, and opens the cited passage", async () => {
  let asked: unknown;
  let answered = false;
  server.use(
    http.get("/api/conversations/c1", () => HttpResponse.json(data.conversation(answered ? [data.question, data.message()] : []))),
    http.post("/api/chat/c1", async ({ request }) => {
      asked = await request.json();
      answered = true;
      return stream(
        { type: "question", message: data.question },
        { type: "status", text: "Searching" },
        { type: "token", text: "You get 25 " },
        { type: "token", text: "days [3]." },
        { type: "done", message: data.message() },
      );
    }),
  );
  const { user } = open("/chat/c1");
  await user.type(await questionBox(), "How much leave do I get?{Enter}");
  const answer = await screen.findByRole("article", { name: "Answer" });
  expect(asked).toEqual({ question: "How much leave do I get?" });
  expect(answer).toHaveTextContent("You get 25 days 1");

  await user.click(within(answer).getByRole("button", { name: /^Source 1/ }));
  const source = await screen.findByRole("complementary", { name: "Source" });
  expect(await within(source).findByText(/Employees receive 25 days/)).toBeVisible();
  expect(within(source).getByLabelText("Section number")).toHaveValue("2");
});

test("a weak citation is flagged before the reader relies on it", async () => {
  server.use(
    http.get("/api/conversations/c1", () =>
      HttpResponse.json(data.conversation([data.question, data.message({ citations: [data.citation({ marker: 3, supported: false })] })])),
    ),
  );
  const { user } = open("/chat/c1");
  await user.click(await screen.findByText(/check this/));
  expect(await screen.findByText(/doesn't clearly support the claim/)).toBeVisible();
});

test("a question that fails can be asked again without retyping", async () => {
  server.use(
    http.get("/api/conversations/c1", () => HttpResponse.json(data.conversation([]))),
    http.post("/api/chat/c1", () => stream({ type: "error", code: "ai_unavailable", message: "The AI model is not running." })),
  );
  const { user } = open("/chat/c1");
  await user.type(await questionBox(), "How much leave?{Enter}");
  expect(await screen.findByRole("alert")).toHaveTextContent("The AI model is not running.");
  expect(screen.getByRole("button", { name: /try again|ask again/i })).toBeVisible();
});

test("an expired access token is renewed once for simultaneous requests", async () => {
  let refreshes = 0;
  const first = new Set<string>();
  const expireOnce = (body: object) => async ({ request }: { request: Request }) => {
    await delay(5);
    if (first.has(request.url)) return HttpResponse.json(body);
    first.add(request.url);
    return failure(401, "unauthenticated", "Expired.");
  };
  server.use(
    http.post("/api/auth/refresh", async () => {
      refreshes += 1;
      await delay(20);
      return HttpResponse.json(data.session);
    }),
    http.get("/api/documents", expireOnce(data.paged([data.doc()]))),
    http.get("/api/documents/tags", expireOnce([])),
    http.get("/api/collections", expireOnce([])),
  );
  open("/library");
  expect(await screen.findByRole("link", { name: "Leave Policy" })).toBeVisible();
  // One when the application opened, one shared by the three rejected requests.
  await waitFor(() => expect(refreshes).toBe(2));
});

test("an unknown address says so", async () => {
  open("/nowhere");
  expect(await screen.findByRole("heading", { name: "There's no page here" })).toBeVisible();
});

test("a stopped answer stays on screen until the server has saved it", async () => {
  let loads = 0;
  const partial = data.message({ id: "m9", content: "Employees receive 25", outcome: "unverified", stopped: true, citations: [] });
  const asked = { ...data.question, id: "m8", content: "How much leave?" };
  server.use(
    http.get("/api/conversations/c1", () => {
      loads += 1;
      // A slow server: the first look after stopping comes too early.
      return HttpResponse.json(data.conversation(loads === 1 ? [] : loads < 4 ? [asked] : [asked, partial]));
    }),
    http.post("/api/chat/c1", ({ request }) => {
      const body = new ReadableStream({
        start(controller) {
          const write = (event: object) => controller.enqueue(new TextEncoder().encode(`data: ${JSON.stringify(event)}\n\n`));
          write({ type: "question", message: asked });
          write({ type: "token", text: "Employees receive 25" });
          request.signal.addEventListener("abort", () => controller.error(new DOMException("Aborted", "AbortError")));
        },
      });
      return new HttpResponse(body, { headers: { "Content-Type": "text/event-stream" } });
    }),
  );
  const { user } = open("/chat/c1");
  await user.type(await questionBox(), "How much leave?{Enter}");
  await screen.findByText(/Employees receive 25/);
  await user.click(screen.getByRole("button", { name: "Stop" }));
  await waitFor(() => expect(loads).toBeGreaterThan(1));
  expect(screen.getByText(/Employees receive 25/)).toBeInTheDocument();
  expect(await screen.findByText(/You stopped this answer/, {}, { timeout: 8000 })).toBeInTheDocument();
  expect(screen.getAllByText(/Employees receive 25/)).toHaveLength(1);
});

import { useState, type ReactNode } from "react";
import { useInfo } from "@/api/queries";
import { PageBody, useTitle } from "@/components/layout";
import { EmptyState, PageHeader } from "@/components/ui/feedback";
import { Input } from "@/components/ui/form";
import { useSession } from "@/stores/session";

interface Topic {
  id: string;
  title: string;
  /** Extra words to find the topic by. */
  words: string;
  body: ReactNode;
}

const mcpConfig = (origin: string) => `{
  "mcpServers": {
    "documind": {
      "command": "python",
      "args": ["C:/path/to/documind-ai/backend/mcp_server.py"],
      "env": {
        "DOCUMIND_URL": "${origin}",
        "DOCUMIND_TOKEN": "paste your token here"
      }
    }
  }
}`;

export default function Help() {
  useTitle("Help");
  const info = useInfo();
  const signedIn = useSession((state) => state.status === "ready");
  const [search, setSearch] = useState("");
  const max = info.data?.max_upload_mb ?? 50;

  const topics: Topic[] = [
    {
      id: "start",
      title: "Getting started",
      words: "first begin upload add drag drop",
      body: (
        <ol>
          <li>Open Library and choose Add documents.</li>
          <li>Wait for the document to show as ready. Short files take seconds; long or scanned ones take minutes.</li>
          <li>Open it and choose Ask about it, or type a question on the home page to search everything you have.</li>
          <li>Select a numbered flag in the answer to see the passage behind it.</li>
        </ol>
      ),
    },
    {
      id: "files",
      title: "Files you can add",
      words: "types formats pdf word excel powerpoint image scan ocr size limit password",
      body: (
        <>
          <p>
            PDF, Word (.docx), PowerPoint (.pptx), Excel (.xlsx), CSV, plain text, PNG and JPG, up to {max} MB each. Old formats
            such as .doc need to be saved as the newer type first.
          </p>
          <p>
            Text in scans and photos is read automatically when it is printed clearly. Handwriting and low-quality scans often
            come out wrong. Pages read this way are labelled. PDFs that need a password can't be opened: remove the password
            first.
          </p>
        </>
      ),
    },
    {
      id: "ask",
      title: "Asking good questions",
      words: "chat question follow-up scope whole library multiple documents language hindi telugu",
      body: (
        <>
          <p>
            Ask one thing at a time and use names or terms from the document where you can. "What notice period does the lease
            require?" works better than "Tell me about the lease".
          </p>
          <p>
            Follow-up questions such as "And for the second one?" work within a chat. Use the button at the top right of a chat to
            choose which documents it looks in. You can ask in a different language from the document, and set a fixed answer
            language in Settings.
          </p>
        </>
      ),
    },
    {
      id: "flags",
      title: "What the flags mean",
      words: "citation source reference page number verify check wrong trust warning",
      body: (
        <>
          <p>
            Each flag marks a passage used in the answer. Its colour belongs to the document, so two colours in one answer mean two
            documents. PDFs and slides show page or slide numbers. Word files have no fixed pages, so you see the section instead.
          </p>
          <p>
            "Check this" means the closest passage doesn't clearly support the claim, for example because a figure differs. Read
            the page before you rely on it.
          </p>
        </>
      ),
    },
    {
      id: "not-found",
      title: "When it can't find an answer",
      words: "couldn't find information missing refuse not enough",
      body: (
        <>
          <p>
            You're told so when no passage answers the question, because a guess would look the same as a fact. If you know the
            answer is there, try the document's own wording, check that the right documents are selected, or open the page as Text
            to see whether it was read correctly.
          </p>
        </>
      ),
    },
    {
      id: "summaries",
      title: "Summaries and comparisons",
      words: "summary compare differences contradictions explain concept download print",
      body: (
        <p>
          Choose a format, length and language. "Focus on" limits the text to one topic. The first summary of a long document takes a
          few minutes because every part is read; later ones for the same document are much faster. You can copy, download or print
          the result.
        </p>
      ),
    },
    {
      id: "study",
      title: "Quizzes and flashcards",
      words: "study pack practice questions review due spaced repetition exam",
      body: (
        <p>
          Questions are made only from the document, and ones its text doesn't support are dropped, so you may get fewer than you
          asked for. Flashcards you know come back after longer and longer gaps; ones you miss return the next time.
        </p>
      ),
    },
    {
      id: "failed",
      title: "A document failed",
      words: "error problem processing stuck retry waiting",
      body: (
        <p>
          The reason is shown under the document's title. Choose Try again after fixing it. A document that stays on "Waiting"
          for more than a few minutes means the processing service isn't running; tell whoever runs the server.
        </p>
      ),
    },
    {
      id: "assistant",
      title: "Connect an AI assistant (MCP)",
      words: "claude desktop token api integration mcp",
      body: (
        <>
          <p>
            Assistants that support the Model Context Protocol can search and question your library. Create an access token in
            Settings, then add this to the assistant's configuration and correct the path:
          </p>
          <pre>
            <code>{mcpConfig(window.location.origin)}</code>
          </pre>
          <p>
            It can list, search and ask. It can't change or delete anything. What it reads is sent to whichever AI the assistant
            uses. Delete the token to end its access.
          </p>
        </>
      ),
    },
  ];
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const found = topics.filter((t) => words.every((w) => `${t.title} ${t.words}`.toLowerCase().includes(w)));

  return (
    <PageBody className="max-w-5xl">
      <PageHeader title="Help">
        {signedIn ? "How to get reliable answers from your documents." : "How DocuMind works, before or after you create an account."}
      </PageHeader>
      <Input type="search" aria-label="Search help" placeholder="Search help" className="max-w-md" value={search} onChange={(event) => setSearch(event.target.value)} />
      {found.length === 0 ? (
        <div className="mt-8">
          <EmptyState title="No help topic matches">Try a single word, such as upload, citation or quiz.</EmptyState>
        </div>
      ) : (
        <div className="mt-8 grid gap-10 md:grid-cols-[14rem_1fr]">
          <nav aria-label="Help topics" className="max-md:hidden">
            <ul className="sticky top-8 space-y-2">
              {found.map((topic) => (
                <li key={topic.id}>
                  <a href={`#${topic.id}`} className="rounded text-muted hover:text-ink hover:underline">
                    {topic.title}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
          <div className="min-w-0 space-y-12">
            {found.map((topic) => (
              <section key={topic.id} id={topic.id} className="scroll-mt-20">
                <h2 className="text-2xl font-semibold">{topic.title}</h2>
                <div className="reading mt-3 max-w-2xl">{topic.body}</div>
              </section>
            ))}
          </div>
        </div>
      )}
    </PageBody>
  );
}

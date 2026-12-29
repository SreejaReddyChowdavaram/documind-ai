import { useState } from "react";
import { Link } from "react-router";
import { CitationMark, Flag } from "@/components/flag";
import { useTitle } from "@/components/layout";
import { Button } from "@/components/ui/button";
import type { Citation } from "@/api/types";
import { cn } from "@/lib/utils";

/* The demo uses invented documents and written-out answers. It is labelled as an example on the page. */

interface DemoPage {
  document: string;
  id: string;
  page: number;
  heading: string;
  before: string;
  quote: string;
  after: string;
}

const REACTOR = { document: "Bioreactor Report", id: "demo-reactor" };
const POLICY_23 = { document: "Leave Policy 2023", id: "policy-2023" };
const POLICY_25 = { document: "Leave Policy 2025", id: "demo-policy-25" };

const EXAMPLES: { question: string; answer: (string | number)[]; pages: DemoPage[] }[] = [
  {
    question: "Why was a batch lost in May?",
    answer: ["Yeast got into Vessel B through a worn gasket on the transfer valve", 0, ". The gasket is now replaced every 90 days", 0, "."],
    pages: [
      {
        ...REACTOR,
        page: 5,
        heading: "Contamination incident",
        before: "On 4 May a batch in Vessel B was lost after yeast contamination. ",
        quote: "The cause was a worn gasket on the transfer valve. The gasket is now replaced every 90 days.",
        after: " No other batches were affected, and production resumed on 11 May.",
      },
    ],
  },
  {
    question: "How did annual leave change?",
    answer: ["It went from 21 days in the 2023 policy", 0, " to 25 days in the 2025 policy", 1, "."],
    pages: [
      {
        ...POLICY_23,
        page: 2,
        heading: "Annual leave",
        before: "",
        quote: "Permanent employees receive 21 days of paid annual leave each calendar year.",
        after: " Up to 5 unused days may be carried into the next year and must be used before 31 March.",
      },
      {
        ...POLICY_25,
        page: 2,
        heading: "Annual leave",
        before: "",
        quote: "Employees receive 25 days of paid annual leave each calendar year.",
        after: " Up to 8 unused days may be carried over and must be used before 30 June.",
      },
    ],
  },
  {
    question: "What does the plant manager earn?",
    answer: ["I couldn't find enough information about this in the selected documents. Try rephrasing the question, or add a document that covers it."],
    pages: [],
  },
];

function Demo() {
  const [example, setExample] = useState(0);
  const [open, setOpen] = useState(0);
  const { question, answer, pages } = EXAMPLES[example]!;
  const page = pages[open];
  return (
    <section aria-label="Example" className="mx-auto max-w-6xl px-4 sm:px-8">
      <div className="grid overflow-hidden rounded-2xl border bg-paper lg:grid-cols-[1fr_1.05fr]">
        <div className="flex flex-col gap-6 p-5 sm:p-8">
          <div className="flex flex-wrap gap-2" role="group" aria-label="Example questions">
            {EXAMPLES.map((item, index) => (
              <button
                key={item.question}
                type="button"
                aria-pressed={index === example}
                onClick={() => {
                  setExample(index);
                  setOpen(0);
                }}
                className={cn(
                  "rounded-full border border-edge/60 px-4 py-2 text-left text-sm hover:bg-sunken",
                  index === example && "border-brand bg-brand-soft font-medium text-brand hover:bg-brand-soft",
                )}
              >
                {item.question}
              </button>
            ))}
          </div>
          <div aria-live="polite" className="flex-1">
            <h2 className="text-xl font-semibold">{question}</h2>
            <p className="reading mt-3">
              {answer.map((part, index) =>
                typeof part === "string" ? (
                  <span key={index}>{part}</span>
                ) : (
                  <CitationMark
                    key={index}
                    marker={part + 1}
                    active={part === open}
                    citation={
                      { document_id: pages[part]!.id, document_title: pages[part]!.document, label: `Page ${pages[part]!.page}` } as Citation
                    }
                    onOpen={() => setOpen(part)}
                  />
                ),
              )}
            </p>
          </div>
          <p className="text-sm text-muted">
            An example with invented documents. {pages.length > 1 ? "Select a numbered flag to see its page." : ""}
          </p>
        </div>
        <div className="relative min-h-80 bg-sunken p-5 sm:p-8">
          {page ? (
            <article key={page.id} className="h-full bg-white px-6 pt-6 pb-10 text-[#16233b] shadow-md sm:px-9">
              <Flag documentId={page.id} className="-ml-6 text-ink sm:-ml-9">
                {page.document}, page {page.page}
              </Flag>
              <h3 className="mt-6 font-reading text-2xl font-semibold">{page.heading}</h3>
              <p className="mt-3 font-reading text-lg leading-loose">
                {page.before}
                <mark className="!bg-[#ffe27a] !text-[#16233b]">{page.quote}</mark>
                {page.after}
              </p>
            </article>
          ) : (
            <div className="grid h-full place-items-center text-center">
              <p className="max-w-xs text-lg text-muted">
                No page answers this, so DocuMind says so. It doesn't guess.
              </p>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

const USES = [
  {
    title: "Ask across everything",
    text: "Put a question to one file or your whole library. Follow-up questions keep their context, and you can ask in Hindi, Telugu or several other languages about documents written in English.",
  },
  {
    title: "Compare two versions",
    text: "Pick up to eight documents and get a table of what they share, where they differ and which figures contradict each other.",
  },
  {
    title: "Turn long reports into short ones",
    text: "Ten formats, from an executive summary to revision notes. Each point still links to the page it came from.",
  },
  {
    title: "Study from your own notes",
    text: "Make quizzes and flashcards from a chapter. Wrong answers show the passage to reread, and flashcards return when you're due to review them.",
  },
];

export function Landing() {
  useTitle("");
  return (
    <>
      <section className="mx-auto max-w-6xl px-4 pt-10 pb-10 sm:px-8 sm:pt-16">
        <h1 className="max-w-4xl text-4xl leading-[1.08] font-semibold tracking-tight sm:text-6xl">
          Ask your documents a question. See the page that answers it.
        </h1>
        <div className="mt-7 flex flex-wrap items-center gap-x-8 gap-y-5">
          <p className="max-w-xl text-lg text-muted">
            Upload PDFs, Word files, slides, spreadsheets or scans. Every answer is written from them and flagged to the
            exact passage, so you can check it yourself.
          </p>
          <Button asChild size="lg">
            <Link to="/register">Create a free account</Link>
          </Button>
        </div>
      </section>

      <Demo />

      <section className="mx-auto max-w-6xl px-4 py-20 sm:px-8">
        <h2 className="text-3xl font-semibold">What you can do with it</h2>
        <dl className="mt-8 grid gap-x-16 gap-y-10 md:grid-cols-2">
          {USES.map((use) => (
            <div key={use.title}>
              <dt className="text-xl font-semibold">{use.title}</dt>
              <dd className="mt-2 text-muted">{use.text}</dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="border-t bg-paper">
        <div className="mx-auto grid max-w-6xl gap-x-16 gap-y-8 px-4 py-16 sm:px-8 md:grid-cols-[1fr_1.4fr]">
          <h2 className="text-3xl font-semibold">How answers are checked</h2>
          <ol className="list-decimal space-y-4 pl-5 text-lg marker:font-semibold marker:text-brand">
            <li>Your question is matched to passages by meaning and by exact words.</li>
            <li>The answer is written from those passages only, with a flag on each claim.</li>
            <li>Each claim is compared with the passage it cites, including its figures. Weak matches are marked for you to check.</li>
            <li>If nothing relevant is found, you're told that instead.</li>
          </ol>
        </div>
      </section>

      <section className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-6 px-4 py-16 sm:px-8">
        <h2 className="max-w-xl text-3xl font-semibold">Start with one document you know well, and test it.</h2>
        <Button asChild size="lg">
          <Link to="/register">Create a free account</Link>
        </Button>
      </section>
    </>
  );
}

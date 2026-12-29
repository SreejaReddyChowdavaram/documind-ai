import { useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router";
import { api } from "@/api/client";
import { useAction, useDecks, usePacks, useQuizzes, useSections, useStudyProgress } from "@/api/queries";
import type { Deck, DeckInput, Difficulty, DocRef, Pack, PackInput, Quiz, QuizInput } from "@/api/types";
import { DocumentPicker } from "@/components/document-picker";
import { FileFlag } from "@/components/flag";
import { DeleteJob, JobRow } from "@/components/job";
import { PageBody, useTitle } from "@/components/layout";
import { Button } from "@/components/ui/button";
import { EmptyState, ErrorState, LoadingRows, PageHeader, StatusBadge } from "@/components/ui/feedback";
import { Field, Segmented, Select } from "@/components/ui/form";
import { DIFFICULTIES } from "@/lib/kinds";
import { plural, timeAgo } from "@/lib/utils";

type Kind = "pack" | "mcq" | "cards" | "open";

const KINDS: { value: Kind; label: string; hint: string; action: string }[] = [
  { value: "pack", label: "Study pack", hint: "Revision notes, key concepts, definitions, a quiz, practice questions and flashcards together.", action: "Create study pack" },
  { value: "mcq", label: "Quiz", hint: "Multiple choice, marked for you.", action: "Create quiz" },
  { value: "cards", label: "Flashcards", hint: "Cards return when they're due for review.", action: "Create flashcards" },
  { value: "open", label: "Practice questions", hint: "Exam-style questions with model answers.", action: "Create questions" },
];

const TABS = [
  { value: "packs", label: "Packs" },
  { value: "quizzes", label: "Quizzes and questions" },
  { value: "cards", label: "Flashcards" },
] as const;
type Tab = (typeof TABS)[number]["value"];

export default function Study() {
  useTitle("Study");
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((t) => t.value === params.get("show"))?.value ?? "packs") as Tab;
  return (
    <PageBody>
      <PageHeader title="Study">Turn a document into something you can practise with. Every item shows the passage it came from.</PageHeader>
      <Progress />
      <div className="grid gap-x-10 gap-y-12 lg:grid-cols-[22rem_1fr]">
        <StudyForm />
        <section aria-label="Your study material">
          <Segmented label="Show" value={tab} onChange={(show) => setParams({ show }, { replace: true })} options={[...TABS]} />
          <div className="mt-3">{tab === "packs" ? <Packs /> : tab === "quizzes" ? <Quizzes /> : <Decks />}</div>
        </section>
      </div>
    </PageBody>
  );
}

function Progress() {
  const { data } = useStudyProgress();
  if (!data || (!data.quizzes_completed && !data.cards_reviewed)) return null;
  const facts: [string, string][] = [
    ["Quizzes taken", String(data.quizzes_completed)],
    ["Average score", data.average_score === null ? "None yet" : `${Math.round(data.average_score)}%`],
    ["Cards mastered", String(data.cards_mastered)],
    ["Cards due now", String(data.cards_due)],
  ];
  return (
    <dl className="mb-9 grid grid-cols-2 gap-x-8 gap-y-4 border-y py-4 sm:grid-cols-4">
      {facts.map(([term, value]) => (
        <div key={term}>
          <dt className="text-sm text-muted">{term}</dt>
          <dd className="text-2xl font-semibold">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

function StudyForm() {
  const navigate = useNavigate();
  const given = (useLocation().state as { document?: DocRef } | null)?.document;
  const [documents, setDocuments] = useState<DocRef[]>(given ? [given] : []);
  const [kind, setKind] = useState<Kind>("pack");
  const [difficulty, setDifficulty] = useState<Difficulty>("intermediate");
  const [count, setCount] = useState(10);
  const [section, setSection] = useState("");
  const document = documents[0];
  const sections = useSections(document?.id);
  const chosen = KINDS.find((k) => k.value === kind)!;
  const create = useAction(
    async (): Promise<string> => {
      const base = { document_id: document!.id, difficulty };
      const detail = { ...base, count, section: section || null };
      if (kind === "pack") return `/study/packs/${(await api<Pack>("/study/packs", { json: base satisfies PackInput })).id}`;
      if (kind === "cards") return `/study/flashcards/${(await api<Deck>("/flashcards", { json: detail satisfies DeckInput })).id}`;
      return `/study/quizzes/${(await api<Quiz>("/quizzes", { json: { ...detail, kind } satisfies QuizInput })).id}`;
    },
    { refresh: [["packs"], ["quizzes"], ["decks"]], onSuccess: (path) => void navigate(path) },
  );
  return (
    <form
      className="space-y-5"
      onSubmit={(event) => {
        event.preventDefault();
        create.mutate();
      }}
    >
      <DocumentPicker
        label="Document"
        max={1}
        selected={documents}
        onChange={(next) => {
          setDocuments(next);
          setSection("");
        }}
      />
      <Field label="What to make" hint={chosen.hint}>
        <Select value={kind} onChange={(event) => setKind(event.target.value as Kind)}>
          {KINDS.map((k) => (
            <option key={k.value} value={k.value}>
              {k.label}
            </option>
          ))}
        </Select>
      </Field>
      <div>
        <p className="mb-1.5 text-sm font-medium">Level</p>
        <Segmented label="Level" value={difficulty} onChange={setDifficulty} options={DIFFICULTIES} />
      </div>
      {kind !== "pack" && (
        <>
          {Boolean(sections.data?.length) && (
            <Field label="Part of the document">
              <Select value={section} onChange={(event) => setSection(event.target.value)}>
                <option value="">All of it</option>
                {sections.data?.map((name) => <option key={name}>{name}</option>)}
              </Select>
            </Field>
          )}
          <Field label="How many" hint="You may get fewer: items the text doesn't support are left out.">
            <Select value={count} onChange={(event) => setCount(Number(event.target.value))}>
              {[5, 10, 15, 20, 30].map((n) => (
                <option key={n}>{n}</option>
              ))}
            </Select>
          </Field>
        </>
      )}
      <Button type="submit" className="w-full" busy={create.isPending} disabled={!document}>
        {chosen.action}
      </Button>
    </form>
  );
}

const NothingYet = ({ children }: { children: string }) => (
  <div className="mt-4">
    <EmptyState title="Nothing here yet">{children}</EmptyState>
  </div>
);

function Packs() {
  const packs = usePacks();
  if (packs.isError) return <ErrorState error={packs.error} onRetry={() => void packs.refetch()} />;
  if (packs.isPending) return <LoadingRows />;
  if (!packs.data.length) return <NothingYet>A study pack makes everything for one document in a single step.</NothingYet>;
  return (
    <ul className="divide-y">
      {packs.data.map((pack) => {
        const parts = [...pack.summaries, ...pack.quizzes, ...pack.decks];
        const ready = parts.filter((p) => p.status === "completed").length;
        return (
          <li key={pack.id} className="flex items-center gap-3 py-3.5">
            <FileFlag document={pack.document} />
            <div className="min-w-0 flex-1">
              <Link to={`/study/packs/${pack.id}`} className="block truncate rounded font-semibold hover:underline">
                {pack.document.title}
              </Link>
              <p className="flex flex-wrap gap-x-4 text-sm text-muted">
                <span>
                  {ready} of {parts.length} parts ready
                </span>
                <span className="capitalize">{pack.difficulty}</span>
                <span>{timeAgo(pack.created_at)}</span>
              </p>
            </div>
            {parts.some((p) => p.status === "failed") && <StatusBadge status="failed" />}
            <DeleteJob job={{ id: pack.id, title: `Study pack for ${pack.document.title}` }} path="/study/packs" refresh={[["packs"], ["quizzes"], ["decks"], ["summaries"]]} />
          </li>
        );
      })}
    </ul>
  );
}

function Quizzes() {
  const quizzes = useQuizzes();
  if (quizzes.isError) return <ErrorState error={quizzes.error} onRetry={() => void quizzes.refetch()} />;
  if (quizzes.isPending) return <LoadingRows />;
  if (!quizzes.data.items.length) return <NothingYet>Quizzes and practice questions you create are kept here.</NothingYet>;
  return (
    <ul className="divide-y">
      {quizzes.data.items.map((quiz) => (
        <JobRow
          key={quiz.id}
          job={quiz}
          to={`/study/quizzes/${quiz.id}`}
          path="/quizzes"
          refresh={[["quizzes"]]}
          detail={
            <>
              <span>{plural(quiz.question_count, "question")}</span>
              <span className="capitalize">{quiz.difficulty}</span>
              {quiz.best_score !== null && <span>Best score {quiz.best_score}%</span>}
            </>
          }
        />
      ))}
    </ul>
  );
}

function Decks() {
  const decks = useDecks();
  if (decks.isError) return <ErrorState error={decks.error} onRetry={() => void decks.refetch()} />;
  if (decks.isPending) return <LoadingRows />;
  if (!decks.data.items.length) return <NothingYet>Flashcards you create are kept here, with how many are due.</NothingYet>;
  return (
    <ul className="divide-y">
      {decks.data.items.map((deck) => (
        <JobRow
          key={deck.id}
          job={deck}
          to={`/study/flashcards/${deck.id}`}
          path="/flashcards"
          refresh={[["decks"]]}
          detail={
            <>
              <span>{plural(deck.card_count, "card")}</span>
              <span>{deck.due_count} due</span>
              <span>{deck.mastered_count} mastered</span>
            </>
          }
        />
      ))}
    </ul>
  );
}

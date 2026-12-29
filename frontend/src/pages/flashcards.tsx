import { ArrowLeft, RotateCcw } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "@/api/client";
import { useAction, useDeck } from "@/api/queries";
import type { Card, DeckDetail } from "@/api/types";
import { Flag } from "@/components/flag";
import { JobState } from "@/components/job";
import { PageBody, useTitle } from "@/components/layout";
import { SourceQuote } from "@/components/source-quote";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingRows, ProgressBar } from "@/components/ui/feedback";
import { formatDate, plural } from "@/lib/utils";

export default function DeckPage() {
  const { id = "" } = useParams();
  const query = useDeck(id);
  const deck = query.data;
  useTitle(deck?.title ?? "Flashcards");
  return (
    <PageBody className="max-w-3xl">
      <Button asChild look="quiet" size="sm" className="-ml-3">
        <Link to="/study?show=cards">
          <ArrowLeft /> All flashcards
        </Link>
      </Button>
      {query.isError ? (
        <ErrorState error={query.error} />
      ) : !deck ? (
        <LoadingRows className="mt-4" />
      ) : (
        <>
          <h1 className="mt-3 text-3xl font-semibold wrap-anywhere">{deck.title}</h1>
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-muted">
            <Flag documentId={deck.document.id} className="text-ink">
              {deck.document.title}
            </Flag>
            <span className="capitalize">{deck.difficulty}</span>
            {deck.status === "completed" && (
              <span>
                {plural(deck.card_count, "card")}, {deck.mastered_count} mastered
              </span>
            )}
          </div>
          <div className="mt-8">
            {deck.status === "completed" ? <Review key={deck.id} deck={deck} /> : <JobState job={deck} path="/flashcards" refresh={[["decks"]]} />}
          </div>
        </>
      )}
    </PageBody>
  );
}

const dueNow = (cards: Card[]) => cards.filter((card) => new Date(card.due_at) <= new Date());

function Review({ deck }: { deck: DeckDetail }) {
  // Fixed when the session starts, so cards answered now do not change the queue underneath the reader.
  const [queue, setQueue] = useState<Card[]>(() => dueNow(deck.cards));
  const [index, setIndex] = useState(0);
  const [turned, setTurned] = useState(false);
  const [knew, setKnew] = useState(0);
  const card = queue[index];

  const answer = useAction(
    (knew_it: boolean) => api<Card>(`/flashcards/cards/${card!.id}/review`, { json: { knew_it } }),
    {
      refresh: [["decks"], ["study-progress"]],
      onSuccess: (_, knewIt) => {
        if (knewIt) setKnew(knew + 1);
        setTurned(false);
        setIndex(index + 1);
      },
    },
  );
  const { mutate, isPending } = answer;

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!card || isPending || (event.target as HTMLElement).closest("a, button, input, textarea, [role=dialog]")) return;
      if (event.key === " ") {
        event.preventDefault();
        setTurned((value) => !value);
      } else if (turned && event.key === "1") mutate(false);
      else if (turned && event.key === "2") mutate(true);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [card, isPending, mutate, turned]);

  const next = useMemo(
    () => deck.cards.map((c) => c.due_at).sort().find((due) => new Date(due) > new Date()),
    [deck.cards],
  );
  const start = (cards: Card[]) => {
    setQueue(cards);
    setIndex(0);
    setKnew(0);
    setTurned(false);
  };

  if (!card)
    return (
      <div className="rounded-xl bg-paper px-6 py-10 text-center">
        <h2 className="text-2xl font-semibold">{queue.length ? `You knew ${knew} of ${queue.length}` : "No cards are due"}</h2>
        <p className="mt-2 text-muted">{next ? `The next review is on ${formatDate(next)}.` : "Come back when cards are due."}</p>
        <Button look="outline" className="mt-5" onClick={() => start(deck.cards)}>
          <RotateCcw /> Go through all {deck.cards.length} anyway
        </Button>
      </div>
    );

  return (
    <>
      <div className="flex items-center gap-4">
        <ProgressBar value={Math.round((index / queue.length) * 100)} label="Cards reviewed" className="flex-1" />
        <span className="text-sm text-muted">
          Card {index + 1} of {queue.length}
        </span>
      </div>
      <article className="mt-5 flex min-h-72 flex-col justify-center rounded-xl border bg-paper px-6 py-10 text-center sm:px-12">
        <h2 className="font-reading text-2xl leading-snug">{card.front}</h2>
        <div aria-live="polite">
          {turned && (
            <div className="mt-7 border-t pt-7">
              <p className="font-reading text-xl leading-relaxed">{card.back}</p>
              <div className="mt-7 text-left text-sm">
                <SourceQuote documentId={deck.document.id} title={deck.document.title} source={card} />
              </div>
            </div>
          )}
        </div>
      </article>
      <div className="mt-5 flex flex-wrap justify-center gap-3">
        {turned ? (
          <>
            <Button look="outline" size="lg" disabled={isPending} onClick={() => mutate(false)}>
              Didn't know it
            </Button>
            <Button size="lg" disabled={isPending} onClick={() => mutate(true)}>
              Knew it
            </Button>
          </>
        ) : (
          <Button size="lg" onClick={() => setTurned(true)}>
            Show answer
          </Button>
        )}
      </div>
      <p className="mt-4 text-center text-sm text-muted max-sm:hidden">Keyboard: Space turns the card, 1 for didn't know, 2 for knew it.</p>
    </>
  );
}

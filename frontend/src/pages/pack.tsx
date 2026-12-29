import { ArrowLeft } from "lucide-react";
import { Link, useNavigate, useParams } from "react-router";
import { usePack } from "@/api/queries";
import { FileFlag } from "@/components/flag";
import { DeleteJob, JobRow } from "@/components/job";
import { PageBody, useTitle } from "@/components/layout";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingRows } from "@/components/ui/feedback";
import { plural } from "@/lib/utils";

const REFRESH = [["packs"], ["quizzes"], ["decks"], ["summaries"]];

export default function PackPage() {
  const { id = "" } = useParams();
  const query = usePack(id);
  const navigate = useNavigate();
  const pack = query.data;
  useTitle(pack ? `Study pack: ${pack.document.title}` : "Study pack");
  return (
    <PageBody className="max-w-3xl">
      <Button asChild look="quiet" size="sm" className="-ml-3">
        <Link to="/study">
          <ArrowLeft /> All study packs
        </Link>
      </Button>
      {query.isError ? (
        <ErrorState error={query.error} />
      ) : !pack ? (
        <LoadingRows className="mt-4" />
      ) : (
        <>
          <div className="mt-4 flex items-start gap-4">
            <FileFlag document={pack.document} />
            <div className="min-w-0 flex-1">
              <h1 className="text-3xl font-semibold wrap-anywhere">Study pack: {pack.document.title}</h1>
              <p className="mt-1 text-muted">
                <span className="capitalize">{pack.difficulty}</span> level. Read the notes first, then test yourself.
              </p>
            </div>
            <DeleteJob job={{ id: pack.id, title: `Study pack for ${pack.document.title}` }} path="/study/packs" refresh={REFRESH} onDeleted={() => void navigate("/study")} />
          </div>
          <ul className="mt-6 divide-y border-t">
            {pack.summaries.map((summary) => (
              <JobRow key={summary.id} job={summary} to={`/summaries/${summary.id}`} path="/summaries" refresh={REFRESH} />
            ))}
            {pack.decks.map((deck) => (
              <JobRow key={deck.id} job={deck} to={`/study/flashcards/${deck.id}`} path="/flashcards" refresh={REFRESH} detail={<span>{plural(deck.card_count, "card")}</span>} />
            ))}
            {pack.quizzes.map((quiz) => (
              <JobRow key={quiz.id} job={quiz} to={`/study/quizzes/${quiz.id}`} path="/quizzes" refresh={REFRESH} detail={<span>{plural(quiz.question_count, "question")}</span>} />
            ))}
          </ul>
        </>
      )}
    </PageBody>
  );
}

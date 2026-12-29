import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Check, X } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router";
import { api } from "@/api/client";
import { useAction, useQuiz } from "@/api/queries";
import type { AnsweredQuestion, AttemptResult, Question, QuizDetail } from "@/api/types";
import { Flag } from "@/components/flag";
import { JobState } from "@/components/job";
import { PageBody, useTitle } from "@/components/layout";
import { SourceQuote } from "@/components/source-quote";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingRows, ProgressBar } from "@/components/ui/feedback";
import { cn, plural } from "@/lib/utils";

export default function QuizPage() {
  const { id = "" } = useParams();
  const query = useQuiz(id);
  const quiz = query.data;
  useTitle(quiz?.title ?? "Quiz");
  return (
    <PageBody className="max-w-3xl">
      <Button asChild look="quiet" size="sm" className="-ml-3">
        <Link to="/study?show=quizzes">
          <ArrowLeft /> All quizzes
        </Link>
      </Button>
      {query.isError ? (
        <ErrorState error={query.error} />
      ) : !quiz ? (
        <LoadingRows className="mt-4" />
      ) : (
        <>
          <h1 className="mt-3 text-3xl font-semibold wrap-anywhere">{quiz.title}</h1>
          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-muted">
            <Flag documentId={quiz.document.id} className="text-ink">
              {quiz.document.title}
            </Flag>
            <span className="capitalize">{quiz.difficulty}</span>
            {quiz.status === "completed" && <span>{plural(quiz.question_count, "question")}</span>}
            {quiz.best_score !== null && <span>Best score {quiz.best_score}%</span>}
          </div>
          <div className="mt-8">
            {quiz.status !== "completed" ? (
              <JobState job={quiz} path="/quizzes" refresh={[["quizzes"]]} />
            ) : quiz.kind === "open" ? (
              <OpenQuestions quiz={quiz} />
            ) : (
              <MultipleChoice quiz={quiz} />
            )}
          </div>
        </>
      )}
    </PageBody>
  );
}

function MultipleChoice({ quiz }: { quiz: QuizDetail }) {
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [result, setResult] = useState<AttemptResult | null>(null);
  const client = useQueryClient();
  const submit = useAction(() => api<AttemptResult>(`/quizzes/${quiz.id}/attempts`, { json: { answers } }), {
    refresh: [["quizzes"], ["study-progress"]],
    onSuccess: (data) => {
      setResult(data);
      window.scrollTo({ top: 0, behavior: "smooth" });
    },
  });
  const done = Object.keys(answers).length;
  const total = quiz.questions.length;

  if (result)
    return (
      <>
        <div role="status" className="rounded-xl bg-paper px-6 py-6">
          <p className="text-3xl font-semibold">
            {result.score} of {result.total} right
          </p>
          <p className="mt-1 text-muted">
            {result.score === result.total ? "Every answer was correct." : "Reread the passages below the ones you missed, then try again."}
          </p>
          <Button
            className="mt-4"
            look="outline"
            onClick={() => {
              setAnswers({});
              setResult(null);
              void client.invalidateQueries({ queryKey: ["quizzes", quiz.id] });
            }}
          >
            Take it again
          </Button>
        </div>
        <ol className="mt-8 space-y-10">
          {result.questions.map((question, index) => (
            <li key={question.id}>
              <Marked question={question} number={index + 1} chosen={result.answers[question.id]} quiz={quiz} />
            </li>
          ))}
        </ol>
      </>
    );

  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        submit.mutate();
      }}
    >
      <ol className="space-y-9">
        {quiz.questions.map((question, index) => (
          <li key={question.id}>
            <fieldset>
              <legend className="text-lg font-semibold">
                {index + 1}. {question.question}
              </legend>
              <div className="mt-3 space-y-2">
                {question.options?.map((option, choice) => (
                  <label
                    key={choice}
                    className="flex cursor-pointer items-start gap-3 rounded-lg border border-edge/60 bg-paper px-4 py-3 has-checked:border-brand has-checked:bg-brand-soft has-focus-visible:outline-2 has-focus-visible:outline-brand"
                  >
                    <input
                      type="radio"
                      name={question.id}
                      checked={answers[question.id] === choice}
                      onChange={() => setAnswers({ ...answers, [question.id]: choice })}
                      className="mt-1 size-4 accent-(--brand)"
                    />
                    {option}
                  </label>
                ))}
              </div>
            </fieldset>
          </li>
        ))}
      </ol>
      <div className="sticky bottom-0 mt-10 flex items-center gap-5 border-t bg-desk py-4">
        <ProgressBar value={Math.round((done / total) * 100)} label="Questions answered" className="flex-1" />
        <span className="text-sm text-muted">
          {done} of {total} answered
        </span>
        <Button type="submit" busy={submit.isPending} disabled={done === 0}>
          Check answers
        </Button>
      </div>
    </form>
  );
}

function Marked({ question, number, chosen, quiz }: { question: AnsweredQuestion; number: number; chosen?: number; quiz: QuizDetail }) {
  return (
    <article>
      <h2 className="text-lg font-semibold">
        {number}. {question.question}
      </h2>
      <ul className="mt-3 space-y-2">
        {question.options?.map((option, index) => {
          const right = index === question.correct_index;
          const wrong = index === chosen && !right;
          return (
            <li
              key={index}
              className={cn(
                "flex items-start gap-3 rounded-lg border px-4 py-3",
                right && "border-good bg-good-soft",
                wrong && "border-bad bg-bad-soft",
              )}
            >
              <span className="mt-0.5 grid size-5 shrink-0 place-items-center">
                {right && <Check className="size-5 text-good" aria-hidden />}
                {wrong && <X className="size-5 text-bad" aria-hidden />}
              </span>
              <span>
                {option}
                {right && <span className="sr-only"> (correct answer)</span>}
                {wrong && <span className="sr-only"> (your answer, incorrect)</span>}
              </span>
            </li>
          );
        })}
      </ul>
      {chosen === undefined && <p className="mt-2 text-muted">You didn't answer this one.</p>}
      <p className="mt-3">{question.answer}</p>
      <div className="mt-3">
        <SourceQuote documentId={quiz.document.id} title={quiz.document.title} source={question} />
      </div>
    </article>
  );
}

const hasAnswer = (question: Question): question is AnsweredQuestion => "answer" in question;

function OpenQuestions({ quiz }: { quiz: QuizDetail }) {
  return (
    <>
      <p className="text-muted">Write or say your answer first, then compare it with the model answer.</p>
      <ol className="mt-6 divide-y">
        {quiz.questions.filter(hasAnswer).map((question, index) => (
          <li key={question.id} className="py-6">
            <h2 className="text-lg font-semibold">
              {index + 1}. {question.question}
            </h2>
            <details className="mt-3">
              <summary className="cursor-pointer rounded font-medium text-brand">Model answer</summary>
              <p className="reading mt-3">{question.answer}</p>
              <div className="mt-4">
                <SourceQuote documentId={quiz.document.id} title={quiz.document.title} source={question} />
              </div>
            </details>
          </li>
        ))}
      </ol>
    </>
  );
}

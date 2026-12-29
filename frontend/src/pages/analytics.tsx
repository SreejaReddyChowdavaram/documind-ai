import { useState } from "react";
import { Link } from "react-router";
import { useAnalytics, useStudyProgress, useUsage } from "@/api/queries";
import type { Analytics as Data, Usage } from "@/api/types";
import { DailyChart, Meter, RankedBars } from "@/components/chart";
import { PageBody, useTitle } from "@/components/layout";
import { ErrorState, LoadingRows, PageHeader } from "@/components/ui/feedback";
import { Segmented } from "@/components/ui/form";
import { compactNumber, flagColor, formatBytes, formatNumber, plural } from "@/lib/utils";

export default function Analytics() {
  useTitle("Analytics");
  const [days, setDays] = useState<"7" | "30" | "90">("30");
  const analytics = useAnalytics(Number(days));
  const usage = useUsage(Number(days));
  return (
    <PageBody>
      <PageHeader
        title="Analytics"
        actions={
          <Segmented
            label="Period"
            value={days}
            onChange={setDays}
            options={[
              { value: "7", label: "7 days" },
              { value: "30", label: "30 days" },
              { value: "90", label: "90 days" },
            ]}
          />
        }
      />
      {analytics.isError ? (
        <ErrorState error={analytics.error} onRetry={() => void analytics.refetch()} />
      ) : !analytics.data ? (
        <LoadingRows />
      ) : (
        <Activity data={analytics.data} />
      )}
      {usage.isError ? (
        <div className="mt-10">
          <ErrorState error={usage.error} onRetry={() => void usage.refetch()} />
        </div>
      ) : (
        usage.data && <AIUsage data={usage.data} />
      )}
    </PageBody>
  );
}

const panel = "min-w-0 rounded-xl bg-paper p-5 sm:p-6";
const daily = (points: { day: string; count: number }[]) => points.map((p) => ({ day: p.day, value: p.count }));

function Activity({ data }: { data: Data }) {
  const study = useStudyProgress();
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <div className={panel}>
        <DailyChart title="Questions asked" unit="questions" data={daily(data.questions)} />
      </div>
      <div className={panel}>
        <DailyChart title="Documents added" unit="documents" data={daily(data.uploads)} color="var(--flag-leaf)" />
      </div>
      <section className={panel}>
        <h2 className="font-semibold">How questions ended</h2>
        <Outcomes data={data} />
      </section>
      <section className={panel}>
        <h2 className="font-semibold">Most cited documents</h2>
        {data.top_documents.length ? (
          <div className="mt-4">
            <RankedBars
              rows={data.top_documents.map((d) => ({
                key: d.id,
                value: d.citations,
                color: flagColor(d.id),
                note: plural(d.citations, "citation"),
                label: (
                  <Link className="hover:underline" to={`/library/${d.id}`}>
                    {d.title}
                  </Link>
                ),
              }))}
            />
          </div>
        ) : (
          <p className="mt-4 text-muted">Documents appear here once answers cite them.</p>
        )}
      </section>
      <section className={panel}>
        <h2 className="font-semibold">Storage by file type</h2>
        {data.file_types.length ? (
          <div className="mt-4">
            <RankedBars
              color="var(--flag-violet)"
              rows={data.file_types.map((t) => ({
                key: t.file_type,
                label: `${t.file_type.toUpperCase()}, ${plural(t.count, "file")}`,
                value: t.bytes,
                note: formatBytes(t.bytes),
              }))}
            />
          </div>
        ) : (
          <p className="mt-4 text-muted">You have no documents yet.</p>
        )}
      </section>
      <section className={panel}>
        <h2 className="font-semibold">Study</h2>
        {study.data && (
          <>
            <dl className="mt-3 grid grid-cols-[1fr_auto] gap-y-1.5">
              {(
                [
                  ["Quizzes taken", formatNumber(study.data.quizzes_completed)],
                  ["Average score", study.data.average_score === null ? "None yet" : `${Math.round(study.data.average_score)}%`],
                  ["Cards reviewed", formatNumber(study.data.cards_reviewed)],
                  ["Cards mastered", formatNumber(study.data.cards_mastered)],
                ] as const
              ).map(([term, value]) => (
                <div key={term} className="contents">
                  <dt className="text-muted">{term}</dt>
                  <dd className="text-right font-semibold">{value}</dd>
                </div>
              ))}
            </dl>
            {study.data.recent_scores.length > 0 && (
              <div className="mt-5">
                <h3 className="mb-3 text-sm font-medium text-muted">Recent quiz scores</h3>
                <RankedBars
                  color="var(--flag-teal)"
                  rows={study.data.recent_scores.slice(-5).map((s) => ({
                    key: s.created_at,
                    label: s.quiz_title,
                    value: s.percent,
                    note: `${s.percent}%`,
                  }))}
                />
              </div>
            )}
          </>
        )}
      </section>
    </div>
  );
}

function Outcomes({ data }: { data: Data }) {
  const { answered, not_found, unverified } = data.outcomes;
  const parts = [
    { name: "Answered with sources", value: answered, color: "var(--good)" },
    { name: "Not found in documents", value: not_found, color: "var(--edge)" },
    { name: "Answered without a source", value: unverified, color: "var(--warn)" },
  ];
  const total = answered + not_found + unverified;
  if (!total) return <p className="mt-4 text-muted">Ask a question to see how often your documents have the answer.</p>;
  const facts = [
    data.average_answer_seconds !== null && ["Average time to answer", `${data.average_answer_seconds.toFixed(1)} s`],
    data.supported_citation_rate !== null && ["Citations that passed the check", `${Math.round(data.supported_citation_rate * 100)}%`],
  ].filter((f): f is string[] => Boolean(f));
  return (
    <>
      <div aria-hidden className="mt-4 flex h-2 gap-0.5 overflow-hidden rounded-full">
        {parts.filter((p) => p.value).map((p) => (
          <div key={p.name} style={{ flexGrow: p.value, background: p.color }} title={`${p.name}: ${p.value}`} />
        ))}
      </div>
      <dl className="mt-4 grid grid-cols-[1fr_auto] gap-y-1.5">
        {parts.map((p) => (
          <div key={p.name} className="contents">
            <dt className="flex items-center gap-2">
              <span aria-hidden className="size-2.5 rounded-full" style={{ background: p.color }} /> {p.name}
            </dt>
            <dd className="text-right">
              {p.value} <span className="text-muted">({Math.round((p.value / total) * 100)}%)</span>
            </dd>
          </div>
        ))}
        {facts.map(([term, value], index) => (
          <div key={term} className="contents">
            <dt className={index === 0 ? "mt-3 text-muted" : "text-muted"}>{term}</dt>
            <dd className={index === 0 ? "mt-3 text-right" : "text-right"}>{value}</dd>
          </div>
        ))}
      </dl>
    </>
  );
}

const OPERATIONS: Record<string, string> = {
  index: "Making documents searchable",
  search: "Searching",
  rewrite: "Understanding follow-ups",
  chat: "Answering questions",
  verify: "Checking sources",
  notes: "Reading long documents",
  summary: "Writing summaries",
  quiz: "Writing quizzes",
  flashcards: "Writing flashcards",
  study_check: "Checking study material",
};

function AIUsage({ data }: { data: Usage }) {
  return (
    <section aria-labelledby="usage" className="mt-14">
      <h2 id="usage" className="text-2xl font-semibold">
        AI usage
      </h2>
      <div className="mt-5 grid gap-5 lg:grid-cols-2">
        <div className={panel}>
          <DailyChart title="Tokens" unit="tokens" color="var(--flag-coral)" data={data.daily.map((d) => ({ day: d.day, value: d.tokens }))} />
        </div>
        <div className={`${panel} space-y-5`}>
          <h3 className="font-semibold">Limits</h3>
          <Meter label="Tokens today" used={data.tokens_today} limit={data.daily_token_limit} format={compactNumber} />
          <Meter label="Uploads today" used={data.uploads_today} limit={data.daily_upload_limit} format={formatNumber} />
          <Meter label="Storage" used={data.storage_bytes} limit={data.storage_limit_bytes} format={formatBytes} />
          <p className="text-sm text-muted">Daily limits reset at midnight UTC.</p>
        </div>
      </div>
      {data.operations.length > 0 && (
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- lets the keyboard scroll a wide table
        <div className={`${panel} mt-5 overflow-x-auto`} tabIndex={0} role="region" aria-label="AI usage by task">
          <table className="w-full min-w-[36rem]">
            <thead>
              <tr className="border-b text-left text-sm text-muted">
                <th className="py-2 pr-4 font-medium">Task</th>
                {["Calls", "Failed", "Tokens read", "Tokens written", "Average time", ...(data.cost_usd ? ["Cost"] : [])].map((h) => (
                  <th key={h} className="py-2 pl-4 text-right font-medium">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {data.operations.map((o) => (
                <tr key={o.operation} className="border-b last:border-0">
                  <td className="py-2 pr-4">{OPERATIONS[o.operation] ?? o.operation}</td>
                  <td className="py-2 pl-4 text-right">{formatNumber(o.calls)}</td>
                  <td className="py-2 pl-4 text-right">{formatNumber(o.failed)}</td>
                  <td className="py-2 pl-4 text-right">{formatNumber(o.input_tokens)}</td>
                  <td className="py-2 pl-4 text-right">{formatNumber(o.output_tokens)}</td>
                  <td className="py-2 pl-4 text-right">{(o.average_latency_ms / 1000).toFixed(1)} s</td>
                  {data.cost_usd > 0 && <td className="py-2 pl-4 text-right">${o.cost_usd.toFixed(4)}</td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

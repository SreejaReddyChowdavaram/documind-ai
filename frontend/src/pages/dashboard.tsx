import { FileUp, GraduationCap, MessageSquareText, Plus, SendHorizontal, Sparkles, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { api } from "@/api/client";
import { useAction, useDashboard } from "@/api/queries";
import type { Conversation, Dashboard as Data } from "@/api/types";
import { Meter } from "@/components/chart";
import { DocumentRow } from "@/components/document-row";
import { PageBody, useTitle } from "@/components/layout";
import { Button } from "@/components/ui/button";
import { ErrorState, LoadingRows } from "@/components/ui/feedback";
import { Input } from "@/components/ui/form";
import { UploadDialog, useUploads } from "@/components/upload";
import { formatBytes, plural, timeAgo } from "@/lib/utils";
import { useSession } from "@/stores/session";
import { DropAreaWithDialog } from "./library";

export default function Dashboard() {
  useTitle("Home");
  const dashboard = useDashboard();
  const name = useSession((state) => state.user?.name.split(" ")[0]);
  const show = useUploads((state) => state.show);
  const data = dashboard.data;
  return (
    <PageBody>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-3xl font-semibold">Hello, {name}</h1>
        {data && data.documents_total > 0 && (
          <Button look="outline" onClick={() => show()}>
            <Plus /> Add documents
          </Button>
        )}
      </div>
      {dashboard.isError ? (
        <div className="mt-6">
          <ErrorState error={dashboard.error} onRetry={() => void dashboard.refetch()} />
        </div>
      ) : !data ? (
        <LoadingRows className="mt-6" />
      ) : data.documents_total === 0 ? (
        <div className="mt-6 max-w-3xl">
          <p className="mb-6 text-lg text-muted">
            Start by adding a document. When it's ready you can question it, summarise it or study from it.
          </p>
          <DropAreaWithDialog />
        </div>
      ) : (
        <Overview data={data} />
      )}
      <UploadDialog />
    </PageBody>
  );
}

function Overview({ data }: { data: Data }) {
  return (
    <>
      <QuickAsk disabled={data.documents_ready === 0} />
      {data.documents_failed > 0 && (
        <p className="mt-6 rounded-xl bg-bad-soft px-5 py-3">
          {plural(data.documents_failed, "document")} couldn't be processed.{" "}
          <Link className="font-medium underline underline-offset-2" to="/library?status=failed">
            See why
          </Link>
        </p>
      )}
      <div className="mt-10 grid gap-x-14 gap-y-12 lg:grid-cols-[1fr_18rem]">
        <section aria-labelledby="recent">
          <div className="flex items-baseline justify-between border-b pb-3">
            <h2 id="recent" className="text-xl font-semibold">
              Recent documents
            </h2>
            <Link className="rounded text-brand underline underline-offset-2" to="/library">
              All {data.documents_total}
            </Link>
          </div>
          <ul className="divide-y">
            {data.recent_documents.map((document) => (
              <DocumentRow key={document.id} document={document} />
            ))}
          </ul>
        </section>
        <div className="space-y-10">
          <section aria-labelledby="totals">
            <h2 id="totals" className="border-b pb-3 text-xl font-semibold">
              Your library
            </h2>
            <dl className="mt-3 grid grid-cols-[1fr_auto] gap-y-1.5">
              {(
                [
                  ["Documents ready", data.documents_ready],
                  ["Processing", data.documents_processing],
                  ["Chats", data.conversations_total],
                  ["Questions asked", data.questions_total],
                  ["Summaries and comparisons", data.summaries_total],
                ] as const
              ).map(([term, value]) => (
                <div key={term} className="contents">
                  <dt className="text-muted">{term}</dt>
                  <dd className="text-right font-semibold tabular-nums">{value}</dd>
                </div>
              ))}
            </dl>
            <div className="mt-5">
              <Meter label="Storage" used={data.storage_bytes} limit={data.storage_limit_bytes} format={formatBytes} />
            </div>
          </section>
          <section aria-labelledby="activity">
            <h2 id="activity" className="border-b pb-3 text-xl font-semibold">
              Recent activity
            </h2>
            <ActivityList items={data.recent_activity} />
          </section>
        </div>
      </div>
    </>
  );
}

const ACTIONS: Record<string, { icon: typeof FileUp; verb: string }> = {
  uploaded: { icon: FileUp, verb: "Added" },
  deleted: { icon: Trash2, verb: "Deleted" },
  asked: { icon: MessageSquareText, verb: "Asked" },
  generated: { icon: Sparkles, verb: "Created" },
  completed: { icon: GraduationCap, verb: "Took" },
};

export function ActivityList({ items }: { items: Data["recent_activity"] }) {
  return (
    <ul className="mt-3 space-y-3">
      {items.map((item) => {
        const { icon: Icon, verb } = ACTIONS[item.action] ?? { icon: FileUp, verb: item.action };
        return (
          <li key={item.id} className="flex gap-3">
            <Icon className="mt-1 size-4 shrink-0 text-muted" aria-hidden />
            <p className="min-w-0">
              {verb}{" "}
              {item.link ? (
                <Link to={item.link} className="rounded font-medium wrap-anywhere hover:underline">
                  {item.subject}
                </Link>
              ) : (
                <span className="wrap-anywhere">{item.subject}</span>
              )}
              <span className="block text-sm text-muted">{timeAgo(item.created_at)}</span>
            </p>
          </li>
        );
      })}
    </ul>
  );
}

function QuickAsk({ disabled }: { disabled: boolean }) {
  const [question, setQuestion] = useState("");
  const navigate = useNavigate();
  const start = useAction((_: string) => api<Conversation>("/conversations", { json: { document_ids: [] } }), {
    refresh: [["conversations"]],
    onSuccess: (conversation, ask) => void navigate(`/chat/${conversation.id}`, { state: { ask } }),
  });
  return (
    <form
      className="mt-6 flex gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        if (question.trim()) start.mutate(question.trim());
      }}
    >
      <Input
        aria-label="Ask your whole library"
        placeholder={disabled ? "You can ask when your first document is ready" : "Ask your whole library a question"}
        className="h-12 text-lg"
        maxLength={4000}
        disabled={disabled}
        value={question}
        onChange={(event) => setQuestion(event.target.value)}
      />
      <Button type="submit" size="lg" busy={start.isPending} disabled={disabled || !question.trim()}>
        {!start.isPending && <SendHorizontal />} Ask
      </Button>
    </form>
  );
}

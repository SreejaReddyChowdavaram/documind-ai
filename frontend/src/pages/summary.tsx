import { ArrowLeft, Check, Copy, Download, Printer } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { toast } from "sonner";
import { useSummary } from "@/api/queries";
import type { Citation, SummaryDetail } from "@/api/types";
import { DocumentFlags } from "@/components/flag";
import { DeleteJob, JobState } from "@/components/job";
import { useTitle } from "@/components/layout";
import { RichText } from "@/components/markdown";
import { SourceList } from "@/components/source-list";
import { SourcePanel } from "@/components/source-panel";
import { Button, IconButton } from "@/components/ui/button";
import { ErrorState, LoadingRows } from "@/components/ui/feedback";
import { inReadingOrder } from "@/lib/citations";
import { kindLabel } from "@/lib/kinds";
import { downloadText, formatDate } from "@/lib/utils";

const asMarkdown = (summary: SummaryDetail) =>
  `# ${summary.title}\n\n${summary.content}\n\n## Sources\n\n${summary.citations
    .map((c) => `[${c.marker}] ${c.document_title}, ${c.label}: “${c.quote.replace(/\s+/g, " ")}”`)
    .join("\n\n")}\n`;

export default function SummaryPage() {
  const { id = "" } = useParams();
  const query = useSummary(id);
  const navigate = useNavigate();
  const [source, setSource] = useState<Citation | null>(null);
  const [copied, setCopied] = useState(false);
  const summary = useMemo(() => query.data && inReadingOrder(query.data), [query.data]);
  const base = (summary?.documents.length ?? 1) > 1 ? "/compare" : "/summaries";
  useTitle(summary?.title ?? "Summary");
  const refresh = [["summaries"]];

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(asMarkdown(summary!));
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      toast.error("Your browser didn't allow copying.");
    }
  };

  return (
    <div className="flex">
      <div className="min-w-0 flex-1">
        <div className="mx-auto max-w-3xl px-4 py-7 sm:px-8">
          <Button asChild look="quiet" size="sm" className="no-print -ml-3">
            <Link to={base}>
              <ArrowLeft /> {base === "/compare" ? "All comparisons" : "All summaries"}
            </Link>
          </Button>
          {query.isError ? (
            <div className="mt-4">
              <ErrorState error={query.error} />
            </div>
          ) : !summary ? (
            <LoadingRows className="mt-4" />
          ) : (
            <>
              <h1 className="mt-3 text-3xl font-semibold wrap-anywhere">{summary.title}</h1>
              <p className="mt-2 flex flex-wrap gap-x-4 text-muted">
                <span>{kindLabel(summary.kind)}</span>
                <span>{summary.language}</span>
                <span>{formatDate(summary.created_at)}</span>
                {summary.focus && <span>Focus: {summary.focus}</span>}
              </p>
              <div className="mt-3">
                <DocumentFlags documents={summary.documents} />
              </div>
              {summary.status !== "completed" ? (
                <div className="mt-8">
                  <JobState job={summary} path="/summaries" refresh={refresh} />
                  {summary.status !== "failed" && (
                    <p className="mt-4 text-muted">Long documents take a few minutes the first time. You can leave this page.</p>
                  )}
                  {summary.status === "failed" && <DeleteJob job={summary} path="/summaries" refresh={refresh} onDeleted={() => void navigate(base)} />}
                </div>
              ) : (
                <>
                  <div className="no-print mt-5 flex border-y py-1">
                    <IconButton label="Copy" onClick={() => void copy()}>
                      {copied ? <Check /> : <Copy />}
                    </IconButton>
                    <IconButton label="Download as Markdown" onClick={() => downloadText(`${summary.title.replace(/[^\p{L}\p{N}]+/gu, "-")}.md`, asMarkdown(summary))}>
                      <Download />
                    </IconButton>
                    <IconButton label="Print or save as PDF" onClick={() => window.print()}>
                      <Printer />
                    </IconButton>
                    <DeleteJob job={summary} path="/summaries" refresh={refresh} onDeleted={() => void navigate(base)} />
                  </div>
                  <RichText className="mt-7" citations={summary.citations} activeMarker={source?.marker} onOpen={setSource}>
                    {summary.content}
                  </RichText>
                  <section className="mt-10 border-t pt-5">
                    <h2 className="font-semibold">Sources</h2>
                    {summary.citations.length ? (
                      <SourceList citations={summary.citations} active={source?.marker} onOpen={setSource} />
                    ) : (
                      <p className="mt-2 text-muted">No passage could be matched to this text. Check it before relying on it.</p>
                    )}
                  </section>
                </>
              )}
            </>
          )}
        </div>
      </div>
      <SourcePanel citation={source} onClose={() => setSource(null)} />
    </div>
  );
}

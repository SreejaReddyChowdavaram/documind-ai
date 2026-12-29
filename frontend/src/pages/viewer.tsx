import { useQuery } from "@tanstack/react-query";
import { GraduationCap, MessageSquareText, ScrollText } from "lucide-react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import { api } from "@/api/client";
import { useDocument } from "@/api/queries";
import type { Paged, Summary } from "@/api/types";
import { DocumentMenu, useStartChat } from "@/components/document-actions";
import { DocumentRow, lengthOf } from "@/components/document-row";
import { FileFlag } from "@/components/flag";
import { PageBody, useTitle } from "@/components/layout";
import { SourceView } from "@/components/source-view";
import { Button } from "@/components/ui/button";
import { Badge, ErrorState, LoadingRows } from "@/components/ui/feedback";
import { formatBytes, formatDate, formatNumber } from "@/lib/utils";

export default function Viewer() {
  const { id = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const query = useDocument(id);
  const document = query.data;
  const chat = useStartChat();
  const summaries = useQuery({
    queryKey: ["summaries", "document", id],
    queryFn: () => api<Paged<Summary>>("/summaries", { params: { document_id: id, limit: 5 } }),
  });
  useTitle(document?.title ?? "Document");
  const position = Math.max(1, Number(params.get("page")) || 1);
  const cited = location.state as { quote?: string; position?: number } | null;

  if (query.isError)
    return (
      <PageBody>
        <ErrorState error={query.error} />
        <Button asChild look="outline" className="mt-4">
          <Link to="/library">Back to library</Link>
        </Button>
      </PageBody>
    );
  if (!document)
    return (
      <PageBody>
        <LoadingRows />
      </PageBody>
    );
  if (document.status !== "completed")
    return (
      <PageBody>
        <ul>
          <DocumentRow document={document} />
        </ul>
        <p className="mt-4 text-muted">
          {document.status === "failed"
            ? "This document can't be read or searched until processing succeeds."
            : "The document opens here when processing finishes. You can leave this page."}
        </p>
      </PageBody>
    );

  return (
    <div className="flex flex-col lg:h-dvh lg:flex-row">
      <section aria-label="Document" className="min-w-0 flex-1 bg-paper max-lg:order-2 lg:min-h-0">
        <SourceView
          documentId={id}
          position={position}
          // Moving to another page leaves the cited passage behind.
          quote={cited?.position === position ? cited.quote : undefined}
          onPosition={(page) => setParams({ page: String(page) }, { replace: true, state: location.state })}
          className="h-[80dvh] lg:h-full"
        />
      </section>
      <aside className="shrink-0 space-y-6 border-line p-5 max-lg:order-1 max-lg:border-b lg:w-80 lg:overflow-y-auto lg:border-l">
        <div>
          <div className="flex items-start justify-between gap-2">
            <FileFlag document={document} />
            <DocumentMenu document={document} onDeleted={() => void navigate("/library")} />
          </div>
          <h1 className="mt-3 text-2xl font-semibold wrap-anywhere">{document.title}</h1>
          {document.tags.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1.5">
              {document.tags.map((tag) => (
                <Badge key={tag}>{tag}</Badge>
              ))}
            </div>
          )}
        </div>
        <div className="flex flex-wrap gap-2 lg:flex-col">
          <Button busy={chat.isPending} onClick={() => chat.mutate([document.id])}>
            <MessageSquareText /> Ask about it
          </Button>
          <Button asChild look="outline">
            <Link to="/summaries" state={{ document }}>
              <ScrollText /> Summarise
            </Link>
          </Button>
          <Button asChild look="outline">
            <Link to="/study" state={{ document }}>
              <GraduationCap /> Study it
            </Link>
          </Button>
        </div>
        <dl className="grid grid-cols-[auto_1fr] gap-x-5 gap-y-2 max-lg:hidden">
          {[
            ["Length", lengthOf(document)],
            ["Words", formatNumber(document.word_count ?? 0)],
            ["Size", formatBytes(document.size_bytes)],
            ["Added", formatDate(document.created_at)],
            ["File", document.original_filename],
            ...(document.used_ocr ? [["Scanned text", "Read with OCR; check important details"]] : []),
          ].map(([term, value]) => (
            <div key={term} className="contents">
              <dt className="text-muted">{term}</dt>
              <dd className="wrap-anywhere">{value}</dd>
            </div>
          ))}
        </dl>
        {document.collections.length > 0 && (
          <div className="max-lg:hidden">
            <h2 className="font-semibold">Collections</h2>
            <ul className="mt-1">
              {document.collections.map((collection) => (
                <li key={collection.id}>
                  <Link className="text-brand underline underline-offset-2" to={`/library?collection=${collection.id}`}>
                    {collection.name}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
        {Boolean(summaries.data?.items.length) && (
          <div className="max-lg:hidden">
            <h2 className="font-semibold">Summaries</h2>
            <ul className="mt-1 space-y-1">
              {summaries.data?.items.map((summary) => (
                <li key={summary.id}>
                  <Link
                    className="text-brand underline underline-offset-2"
                    to={`/${summary.documents.length > 1 ? "compare" : "summaries"}/${summary.id}`}
                  >
                    {summary.title}
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}
      </aside>
    </div>
  );
}

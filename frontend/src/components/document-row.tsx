import type { ReactNode } from "react";
import { Link } from "react-router";
import type { Doc } from "@/api/types";
import { formatBytes, plural, timeAgo } from "@/lib/utils";
import { DocumentMenu, useRetryDocument } from "./document-actions";
import { FileFlag } from "./flag";
import { Button } from "./ui/button";
import { Badge, ProgressBar, StatusBadge } from "./ui/feedback";

const units: Record<string, string> = { pdf: "page", pptx: "slide", docx: "section", png: "image", jpg: "image" };

export const lengthOf = (document: Doc) => plural(document.page_count ?? 0, units[document.file_type] ?? "part");

export function DocumentRow({ document, select, extra }: { document: Doc; select?: ReactNode; extra?: ReactNode }) {
  const retry = useRetryDocument();
  const ready = document.status === "completed";
  return (
    <li className="flex items-start gap-3 py-3.5 sm:items-center sm:gap-4">
      {select}
      <FileFlag document={document} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Link to={`/library/${document.id}`} className="min-w-0 truncate rounded font-semibold hover:underline">
            {document.title}
          </Link>
          {!ready && <StatusBadge status={document.status} />}
          {document.tags.map((tag) => (
            <Badge key={tag}>{tag}</Badge>
          ))}
        </div>
        {document.status === "failed" ? (
          <p className="mt-1 text-sm text-bad">
            {document.error_message}{" "}
            <Button look="outline" size="sm" className="ml-1 h-7" busy={retry.isPending} onClick={() => retry.mutate(document.id)}>
              Try again
            </Button>
          </p>
        ) : !ready ? (
          <div className="mt-1.5 max-w-sm">
            <ProgressBar value={document.progress} label={`Processing ${document.title}`} />
            <p className="mt-1 text-sm text-muted">{document.stage ?? "Waiting to start"}</p>
          </div>
        ) : (
          <p className="mt-0.5 flex flex-wrap gap-x-4 text-sm text-muted">
            <span>{lengthOf(document)}</span>
            <span>{formatBytes(document.size_bytes)}</span>
            <span>Added {timeAgo(document.created_at)}</span>
            {document.used_ocr && <span>Includes scanned text</span>}
          </p>
        )}
      </div>
      {extra}
      <DocumentMenu document={document} />
    </li>
  );
}

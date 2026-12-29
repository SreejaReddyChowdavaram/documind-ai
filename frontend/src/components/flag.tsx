import type { CSSProperties, ReactNode } from "react";
import type { Citation, DocRef } from "@/api/types";
import { cn, flagColor } from "@/lib/utils";

const colored = (documentId: string) => ({ "--flag": flagColor(documentId) }) as CSSProperties;

/** The coloured page flag that stands for one document wherever it appears. */
export function Flag({ documentId, children, className }: { documentId: string; children: ReactNode; className?: string }) {
  return (
    <span
      style={colored(documentId)}
      className={cn("flag inline-block max-w-full truncate py-1 pr-4 pl-3 text-sm font-medium", className)}
    >
      {children}
    </span>
  );
}

export const FileFlag = ({ document }: { document: Pick<DocRef, "id" | "file_type"> }) => (
  <span
    aria-hidden
    style={colored(document.id)}
    className="flag grid h-9 w-14 shrink-0 place-items-center pr-1.5 pl-2 text-xs font-semibold uppercase"
  >
    {document.file_type}
  </span>
);

export const DocumentFlags = ({ documents }: { documents: DocRef[] }) => (
  <ul className="flex flex-wrap gap-1.5">
    {documents.map((document) => (
      <li key={document.id} className="max-w-full">
        <Flag documentId={document.id}>{document.title}</Flag>
      </li>
    ))}
  </ul>
);

/** The small numbered flag inside a sentence. */
export function CitationMark({
  marker,
  citation,
  active,
  onOpen,
}: {
  marker: number;
  citation?: Citation;
  active?: boolean;
  onOpen?: (citation: Citation) => void;
}) {
  const shape = "flag ml-0.5 inline-block py-px pr-1.5 pl-2 align-[0.12em] font-sans text-xs leading-[1.35] font-semibold";
  // While an answer is still being written its sources have not been checked, so there is nothing to open.
  if (!citation || !onOpen) return <span className={cn(shape, "opacity-60")}>{marker}</span>;
  return (
    <button
      type="button"
      style={colored(citation.document_id)}
      className={cn(shape, "hover:brightness-90 dark:hover:brightness-125", active && "bg-mark text-mark-ink")}
      aria-label={`Source ${marker}: ${citation.document_title}, ${citation.label}`}
      title={`${citation.document_title}, ${citation.label}`}
      onClick={() => onOpen(citation)}
    >
      {marker}
    </button>
  );
}

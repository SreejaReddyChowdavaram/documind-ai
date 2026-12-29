import type { Citation } from "@/api/types";
import { cn } from "@/lib/utils";
import { Flag } from "./flag";

export function SourceList({ citations, active, onOpen }: { citations: Citation[]; active?: number; onOpen: (citation: Citation) => void }) {
  if (!citations.length) return null;
  return (
    <ul aria-label="Sources" className="mt-4 flex flex-wrap gap-1.5">
      {citations.map((citation) => (
        <li key={citation.marker} className="max-w-full">
          <button type="button" className={cn("max-w-full", active === citation.marker && "underline")} onClick={() => onOpen(citation)}>
            <Flag documentId={citation.document_id} className="block hover:brightness-95 dark:hover:brightness-125">
              {citation.marker}. {citation.document_title}, {citation.label.toLowerCase()}
              {!citation.supported && " (check this)"}
            </Flag>
          </button>
        </li>
      ))}
    </ul>
  );
}

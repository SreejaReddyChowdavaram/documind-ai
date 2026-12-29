import { Link } from "react-router";
import { sourcePath } from "@/lib/utils";
import { Flag } from "./flag";

interface Source {
  source_position: number;
  source_label: string;
  source_quote: string;
}

/** The passage a quiz question or flashcard was made from. */
export const SourceQuote = ({ documentId, title, source }: { documentId: string; title: string; source: Source }) => (
  <Link
    to={sourcePath(documentId, source.source_position)}
    state={{ quote: source.source_quote, position: source.source_position }}
    className="group block rounded"
  >
    <Flag documentId={documentId}>
      {title}, {source.source_label.toLowerCase()}
    </Flag>
    <q className="mt-1.5 block font-reading text-muted group-hover:text-ink group-hover:underline">{source.source_quote.replace(/^#+\s*/gm, "")}</q>
  </Link>
);

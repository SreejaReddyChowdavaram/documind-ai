import { ExternalLink, TriangleAlert, X } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import type { Citation } from "@/api/types";
import { sourcePath } from "@/lib/utils";
import { useWide } from "@/lib/use-wide";
import { Flag } from "./flag";
import { SourceView } from "./source-view";
import { Button, IconButton } from "./ui/button";
import { Sheet } from "./ui/dialog";

interface Props {
  citation: Citation | null;
  onClose: () => void;
}

/** The page behind a citation: beside the text on wide screens, over it on small ones. */
export function SourcePanel({ citation, onClose }: Props) {
  const wide = useWide("(min-width: 1024px)");
  // A new key opens each citation at its own page, wherever the reader had moved to in the last one.
  const content = citation && (
    <Content key={`${citation.document_id} ${citation.position} ${citation.quote}`} citation={citation} onClose={onClose} />
  );
  if (wide)
    return citation ? (
      <aside aria-label="Source" className="no-print sticky top-0 flex h-dvh w-[42%] max-w-2xl shrink-0 flex-col border-l bg-paper">
        {content}
      </aside>
    ) : null;
  return (
    <Sheet open={Boolean(citation)} onOpenChange={(open) => !open && onClose()} title="Source">
      {content}
    </Sheet>
  );
}

function Content({ citation, onClose }: { citation: Citation; onClose: () => void }) {
  const [position, setPosition] = useState(citation.position);
  return (
    <>
      <div className="flex items-center gap-2 border-b px-3 py-2">
        <div className="min-w-0 flex-1">
          <Flag documentId={citation.document_id}>{citation.document_title}</Flag>
        </div>
        <Button asChild look="quiet" size="sm">
          <Link
            to={sourcePath(citation.document_id, citation.position)}
            state={{ quote: citation.quote, position: citation.position }}
          >
            <ExternalLink /> Open
          </Link>
        </Button>
        <IconButton label="Close source" size="iconSm" onClick={onClose}>
          <X />
        </IconButton>
      </div>
      {!citation.supported && (
        <p className="flex gap-2 bg-warn-soft px-4 py-2.5 text-sm">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warn" aria-hidden />
          This passage is the closest match, but it doesn't clearly support the claim. Read it before relying on the answer.
        </p>
      )}
      <SourceView
        documentId={citation.document_id}
        position={position}
        onPosition={setPosition}
        quote={position === citation.position ? citation.quote : undefined}
        className="flex-1"
      />
    </>
  );
}

import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Download, ZoomIn, ZoomOut } from "lucide-react";
import { lazy, Suspense, useCallback, useRef, useState } from "react";
import { toast } from "sonner";
import { messageOf, send } from "@/api/client";
import { useDocument, usePage } from "@/api/queries";
import type { Doc, PageText } from "@/api/types";
import { cn } from "@/lib/utils";
import { RichText } from "./markdown";
import { QuoteHighlight } from "./quote-highlight";
import { IconButton } from "./ui/button";
import { Badge, ErrorState, Skeleton } from "./ui/feedback";
import { Segmented } from "./ui/form";

const PdfPage = lazy(() => import("./pdf-page"));

const fileQuery = (id: string) => ({
  queryKey: ["file", id],
  queryFn: async () => (await send(`/documents/${id}/file`)).blob(),
  staleTime: Infinity,
  gcTime: 60_000,
});

export async function downloadOriginal(document: Pick<Doc, "id" | "original_filename">) {
  try {
    const url = URL.createObjectURL(await (await send(`/documents/${document.id}/file`)).blob());
    const link = Object.assign(window.document.createElement("a"), { href: url, download: document.original_filename });
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    toast.error(messageOf(error));
  }
}

const unitName: Record<string, string> = { pdf: "Page", pptx: "Slide", xlsx: "Part", csv: "Part", docx: "Section", txt: "Part" };

interface Props {
  documentId: string;
  position: number;
  onPosition: (position: number) => void;
  quote?: string;
  className?: string;
}

/** One page of a document as the author made it, with the cited passage highlighted. */
export function SourceView({ documentId, position, onPosition, quote, className }: Props) {
  const document = useDocument(documentId);
  const [asText, setAsText] = useState(false);
  const [zoom, setZoom] = useState(1);
  const [highlight, setHighlight] = useState<{ view: string; found: boolean } | null>(null);
  const doc = document.data;
  const visual = doc?.file_type === "pdf" || doc?.file_type === "png" || doc?.file_type === "jpg";
  const showOriginal = visual && !asText;
  const file = useQuery({ ...fileQuery(documentId), enabled: Boolean(doc && showOriginal) });
  const page = usePage(documentId, position, doc?.status === "completed");

  // A result only counts for the page and passage it was measured on.
  const view = JSON.stringify([documentId, position, quote, asText]);
  const setHighlighted = useCallback((found: boolean) => setHighlight({ view, found }), [view]);
  const highlighted = highlight?.view === view ? highlight.found : null;

  if (document.isError) return <ErrorState error={document.error} onRetry={() => void document.refetch()} />;
  if (!doc) return <Skeleton className="h-96" />;

  const total = doc.page_count ?? 1;
  return (
    <div className={cn("flex min-h-0 flex-col", className)}>
      <div className="no-print flex flex-wrap items-center gap-x-3 gap-y-2 border-b px-3 py-2">
        <PageControls name={unitName[doc.file_type] ?? "Page"} position={position} total={total} onPosition={onPosition} />
        {visual && (
          <Segmented
            label="How to show this page"
            value={asText ? "text" : "original"}
            onChange={(value) => setAsText(value === "text")}
            options={[
              { value: "original", label: "Original" },
              { value: "text", label: "Text" },
            ]}
          />
        )}
        <div className="ml-auto flex">
          {showOriginal && (
            <>
              <IconButton label="Zoom out" size="iconSm" disabled={zoom <= 0.6} onClick={() => setZoom(zoom - 0.2)}>
                <ZoomOut />
              </IconButton>
              <IconButton label="Zoom in" size="iconSm" disabled={zoom >= 2.4} onClick={() => setZoom(zoom + 0.2)}>
                <ZoomIn />
              </IconButton>
            </>
          )}
          <IconButton label="Download the original file" size="iconSm" onClick={() => void downloadOriginal(doc)}>
            <Download />
          </IconButton>
        </div>
      </div>
      {/* A quote that cannot be drawn on the page, such as one read from a scan, is shown above it. */}
      {quote && highlighted === false && (
        <blockquote className="mx-3 mt-3 rounded-md bg-mark px-4 py-3 font-reading text-mark-ink">{quote}</blockquote>
      )}
      <div className="min-h-0 flex-1 overflow-auto bg-sunken p-3">
        {showOriginal ? (
          file.isError ? (
            <ErrorState error={file.error} onRetry={() => void file.refetch()} />
          ) : !file.data ? (
            <Skeleton className="mx-auto aspect-[1/1.41] w-full max-w-2xl bg-paper" />
          ) : doc.file_type === "pdf" ? (
            <Suspense fallback={<Skeleton className="mx-auto aspect-[1/1.41] w-full max-w-2xl bg-paper" />}>
              <PdfPage
                file={file.data}
                pageNumber={page.data?.page_number ?? position}
                zoom={zoom}
                quote={quote}
                onHighlight={setHighlighted}
              />
            </Suspense>
          ) : (
            <Picture blob={file.data} name={doc.title} zoom={zoom} onReady={() => setHighlighted(false)} />
          )
        ) : page.isError ? (
          <ErrorState error={page.error} onRetry={() => void page.refetch()} />
        ) : page.isPending ? (
          <Skeleton className="h-96 bg-paper" />
        ) : (
          <TextPage page={page.data} fileType={doc.file_type} quote={quote} onHighlight={setHighlighted} />
        )}
      </div>
    </div>
  );
}

function PageControls({
  name,
  position,
  total,
  onPosition,
}: {
  name: string;
  position: number;
  total: number;
  onPosition: (position: number) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const go = (value: number) => {
    const next = Math.min(Math.max(1, Math.round(value) || position), total);
    if (input.current) input.current.value = String(next);
    if (next !== position) onPosition(next);
  };
  const goTyped = () => go(Number(input.current?.value));
  return (
    <form
      className="flex items-center gap-1 text-sm"
      onSubmit={(event) => {
        event.preventDefault();
        goTyped();
      }}
    >
      <IconButton label={`Previous ${name.toLowerCase()}`} size="iconSm" disabled={position <= 1} onClick={() => go(position - 1)}>
        <ChevronLeft />
      </IconButton>
      <label className="flex items-center gap-1.5">
        {name}
        <input
          // Remounted when the page changes elsewhere, so it always starts from the current page.
          key={position}
          ref={input}
          defaultValue={position}
          inputMode="numeric"
          aria-label={`${name} number`}
          onBlur={goTyped}
          className="h-8 w-12 rounded border border-edge/70 bg-paper text-center"
        />
        of {total}
      </label>
      <IconButton label={`Next ${name.toLowerCase()}`} size="iconSm" disabled={position >= total} onClick={() => go(position + 1)}>
        <ChevronRight />
      </IconButton>
    </form>
  );
}

function Picture({ blob, name, zoom, onReady }: { blob: Blob; name: string; zoom: number; onReady: () => void }) {
  const show = useCallback(
    (image: HTMLImageElement) => {
      image.src = URL.createObjectURL(blob);
      return () => URL.revokeObjectURL(image.src);
    },
    [blob],
  );
  return <img ref={show} alt={`Uploaded file: ${name}`} onLoad={onReady} style={{ width: `${zoom * 100}%` }} className="mx-auto max-w-none" />;
}

function TextPage({
  page,
  fileType,
  quote,
  onHighlight,
}: {
  page: PageText | null;
  fileType: string;
  quote?: string;
  onHighlight: (found: boolean) => void;
}) {
  const plain = fileType === "txt" || fileType === "csv";
  if (!page?.text) return <p className="p-6 text-center text-muted">There is no readable text on this page.</p>;
  return (
    <article className="mx-auto max-w-3xl bg-paper px-6 py-7 shadow-sm sm:px-10">
      <div className="mb-4 flex flex-wrap items-center gap-2 font-medium text-muted">
        {page.label} {page.ocr && <Badge>Read from an image</Badge>}
      </div>
      <QuoteHighlight quote={quote} ready={page.text} onResult={onHighlight}>
        {plain ? <p className="reading whitespace-pre-wrap">{page.text}</p> : <RichText>{page.text}</RichText>}
      </QuoteHighlight>
    </article>
  );
}


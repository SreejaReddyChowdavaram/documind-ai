import { useEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/TextLayer.css";
import { QuoteHighlight } from "./quote-highlight";
import { Skeleton } from "./ui/feedback";

pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

// Outside the component: a new object on every render would reload the file.
const options = { wasmUrl: "/pdfjs/wasm/", cMapUrl: "/pdfjs/cmaps/", standardFontDataUrl: "/pdfjs/standard_fonts/" };

interface Props {
  file: Blob;
  pageNumber: number;
  zoom: number;
  quote?: string;
  onHighlight: (found: boolean) => void;
}

export default function PdfPage({ file, pageNumber, zoom, quote, onHighlight }: Props) {
  const frame = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  // Counted, because a page that is resized while rendering reports its text twice, and the first
  // report can come while the text is being replaced.
  const [rendered, setRendered] = useState({ key: "", count: 0 });
  const key = `${pageNumber}-${Math.round(width * zoom)}`;

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.min(Math.floor(entry!.contentRect.width), 860)));
    observer.observe(frame.current!);
    return () => observer.disconnect();
  }, []);

  const waiting = <Skeleton className="aspect-[1/1.41] w-full bg-paper" />;
  return (
    <div ref={frame} className="w-full">
      {width > 0 && (
        <Document
          file={file}
          options={options}
          // Otherwise a file that can't be opened is thrown and takes the whole page down.
          suspense={false}
          loading={waiting}
          error={<p className="p-6 text-center">This PDF can't be shown here. Use Text, or download the original.</p>}
        >
          <div className="mx-auto w-fit bg-white shadow-sm">
            <QuoteHighlight quote={quote} ready={rendered.key === key && rendered.count} onResult={onHighlight}>
              <Page
                pageNumber={pageNumber}
                width={width * zoom}
                loading={waiting}
                error={<p className="p-6 text-center text-black">This page can't be drawn. Use Text, or download the original.</p>}
                suspense={false}
                renderAnnotationLayer={false}
                onRenderTextLayerSuccess={() => setRendered(({ count }) => ({ key, count: count + 1 }))}
              />
            </QuoteHighlight>
          </div>
        </Document>
      )}
    </div>
  );
}

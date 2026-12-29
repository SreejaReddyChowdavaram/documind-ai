import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { findQuote } from "@/lib/highlight";

interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

/**
 * Draws the highlighter over a quote inside its children without changing their markup. `ready` changes
 * when the children have finished rendering, for example when a PDF text layer appears.
 */
export function QuoteHighlight({
  quote,
  ready,
  onResult,
  children,
}: {
  quote?: string;
  ready: unknown;
  onResult?: (found: boolean) => void;
  children: ReactNode;
}) {
  const root = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const [boxes, setBoxes] = useState<Box[]>([]);

  const measure = useCallback(() => {
    const range = quote && ready && content.current ? findQuote(content.current, quote) : null;
    if (!range || !root.current) {
      setBoxes([]);
      return false;
    }
    const origin = root.current.getBoundingClientRect();
    setBoxes(
      Array.from(range.getClientRects())
        .filter((rect) => rect.width > 1 && rect.height > 1)
        .map((rect) => ({
          left: rect.left - origin.left,
          top: rect.top - origin.top,
          width: rect.width,
          height: rect.height,
        })),
    );
    return true;
  }, [quote, ready]);

  useEffect(() => {
    if (!ready || !quote) return;
    const frame = requestAnimationFrame(() => {
      const found = measure();
      onResult?.(found);
      if (found) requestAnimationFrame(() => root.current?.querySelector("[data-quote]")?.scrollIntoView({ block: "center" }));
    });
    const observer = new ResizeObserver(measure);
    if (content.current) observer.observe(content.current);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [measure, onResult, quote, ready]);

  return (
    <div ref={root} className="relative">
      <div ref={content}>{children}</div>
      {boxes.map((box, index) => (
        <div
          key={index}
          data-quote
          aria-hidden
          className="pointer-events-none absolute rounded-sm bg-[#ffd83d] opacity-45 mix-blend-multiply"
          style={box}
        />
      ))}
    </div>
  );
}

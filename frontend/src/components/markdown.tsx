import { useMemo } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import type { Citation } from "@/api/types";
import { cn } from "@/lib/utils";
import { CitationMark } from "./flag";

interface Props {
  children: string;
  citations?: Citation[];
  activeMarker?: number;
  onOpen?: (citation: Citation) => void;
  className?: string;
}

/**
 * Generated or extracted text. It can be influenced by an uploaded file, so it may not load images or
 * create links: either could send information to someone else's server.
 */
export function RichText({ children, citations, activeMarker, onOpen, className }: Props) {
  const byMarker = useMemo(() => new Map(citations?.map((c) => [c.marker, c])), [citations]);
  const text = citations ? children.replace(/\[(\d+)\]/g, "[$1](cite:$1)") : children;
  return (
    <div className={cn("reading wrap-anywhere", className)}>
      <Markdown
        remarkPlugins={[remarkGfm]}
        disallowedElements={["img"]}
        urlTransform={(url) => (url.startsWith("cite:") ? url : "")}
        components={{
          a: ({ href, children: label }) => {
            if (!href?.startsWith("cite:")) return <span>{label}</span>;
            const marker = Number(href.slice(5));
            return (
              <CitationMark
                marker={marker}
                citation={byMarker.get(marker)}
                active={marker === activeMarker}
                onOpen={onOpen}
              />
            );
          },
          table: (props) => (
            // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- lets the keyboard scroll a wide table
            <div className="overflow-x-auto rounded-lg border" tabIndex={0} role="region" aria-label="Table">
              <table>{props.children}</table>
            </div>
          ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
}

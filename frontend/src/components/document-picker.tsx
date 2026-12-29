import { Search } from "lucide-react";
import { useDeferredValue, useId, useState } from "react";
import { Link } from "react-router";
import { useDocuments } from "@/api/queries";
import type { DocRef } from "@/api/types";
import { cn } from "@/lib/utils";
import { FileFlag } from "./flag";
import { ErrorState, LoadingRows } from "./ui/feedback";
import { Checkbox, Input } from "./ui/form";

interface Props {
  selected: DocRef[];
  onChange: (documents: DocRef[]) => void;
  max: number;
  label?: string;
}

/** Choose one or several processed documents. With `max` 1 a new choice replaces the old one. */
export function DocumentPicker({ selected, onChange, max, label = "Documents" }: Props) {
  const group = useId();
  const [search, setSearch] = useState("");
  const documents = useDocuments({ search: useDeferredValue(search), status: "completed", sort: "title", limit: 100 });
  const chosen = new Set(selected.map((d) => d.id));
  const full = max > 1 && selected.length >= max;

  const toggle = (document: DocRef) => {
    if (chosen.has(document.id)) onChange(selected.filter((d) => d.id !== document.id));
    else onChange([...selected, document]);
  };

  return (
    <fieldset className="min-w-0">
      <legend className="mb-1.5 flex w-full justify-between text-sm font-medium">
        {label}
        {max > 1 && (
          <span className="font-normal text-muted">
            {selected.length} of up to {max}
          </span>
        )}
      </legend>
      <div className="overflow-hidden rounded-md border border-edge/70 bg-paper">
        <div className="relative border-b">
          <Search className="absolute top-3 left-3 size-4 text-muted" aria-hidden />
          <Input
            type="search"
            aria-label="Find a document"
            placeholder="Find a document"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            className="rounded-none border-0 pl-9"
          />
        </div>
        <div className="max-h-60 overflow-y-auto p-1">
          {documents.isError ? (
            <ErrorState error={documents.error} onRetry={() => void documents.refetch()} />
          ) : documents.isPending ? (
            <LoadingRows rows={3} className="h-10" />
          ) : documents.data.items.length === 0 ? (
            <p className="px-3 py-6 text-center text-muted">
              {search ? (
                "No processed document has this in its title."
              ) : (
                <>
                  No documents are ready yet.{" "}
                  <Link to="/library" className="font-medium text-brand underline">
                    Go to your library
                  </Link>
                </>
              )}
            </p>
          ) : (
            documents.data.items.map((document) => {
              const checked = chosen.has(document.id);
              return (
                <label
                  key={document.id}
                  className={cn(
                    "flex cursor-pointer items-center gap-3 rounded px-2 py-1.5 hover:bg-sunken",
                    checked && "bg-brand-soft hover:bg-brand-soft",
                    full && !checked && "pointer-events-none opacity-50",
                  )}
                >
                  {max === 1 ? (
                    <input
                      type="radio"
                      name={group}
                      className="size-5 shrink-0 accent-brand"
                      checked={checked}
                      onChange={() => onChange([document])}
                      aria-label={document.title}
                    />
                  ) : (
                    <Checkbox
                      checked={checked}
                      disabled={full && !checked}
                      onCheckedChange={() => toggle(document)}
                      aria-label={document.title}
                    />
                  )}
                  <FileFlag document={document} />
                  <span className="min-w-0 truncate">{document.title}</span>
                </label>
              );
            })
          )}
        </div>
      </div>
    </fieldset>
  );
}

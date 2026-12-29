import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { FolderPlus, MessageSquareText, Plus, Search, Trash2 } from "lucide-react";
import { useDeferredValue, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api } from "@/api/client";
import { AFTER_DOCUMENT_CHANGE, useAction, useCollections, useDocuments, useTags } from "@/api/queries";
import type { DocStatus, SearchHit } from "@/api/types";
import { useStartChat } from "@/components/document-actions";
import { DocumentRow } from "@/components/document-row";
import { Flag } from "@/components/flag";
import { PageBody, useTitle } from "@/components/layout";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/dialog";
import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/ui/feedback";
import { Checkbox, Input, Segmented, Select } from "@/components/ui/form";
import { Menu, MenuItem } from "@/components/ui/menu";
import { DropArea, UploadDialog, useUploads } from "@/components/upload";
import { plural, sourcePath } from "@/lib/utils";

const PAGE_SIZE = 20;

export default function Library() {
  useTitle("Library");
  const [params, setParams] = useSearchParams();
  const get = (key: string) => params.get(key) ?? "";
  const set = (changes: Record<string, string>) =>
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        // A new filter starts from the first page of results.
        if (!("page" in changes)) next.delete("page");
        for (const [key, value] of Object.entries(changes)) {
          if (value) next.set(key, value);
          else next.delete(key);
        }
        return next;
      },
      { replace: true },
    );

  const inside = get("in") === "text";
  const search = get("q");
  const page = Math.max(1, Number(get("page")) || 1);
  const documents = useDocuments({
    search: useDeferredValue(inside ? "" : search),
    status: (get("status") || undefined) as DocStatus | undefined,
    file_type: get("type"),
    tag: get("tag"),
    collection_id: get("collection"),
    sort: get("sort") || "newest",
    limit: PAGE_SIZE,
    offset: (page - 1) * PAGE_SIZE,
  });
  const collections = useCollections();
  const tags = useTags();
  const show = useUploads((state) => state.show);
  const collection = collections.data?.find((c) => c.id === get("collection"));

  const items = documents.data?.items ?? [];
  const filtered = Boolean(search || get("status") || get("type") || get("tag") || get("collection"));
  // A selection belongs to the list it was made in. Changing a filter must not leave hidden items selected.
  const query = params.toString();
  const [selection, setSelection] = useState<{ query: string; ids: Set<string> }>({ query, ids: new Set() });
  const selected = selection.query === query ? selection.ids : new Set<string>();
  const setSelected = (ids: Set<string>) => setSelection({ query, ids });
  const [confirming, setConfirming] = useState(false);

  const chat = useStartChat();
  const chosen = items.filter((d) => selected.has(d.id));
  const readyIds = chosen.filter((d) => d.status === "completed").map((d) => d.id);
  const addTo = useAction(
    (id: string) => api(`/collections/${id}/documents`, { json: { document_ids: [...selected] } }),
    { refresh: [["documents"], ["collections"]], done: "Added to the collection", onSuccess: () => setSelected(new Set()) },
  );
  const removeAll = useAction(
    async () => {
      for (const id of selected) await api(`/documents/${id}`, { method: "DELETE" });
    },
    {
      refresh: AFTER_DOCUMENT_CHANGE,
      done: "Documents deleted",
      onSuccess: () => {
        setConfirming(false);
        setSelected(new Set());
      },
    },
  );

  const pages = Math.ceil((documents.data?.total ?? 0) / PAGE_SIZE);
  return (
    <PageBody>
      <PageHeader
        title={collection ? collection.name : "Library"}
        actions={
          <Button onClick={() => show(collection?.id)}>
            <Plus /> Add documents
          </Button>
        }
      >
        {collection?.description}
      </PageHeader>

      <div className="mb-4 flex flex-wrap gap-2">
        <div className="relative min-w-56 flex-1">
          <Search className="absolute top-3 left-3 size-4 text-muted" aria-hidden />
          <Input
            type="search"
            aria-label={inside ? "Search inside documents" : "Search titles"}
            placeholder={inside ? "Describe what you're looking for" : "Search titles"}
            className="pl-9"
            value={search}
            onChange={(event) => set({ q: event.target.value })}
          />
        </div>
        <Segmented
          label="Where to search"
          value={inside ? "text" : "titles"}
          onChange={(value) => set({ in: value === "text" ? "text" : "" })}
          options={[
            { value: "titles", label: "Titles" },
            { value: "text", label: "Inside documents" },
          ]}
        />
      </div>

      {inside ? (
        <InsideResults query={search} />
      ) : (
        <>
          <div className="mb-2 flex flex-wrap gap-2">
            <Select aria-label="Status" className="w-auto" value={get("status")} onChange={(e) => set({ status: e.target.value })}>
              <option value="">Any status</option>
              <option value="completed">Ready</option>
              <option value="processing">Processing</option>
              <option value="queued">Waiting</option>
              <option value="failed">Failed</option>
            </Select>
            <Select aria-label="File type" className="w-auto" value={get("type")} onChange={(e) => set({ type: e.target.value })}>
              <option value="">Any type</option>
              {["pdf", "docx", "pptx", "xlsx", "csv", "txt", "png", "jpg"].map((type) => (
                <option key={type} value={type}>
                  {type.toUpperCase()}
                </option>
              ))}
            </Select>
            {Boolean(tags.data?.length) && (
              <Select aria-label="Tag" className="w-auto" value={get("tag")} onChange={(e) => set({ tag: e.target.value })}>
                <option value="">Any tag</option>
                {tags.data?.map((tag) => <option key={tag}>{tag}</option>)}
              </Select>
            )}
            {Boolean(collections.data?.length) && (
              <Select aria-label="Collection" className="w-auto" value={get("collection")} onChange={(e) => set({ collection: e.target.value })}>
                <option value="">All collections</option>
                {collections.data?.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </Select>
            )}
            <Select aria-label="Sort by" className="w-auto sm:ml-auto" value={get("sort") || "newest"} onChange={(e) => set({ sort: e.target.value })}>
              <option value="newest">Newest first</option>
              <option value="oldest">Oldest first</option>
              <option value="title">Title</option>
              <option value="size">Largest first</option>
            </Select>
          </div>

          {documents.isError ? (
            <ErrorState error={documents.error} onRetry={() => void documents.refetch()} />
          ) : documents.isPending ? (
            <LoadingRows rows={5} />
          ) : items.length === 0 ? (
            <div className="mt-4">
              {filtered ? (
                <EmptyState
                  title="No documents match"
                  action={
                    <Button look="outline" onClick={() => setParams({})}>
                      Clear filters
                    </Button>
                  }
                >
                  Try a shorter title or fewer filters. To look for words in the text, choose Inside documents.
                </EmptyState>
              ) : (
                <>
                  <h2 className="mb-3 text-xl font-semibold">Add your first document</h2>
                  <DropAreaWithDialog />
                </>
              )}
            </div>
          ) : (
            <>
              <div className="flex min-h-12 flex-wrap items-center gap-2 border-b py-1.5">
                { }
                <label className="flex cursor-pointer items-center gap-3 text-sm text-muted">
                  <Checkbox
                    aria-label="Select all on this page"
                    checked={selected.size === items.length ? true : selected.size > 0 ? "indeterminate" : false}
                    onCheckedChange={(checked) => setSelected(checked === true ? new Set(items.map((d) => d.id)) : new Set())}
                  />
                  {selected.size ? `${selected.size} selected` : plural(documents.data.total, "document")}
                </label>
                {selected.size > 0 && (
                  <div className="ml-auto flex flex-wrap gap-2">
                    <Button size="sm" look="outline" disabled={!readyIds.length} busy={chat.isPending} onClick={() => chat.mutate(readyIds)}>
                      <MessageSquareText /> Ask about these
                    </Button>
                    {Boolean(collections.data?.length) && (
                      <Menu
                        trigger={
                          <Button size="sm" look="outline">
                            <FolderPlus /> Add to collection
                          </Button>
                        }
                      >
                        {collections.data?.map((c) => (
                          <MenuItem key={c.id} onSelect={() => addTo.mutate(c.id)}>
                            {c.name}
                          </MenuItem>
                        ))}
                      </Menu>
                    )}
                    <Button size="sm" look="outline" className="text-bad" onClick={() => setConfirming(true)}>
                      <Trash2 /> Delete
                    </Button>
                  </div>
                )}
              </div>
              <ul className="divide-y">
                {items.map((document) => (
                  <DocumentRow
                    key={document.id}
                    document={document}
                    select={
                      <Checkbox
                        className="mt-2 sm:mt-0"
                        aria-label={`Select ${document.title}`}
                        checked={selected.has(document.id)}
                        onCheckedChange={(checked) => {
                          const next = new Set(selected);
                          if (checked === true) next.add(document.id);
                          else next.delete(document.id);
                          setSelected(next);
                        }}
                      />
                    }
                  />
                ))}
              </ul>
              {pages > 1 && (
                <nav aria-label="Pages" className="mt-5 flex items-center justify-center gap-4">
                  <Button look="outline" size="sm" disabled={page <= 1} onClick={() => set({ page: String(page - 1) })}>
                    Previous
                  </Button>
                  <span className="text-sm text-muted">
                    Page {page} of {pages}
                  </span>
                  <Button look="outline" size="sm" disabled={page >= pages} onClick={() => set({ page: String(page + 1) })}>
                    Next
                  </Button>
                </nav>
              )}
            </>
          )}
        </>
      )}
      <UploadDialog />
      <ConfirmDialog
        open={confirming}
        onOpenChange={setConfirming}
        title={`Delete ${plural(selected.size, "document")}?`}
        action={`Delete ${plural(selected.size, "document")}`}
        busy={removeAll.isPending}
        onConfirm={() => removeAll.mutate()}
      >
        The files and everything made from them will be deleted. This can't be undone.
      </ConfirmDialog>
    </PageBody>
  );
}

/** Files chosen on the empty page are followed in the dialog, where their progress shows. */
export function DropAreaWithDialog() {
  const sending = useUploads((state) => state.items.length > 0);
  const show = useUploads((state) => state.show);
  useEffect(() => {
    if (sending) show();
  }, [sending, show]);
  return <DropArea />;
}

function InsideResults({ query }: { query: string }) {
  const [settled, setSettled] = useState(query);
  // Each search costs an AI call, so wait for a pause in typing.
  useEffect(() => {
    const timer = setTimeout(() => setSettled(query.trim()), 450);
    return () => clearTimeout(timer);
  }, [query]);
  const results = useQuery({
    queryKey: ["search", settled],
    queryFn: ({ signal }) => api<SearchHit[]>("/documents/search", { params: { q: settled, limit: 12 }, signal }),
    enabled: settled.length > 1,
    placeholderData: keepPreviousData,
  });
  if (settled.length < 2)
    return (
      <EmptyState title="Search by meaning">
        Describe what you want in your own words. You'll get the passages that match best, from every document.
      </EmptyState>
    );
  if (results.isError) return <ErrorState error={results.error} onRetry={() => void results.refetch()} />;
  if (results.isPending) return <LoadingRows rows={4} className="h-28" />;
  if (!results.data.length)
    return <EmptyState title="Nothing close to that">None of your documents has a passage about this.</EmptyState>;
  return (
    <ol className="divide-y">
      {results.data.map((hit) => (
        <li key={`${hit.document_id}-${hit.position}-${hit.text.slice(0, 40)}`} className="py-5">
          <Link to={sourcePath(hit.document_id, hit.position)} className="group block rounded">
            <Flag documentId={hit.document_id}>
              {hit.document_title}, {hit.label.toLowerCase()}
            </Flag>
            <p className="mt-2 line-clamp-3 font-reading leading-relaxed group-hover:underline">
              {hit.text.replace(/^#+\s*/gm, "")}
            </p>
          </Link>
        </li>
      ))}
    </ol>
  );
}

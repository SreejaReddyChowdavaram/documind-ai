import { Ellipsis, Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { api } from "@/api/client";
import { useAction, useCollections } from "@/api/queries";
import type { Collection } from "@/api/types";
import { PageBody, useTitle } from "@/components/layout";
import { Button, IconButton } from "@/components/ui/button";
import { ConfirmDialog, Dialog } from "@/components/ui/dialog";
import { EmptyState, ErrorState, LoadingRows, PageHeader } from "@/components/ui/feedback";
import { Field, Input, Textarea } from "@/components/ui/form";
import { Menu, MenuItem } from "@/components/ui/menu";
import { plural } from "@/lib/utils";

export default function Collections() {
  useTitle("Collections");
  const collections = useCollections();
  const [editing, setEditing] = useState<Collection | "new" | null>(null);
  const [deleting, setDeleting] = useState<Collection | null>(null);
  const remove = useAction((id: string) => api(`/collections/${id}`, { method: "DELETE" }), {
    refresh: [["collections"], ["documents"]],
    done: "Collection deleted",
    onSuccess: () => setDeleting(null),
  });
  const create = (
    <Button onClick={() => setEditing("new")}>
      <Plus /> New collection
    </Button>
  );
  return (
    <PageBody>
      <PageHeader title="Collections" actions={collections.data?.length ? create : undefined}>
        Group documents by course, project or client. A document can be in several.
      </PageHeader>
      {collections.isError ? (
        <ErrorState error={collections.error} onRetry={() => void collections.refetch()} />
      ) : collections.isPending ? (
        <LoadingRows />
      ) : collections.data.length === 0 ? (
        <EmptyState title="No collections yet" action={create}>
          Create one, then add documents to it from the library.
        </EmptyState>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {collections.data.map((collection) => (
            // Drawn as a folder: the tab holds the count.
            <li key={collection.id} className="relative pt-7">
              <span className="absolute top-0 left-0 rounded-t-lg bg-brand-soft px-4 py-1 text-sm text-brand">
                {plural(collection.document_count, "document")}
              </span>
              <div className="flex h-full min-h-28 items-start justify-between gap-2 rounded-lg rounded-tl-none border-t-2 border-brand/40 bg-paper p-5">
                <div className="min-w-0">
                  <Link to={`/library?collection=${collection.id}`} className="rounded text-lg font-semibold hover:underline">
                    {collection.name}
                  </Link>
                  {collection.description && <p className="mt-1 text-muted">{collection.description}</p>}
                </div>
                <Menu
                  trigger={
                    <IconButton label={`Actions for ${collection.name}`} size="iconSm">
                      <Ellipsis />
                    </IconButton>
                  }
                >
                  <MenuItem onSelect={() => setEditing(collection)}>
                    <Pencil /> Edit
                  </MenuItem>
                  <MenuItem danger onSelect={() => setDeleting(collection)}>
                    <Trash2 /> Delete
                  </MenuItem>
                </Menu>
              </div>
            </li>
          ))}
        </ul>
      )}
      {editing && <CollectionForm collection={editing === "new" ? undefined : editing} onClose={() => setEditing(null)} />}
      <ConfirmDialog
        open={Boolean(deleting)}
        onOpenChange={() => setDeleting(null)}
        title={`Delete “${deleting?.name}”?`}
        action="Delete collection"
        busy={remove.isPending}
        onConfirm={() => deleting && remove.mutate(deleting.id)}
      >
        The documents in it stay in your library.
      </ConfirmDialog>
    </PageBody>
  );
}

function CollectionForm({ collection, onClose }: { collection?: Collection; onClose: () => void }) {
  const [name, setName] = useState(collection?.name ?? "");
  const [description, setDescription] = useState(collection?.description ?? "");
  const save = useAction(
    () =>
      api(collection ? `/collections/${collection.id}` : "/collections", {
        method: collection ? "PUT" : "POST",
        json: { name: name.trim(), description: description.trim() },
      }),
    { refresh: [["collections"]], done: collection ? "Changes saved" : "Collection created", onSuccess: onClose },
  );
  return (
    <Dialog open onOpenChange={onClose} title={collection ? "Edit collection" : "New collection"}>
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate();
        }}
      >
        <Field label="Name">
          <Input value={name} maxLength={100} required onChange={(event) => setName(event.target.value)} />
        </Field>
        <Field label="Description (optional)">
          <Textarea value={description} maxLength={500} onChange={(event) => setDescription(event.target.value)} />
        </Field>
        <Button type="submit" busy={save.isPending} disabled={!name.trim()}>
          {collection ? "Save changes" : "Create collection"}
        </Button>
      </form>
    </Dialog>
  );
}

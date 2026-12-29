import {
  Download, Ellipsis, FolderPlus, GraduationCap, MessageSquareText, Pencil, RotateCw, ScrollText, Trash2, X,
} from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { api } from "@/api/client";
import { AFTER_DOCUMENT_CHANGE, useAction, useCollections } from "@/api/queries";
import type { Conversation, Doc } from "@/api/types";
import { downloadOriginal } from "./source-view";
import { Button, IconButton } from "./ui/button";
import { ConfirmDialog, Dialog } from "./ui/dialog";
import { Badge } from "./ui/feedback";
import { Checkbox, Field, Input } from "./ui/form";
import { Menu, MenuDivider, MenuItem } from "./ui/menu";

export function useStartChat() {
  const navigate = useNavigate();
  return useAction(
    (document_ids: string[]) => api<Conversation>("/conversations", { json: { document_ids } }),
    { refresh: [["conversations"]], onSuccess: (conversation) => void navigate(`/chat/${conversation.id}`) },
  );
}

export function useRetryDocument() {
  return useAction((id: string) => api<Doc>(`/documents/${id}/reprocess`, { method: "POST" }), {
    refresh: [["documents"]],
  });
}

type Panel = "edit" | "collections" | "delete" | null;

/** Everything that can be done with one document. Used in the library and the viewer. */
export function DocumentMenu({ document, onDeleted }: { document: Doc; onDeleted?: () => void }) {
  const [panel, setPanel] = useState<Panel>(null);
  const navigate = useNavigate();
  const chat = useStartChat();
  const retry = useRetryDocument();
  const close = () => setPanel(null);
  const remove = useAction(() => api(`/documents/${document.id}`, { method: "DELETE" }), {
    refresh: AFTER_DOCUMENT_CHANGE,
    done: "Document deleted",
    onSuccess: () => {
      close();
      onDeleted?.();
    },
  });
  const ready = document.status === "completed";
  return (
    <>
      <Menu
        trigger={
          <IconButton label={`Actions for ${document.title}`}>
            <Ellipsis />
          </IconButton>
        }
      >
        <MenuItem disabled={!ready} onSelect={() => chat.mutate([document.id])}>
          <MessageSquareText /> Ask about it
        </MenuItem>
        <MenuItem disabled={!ready} onSelect={() => void navigate("/summaries", { state: { document } })}>
          <ScrollText /> Summarise
        </MenuItem>
        <MenuItem disabled={!ready} onSelect={() => void navigate("/study", { state: { document } })}>
          <GraduationCap /> Study it
        </MenuItem>
        <MenuDivider />
        <MenuItem onSelect={() => setPanel("edit")}>
          <Pencil /> Rename and tag
        </MenuItem>
        <MenuItem onSelect={() => setPanel("collections")}>
          <FolderPlus /> Choose collections
        </MenuItem>
        <MenuItem onSelect={() => void downloadOriginal(document)}>
          <Download /> Download original
        </MenuItem>
        {(ready || document.status === "failed") && (
          <MenuItem onSelect={() => retry.mutate(document.id)}>
            <RotateCw /> Process again
          </MenuItem>
        )}
        <MenuDivider />
        <MenuItem danger onSelect={() => setPanel("delete")}>
          <Trash2 /> Delete
        </MenuItem>
      </Menu>
      {panel === "edit" && <EditDialog document={document} onClose={close} />}
      {panel === "collections" && <CollectionsDialog document={document} onClose={close} />}
      <ConfirmDialog
        open={panel === "delete"}
        onOpenChange={close}
        title={`Delete “${document.title}”?`}
        action="Delete document"
        busy={remove.isPending}
        onConfirm={() => remove.mutate()}
      >
        The file, its summaries, quizzes and flashcards will be deleted, and this can't be undone. Answers that quoted it
        stay in your chats without the quotes.
      </ConfirmDialog>
    </>
  );
}

function EditDialog({ document, onClose }: { document: Doc; onClose: () => void }) {
  const [title, setTitle] = useState(document.title);
  const [tags, setTags] = useState(document.tags);
  const [draft, setDraft] = useState("");
  const save = useAction((body: { title: string; tags: string[] }) => api(`/documents/${document.id}`, { method: "PATCH", json: body }), {
    refresh: [["documents"], ["tags"]],
    done: "Changes saved",
    onSuccess: onClose,
  });
  const withDraft = () => {
    const added = draft.split(",").map((t) => t.trim().toLowerCase()).filter(Boolean);
    return [...new Set([...tags, ...added])].slice(0, 20);
  };
  return (
    <Dialog open onOpenChange={onClose} title="Rename and tag">
      <form
        className="space-y-5"
        onSubmit={(event) => {
          event.preventDefault();
          save.mutate({ title: title.trim(), tags: withDraft() });
        }}
      >
        <Field label="Title">
          <Input value={title} maxLength={255} required onChange={(event) => setTitle(event.target.value)} />
        </Field>
        <div className="space-y-2">
          <Field label="Tags" hint="Press Enter after each tag. Tags help you filter the library.">
            <Input
              value={draft}
              maxLength={40}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key !== "Enter" || !draft.trim()) return;
                event.preventDefault();
                setTags(withDraft());
                setDraft("");
              }}
            />
          </Field>
          <ul className="flex flex-wrap gap-1.5">
            {tags.map((tag) => (
              <li key={tag}>
                <Badge>
                  {tag}
                  <button type="button" aria-label={`Remove tag ${tag}`} onClick={() => setTags(tags.filter((t) => t !== tag))}>
                    <X aria-hidden />
                  </button>
                </Badge>
              </li>
            ))}
          </ul>
        </div>
        <Button type="submit" busy={save.isPending} disabled={!title.trim()}>
          Save changes
        </Button>
      </form>
    </Dialog>
  );
}

function CollectionsDialog({ document, onClose }: { document: Doc; onClose: () => void }) {
  const collections = useCollections();
  const [name, setName] = useState("");
  const inside = new Set(document.collections.map((c) => c.id));
  const refresh = [["documents"], ["collections"]];
  const toggle = useAction(
    ({ id, add }: { id: string; add: boolean }) =>
      add
        ? api(`/collections/${id}/documents`, { json: { document_ids: [document.id] } })
        : api(`/collections/${id}/documents/${document.id}`, { method: "DELETE" }),
    { refresh },
  );
  const create = useAction(
    async () => {
      const created = await api<{ id: string }>("/collections", { json: { name: name.trim() } });
      await api(`/collections/${created.id}/documents`, { json: { document_ids: [document.id] } });
    },
    { refresh, onSuccess: () => setName("") },
  );
  return (
    <Dialog open onOpenChange={onClose} title="Choose collections" description={document.title}>
      <ul className="max-h-64 space-y-1 overflow-y-auto">
        {collections.data?.map((collection) => (
          <li key={collection.id}>
            { }
            <label className="flex cursor-pointer items-center gap-3 rounded px-2 py-2 hover:bg-sunken">
              <Checkbox
                aria-label={collection.name}
                checked={inside.has(collection.id)}
                disabled={toggle.isPending}
                onCheckedChange={(checked) => toggle.mutate({ id: collection.id, add: checked === true })}
              />
              {collection.name}
            </label>
          </li>
        ))}
        {collections.data?.length === 0 && <li className="text-muted">You have no collections yet. Create the first one here.</li>}
      </ul>
      <form
        className="mt-5 flex items-end gap-2 border-t pt-5"
        onSubmit={(event) => {
          event.preventDefault();
          if (name.trim()) create.mutate();
        }}
      >
        <Field label="New collection" className="flex-1">
          <Input value={name} maxLength={100} onChange={(event) => setName(event.target.value)} />
        </Field>
        <Button type="submit" look="outline" busy={create.isPending} disabled={!name.trim()}>
          Create and add
        </Button>
      </form>
    </Dialog>
  );
}

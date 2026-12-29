import { useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Upload as UploadIcon, X } from "lucide-react";
import { useId, useRef, useState } from "react";
import { create } from "zustand";
import { messageOf, upload } from "@/api/client";
import { queryClient, useInfo } from "@/api/queries";
import type { Doc } from "@/api/types";
import { cn, formatBytes } from "@/lib/utils";
import { Dialog } from "./ui/dialog";
import { Button, IconButton } from "./ui/button";
import { ProgressBar } from "./ui/feedback";

export const ACCEPTED = ["pdf", "docx", "pptx", "xlsx", "csv", "txt", "png", "jpg", "jpeg"];

interface Item {
  key: number;
  file: File;
  progress: number;
  state: "waiting" | "sending" | "done" | "failed";
  message?: string;
}

interface UploadState {
  open: boolean;
  collectionId?: string;
  items: Item[];
  show: (collectionId?: string) => void;
  hide: () => void;
}

/** Outside the dialog, so closing it does not cancel files that are still being sent. */
export const useUploads = create<UploadState>((set) => ({
  open: false,
  items: [],
  show: (collectionId) => set({ open: true, collectionId }),
  hide: () => set((state) => ({ open: false, items: state.items.filter((i) => i.state === "waiting" || i.state === "sending") })),
}));

const patch = (key: number, change: Partial<Item>) =>
  useUploads.setState((state) => ({ items: state.items.map((i) => (i.key === key ? { ...i, ...change } : i)) }));

/** Leaving the site would drop the files that are still waiting, so the browser asks first. */
const warnBeforeLeaving = (event: BeforeUnloadEvent) => event.preventDefault();

let nextKey = 1;
let busy = false;

/** The server checks everything again; this only saves a pointless upload. */
export function checkFile(file: File, maxMb: number): string | undefined {
  const extension = file.name.split(".").pop()?.toLowerCase() ?? "";
  if (!ACCEPTED.includes(extension)) return "This file type isn't supported.";
  if (file.size === 0) return "This file is empty.";
  if (file.size > maxMb * 1024 * 1024) return `This file is larger than ${maxMb} MB.`;
  return undefined;
}

export function addFiles(files: File[], maxMb: number) {
  const { collectionId } = useUploads.getState();
  const items = files.map((file): Item => {
    const message = checkFile(file, maxMb);
    return { key: nextKey++, file, progress: 0, state: message ? "failed" : "waiting", message };
  });
  useUploads.setState((state) => ({ items: [...state.items, ...items] }));
  void sendWaiting(collectionId);
}

async function sendWaiting(collectionId?: string) {
  if (busy) return;
  busy = true;
  window.addEventListener("beforeunload", warnBeforeLeaving);
  try {
    // One at a time: large files then finish sooner than if they shared the connection.
    for (;;) {
      const item = useUploads.getState().items.find((i) => i.state === "waiting");
      if (!item) break;
      patch(item.key, { state: "sending" });
      try {
        const query = collectionId ? `?collection_id=${collectionId}` : "";
        await upload<Doc>(`/documents/upload${query}`, item.file, (progress) => patch(item.key, { progress }));
        patch(item.key, { state: "done", progress: 100 });
      } catch (error) {
        patch(item.key, { state: "failed", message: messageOf(error) });
      }
      for (const key of ["documents", "dashboard", "collections"]) void queryClient.invalidateQueries({ queryKey: [key] });
    }
  } finally {
    window.removeEventListener("beforeunload", warnBeforeLeaving);
    busy = false;
  }
}

export function DropArea({ compact }: { compact?: boolean }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const info = useInfo();
  const id = useId();
  const max = info.data?.max_upload_mb ?? 50;
  return (
    <div
      onDragOver={(event) => {
        event.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(event) => {
        event.preventDefault();
        setOver(false);
        addFiles(Array.from(event.dataTransfer.files), max);
      }}
      className={cn(
        "rounded-xl border-2 border-dashed border-edge/60 text-center",
        compact ? "px-4 py-8" : "px-6 py-12",
        over && "border-brand bg-brand-soft",
      )}
    >
      <UploadIcon className="mx-auto mb-3 size-7 text-muted" aria-hidden />
      <p className="font-medium">
        <span className="max-sm:hidden">Drop files here, or </span>
        <label
          htmlFor={id}
          className="cursor-pointer rounded text-brand underline underline-offset-2 has-focus-visible:outline-2 has-focus-visible:outline-brand"
        >
          choose files
          <input
            ref={input}
            id={id}
            type="file"
            multiple
            accept={ACCEPTED.map((e) => `.${e}`).join(",")}
            className="sr-only"
            onChange={(event) => {
              addFiles(Array.from(event.target.files ?? []), max);
              event.target.value = "";
            }}
          />
        </label>
      </p>
      <p className="mt-1.5 text-sm text-muted">
        PDF, Word, PowerPoint, Excel, CSV, text, PNG or JPG, up to {max} MB each
        {info.data?.ocr_available ? ". Scanned pages are read too." : "."}
      </p>
    </div>
  );
}

export function UploadDialog() {
  const { open, items, hide } = useUploads();
  const client = useQueryClient();
  const sending = items.some((i) => i.state === "waiting" || i.state === "sending");
  return (
    <Dialog open={open} onOpenChange={(next) => !next && hide()} title="Add documents">
      <DropArea compact />
      {items.length > 0 && (
        <ul className="mt-5 max-h-64 space-y-3 overflow-y-auto" aria-live="polite">
          {items.map((item) => (
            <li key={item.key} className="flex items-center gap-3">
              {item.state === "done" ? (
                <CircleCheck className="size-5 shrink-0 text-good" aria-label="Uploaded" />
              ) : item.state === "failed" ? (
                <CircleAlert className="size-5 shrink-0 text-bad" aria-label="Not uploaded" />
              ) : (
                <UploadIcon className="size-5 shrink-0 text-muted" aria-hidden />
              )}
              <div className="min-w-0 flex-1">
                <p className="flex justify-between gap-3">
                  <span className="truncate">{item.file.name}</span>
                  <span className="shrink-0 text-sm text-muted">{formatBytes(item.file.size)}</span>
                </p>
                {item.message ? (
                  <p className="text-sm text-bad">{item.message}</p>
                ) : (
                  item.state !== "done" && <ProgressBar value={item.progress} label={`Uploading ${item.file.name}`} className="mt-1.5" />
                )}
              </div>
              {item.state === "failed" && (
                <IconButton
                  label={`Remove ${item.file.name} from this list`}
                  size="iconSm"
                  onClick={() => useUploads.setState({ items: items.filter((i) => i.key !== item.key) })}
                >
                  <X />
                </IconButton>
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="mt-6 flex items-center justify-between gap-3">
        <p className="text-sm text-muted">{sending ? "You can close this window and keep using DocuMind." : ""}</p>
        <Button
          onClick={() => {
            hide();
            void client.invalidateQueries({ queryKey: ["documents"] });
          }}
        >
          Done
        </Button>
      </div>
    </Dialog>
  );
}

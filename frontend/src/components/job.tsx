import { Trash2 } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import type { QueryKey } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useAction } from "@/api/queries";
import type { JobStatus } from "@/api/types";
import { timeAgo } from "@/lib/utils";
import { Button, IconButton } from "./ui/button";
import { ConfirmDialog } from "./ui/dialog";
import { ProgressBar, StatusBadge } from "./ui/feedback";

interface Job {
  id: string;
  title: string;
  status: JobStatus;
  progress: number;
  error_message: string | null;
  created_at: string;
}

/** `path` is the API collection, such as "/summaries". */
export function DeleteJob({ job, path, refresh, onDeleted }: { job: Pick<Job, "id" | "title">; path: string; refresh: QueryKey[]; onDeleted?: () => void }) {
  const [open, setOpen] = useState(false);
  const remove = useAction(() => api(`${path}/${job.id}`, { method: "DELETE" }), {
    refresh,
    done: "Deleted",
    onSuccess: () => {
      setOpen(false);
      onDeleted?.();
    },
  });
  return (
    <>
      <IconButton label={`Delete ${job.title}`} onClick={() => setOpen(true)}>
        <Trash2 />
      </IconButton>
      <ConfirmDialog open={open} onOpenChange={setOpen} title="Delete this?" action="Delete" busy={remove.isPending} onConfirm={() => remove.mutate()}>
        “{job.title}” will be deleted. This can't be undone.
      </ConfirmDialog>
    </>
  );
}

/** Progress or failure of something being generated. Shows nothing once it is ready. */
export function JobState({ job, path, refresh }: { job: Job; path: string; refresh: QueryKey[] }) {
  const retry = useAction(() => api(`${path}/${job.id}/retry`, { method: "POST" }), { refresh });
  if (job.status === "completed") return null;
  if (job.status === "failed")
    return (
      <div className="flex flex-wrap items-center gap-3 text-bad">
        <p>{job.error_message ?? "This could not be created."}</p>
        <Button look="outline" size="sm" busy={retry.isPending} onClick={() => retry.mutate()}>
          Try again
        </Button>
      </div>
    );
  return (
    <div className="max-w-sm">
      <ProgressBar value={job.progress} label={`Creating ${job.title}`} />
      <p className="mt-1 text-sm text-muted">{job.status === "queued" ? "Waiting to start" : "Reading and writing"}</p>
    </div>
  );
}

export function JobRow({ job, to, path, refresh, detail }: { job: Job; to: string; path: string; refresh: QueryKey[]; detail?: ReactNode }) {
  return (
    <li className="flex items-center gap-3 py-3.5">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Link to={to} className="min-w-0 truncate rounded font-semibold hover:underline">
            {job.title}
          </Link>
          {job.status !== "completed" && <StatusBadge status={job.status} />}
        </div>
        {job.status === "completed" ? (
          <p className="mt-0.5 flex flex-wrap gap-x-4 text-sm text-muted">
            {detail}
            <span>{timeAgo(job.created_at)}</span>
          </p>
        ) : (
          <div className="mt-1.5 text-sm">
            <JobState job={job} path={path} refresh={refresh} />
          </div>
        )}
      </div>
      <DeleteJob job={job} path={path} refresh={refresh} />
    </li>
  );
}

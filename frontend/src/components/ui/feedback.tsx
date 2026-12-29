import { CircleAlert, CircleCheck, LoaderCircle, RotateCw } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";
import { messageOf } from "@/api/client";
import type { DocStatus, JobStatus } from "@/api/types";
import { cn } from "@/lib/utils";
import { Button } from "./button";

export const Skeleton = ({ className }: { className?: string }) => (
  <div aria-hidden className={cn("animate-pulse rounded-md bg-sunken", className)} />
);

export function LoadingRows({ rows = 4, className }: { rows?: number; className?: string }) {
  return (
    <div role="status" className="space-y-3">
      <span className="sr-only">Loading</span>
      {Array.from({ length: rows }, (_, index) => (
        <Skeleton key={index} className={cn("h-16", className)} />
      ))}
    </div>
  );
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="rounded-xl border border-dashed border-edge/60 px-6 py-12 text-center">
      <h2 className="text-lg font-semibold">{title}</h2>
      {children && <div className="mx-auto mt-1.5 max-w-md text-muted">{children}</div>}
      {action && <div className="mt-5 flex flex-wrap justify-center gap-2">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-xl bg-bad-soft px-5 py-4">
      <CircleAlert className="size-5 shrink-0 text-bad" aria-hidden />
      <p className="min-w-0 flex-1">{messageOf(error)}</p>
      {onRetry && (
        <Button look="outline" size="sm" onClick={onRetry}>
          <RotateCw /> Try again
        </Button>
      )}
    </div>
  );
}

export function ProgressBar({ value, label, className }: { value: number; label: string; className?: string }) {
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuenow={value}
      aria-valuemin={0}
      aria-valuemax={100}
      className={cn("h-1.5 overflow-hidden rounded-full bg-sunken", className)}
    >
      <div className="h-full rounded-full bg-brand transition-[width] duration-500" style={{ width: `${value}%` }} />
    </div>
  );
}

const tones = {
  neutral: "bg-sunken text-muted",
  good: "bg-good-soft text-good",
  warn: "bg-warn-soft text-warn",
  bad: "bg-bad-soft text-bad",
  brand: "bg-brand-soft text-brand",
};

export const Badge = ({ tone = "neutral", className, ...props }: ComponentProps<"span"> & { tone?: keyof typeof tones }) => (
  <span
    className={cn(
      "inline-flex items-center gap-1 rounded px-2 py-0.5 text-sm font-medium whitespace-nowrap [&_svg]:size-3.5",
      tones[tone],
      className,
    )}
    {...props}
  />
);

export function StatusBadge({ status }: { status: DocStatus | JobStatus }) {
  if (status === "completed")
    return (
      <Badge tone="good">
        <CircleCheck aria-hidden /> Ready
      </Badge>
    );
  if (status === "failed")
    return (
      <Badge tone="bad">
        <CircleAlert aria-hidden /> Failed
      </Badge>
    );
  return (
    <Badge tone="warn">
      <LoaderCircle className="animate-spin" aria-hidden /> {status === "processing" ? "Processing" : "Waiting"}
    </Badge>
  );
}

export function PageHeader({ title, children, actions }: { title: string; children?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-x-6 gap-y-4">
      <div className="min-w-0">
        <h1 className="text-3xl font-semibold">{title}</h1>
        {children && <div className="mt-1.5 max-w-2xl text-muted">{children}</div>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </header>
  );
}

import { cva, type VariantProps } from "class-variance-authority";
import { LoaderCircle } from "lucide-react";
import { Slot } from "radix-ui";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

const button = cva(
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-md font-medium whitespace-nowrap transition-colors disabled:pointer-events-none disabled:opacity-55 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      look: {
        primary: "bg-brand text-on-brand hover:bg-brand-strong",
        outline: "border border-edge/60 bg-paper hover:bg-sunken",
        quiet: "text-muted hover:bg-sunken hover:text-ink",
        danger: "bg-bad text-paper hover:opacity-90",
      },
      size: { md: "h-10 px-4", sm: "h-8 px-3 text-sm", lg: "h-12 px-6 text-lg", icon: "size-10", iconSm: "size-8" },
    },
    defaultVariants: { look: "primary", size: "md" },
  },
);

export type ButtonProps = ComponentProps<"button"> &
  VariantProps<typeof button> & { asChild?: boolean; busy?: boolean };

export function Button({ look, size, className, asChild, busy, children, disabled, ...props }: ButtonProps) {
  if (asChild)
    return (
      <Slot.Root className={cn(button({ look, size }), className)} {...props}>
        {children}
      </Slot.Root>
    );
  return (
    <button
      type="button"
      className={cn(button({ look, size }), className)}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...props}
    >
      {busy && <LoaderCircle className="animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

/** An icon alone needs a name for screen readers and a tooltip for everyone else. */
export function IconButton({ label, ...props }: ButtonProps & { label: string }) {
  return <Button look="quiet" size="icon" aria-label={label} title={label} {...props} />;
}

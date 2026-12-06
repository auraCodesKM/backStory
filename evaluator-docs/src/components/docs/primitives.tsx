import { ArrowUpRight, Info } from "lucide-react";
import { cn } from "@/lib/utils";
import { src } from "@/content/links";

/**
 * Status of a capability, and the kind of evidence a figure or example is. Grayscale only: the difference is
 * carried by fill, border style and the label itself.
 */
export type Status =
  | "implemented"
  | "partial"
  | "limitation"
  | "not-built"
  | "proposed"
  | "recorded-replay"
  | "recorded-live"
  | "static"
  | "illustrative"
  | "estimate";

const STATUS: Record<Status, { label: string; cls: string }> = {
  implemented: { label: "Implemented", cls: "bg-foreground text-background border-foreground" },
  partial: { label: "Partially working", cls: "border-foreground/60 text-foreground bg-background" },
  limitation: { label: "Known limitation", cls: "border-foreground text-foreground bg-muted font-semibold" },
  "not-built": { label: "Not built", cls: "border-dashed border-foreground/50 text-muted-foreground" },
  proposed: { label: "Proposed", cls: "border-dashed border-foreground/50 text-muted-foreground" },
  "recorded-replay": { label: "Recorded replay", cls: "border-foreground/30 bg-muted text-foreground" },
  "recorded-live": { label: "Recorded live session", cls: "border-foreground/30 bg-muted text-foreground" },
  static: { label: "Static example", cls: "border-foreground/30 text-muted-foreground" },
  illustrative: { label: "Illustrative design", cls: "border-dashed border-foreground/40 text-muted-foreground" },
  estimate: { label: "Estimate", cls: "border-dashed border-foreground/50 text-muted-foreground" },
};

export function StatusBadge({ status, className }: { status: Status; className?: string }) {
  const s = STATUS[status];
  return (
    <span className={cn("inline-flex h-5 shrink-0 items-center whitespace-nowrap rounded-full border px-2 text-[11px] font-medium", s.cls, className)}>
      {s.label}
    </span>
  );
}

/** A link to a file in the repository at the pinned commit. */
export function SourceLink({ path, anchor, children, className }: { path: string; anchor?: string; children?: React.ReactNode; className?: string }) {
  return (
    <a href={src(path, anchor)} target="_blank" rel="noreferrer" data-slot="source" className={cn("inline-flex items-center gap-0.5 font-mono text-[0.85em] underline decoration-foreground/30 underline-offset-4 hover:decoration-foreground", className)}>
      {children ?? path}
      <ArrowUpRight className="size-3 shrink-0" aria-hidden />
    </a>
  );
}

/** An external evidence link (ADR, experiment) rendered as a small outlined chip. */
export function RefChip({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noreferrer" data-slot="chip" className="inline-flex h-5 items-center gap-0.5 rounded-md border px-1.5 font-mono text-[11px] text-muted-foreground no-underline transition-colors hover:border-foreground hover:text-foreground">
      {children}
      <ArrowUpRight className="size-3" aria-hidden />
    </a>
  );
}

export function Callout({ title, children, className }: { title?: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("my-6 flex gap-3 rounded-lg border bg-muted/40 px-4 py-3 text-sm leading-6", className)}>
      <Info className="mt-1 size-4 shrink-0 text-muted-foreground" aria-hidden />
      <div className="min-w-0 [&_p+p]:mt-2">
        {title && <p className="font-medium">{title}</p>}
        {children}
      </div>
    </div>
  );
}

/** A compact key figure; `note` says where it comes from. */
export function Stat({ value, label, note }: { value: string; label: string; note?: string }) {
  return (
    <div className="rounded-lg border px-4 py-3">
      <div className="font-mono text-2xl font-semibold tracking-tight">{value}</div>
      <div className="mt-0.5 text-sm">{label}</div>
      {note && <div className="mt-1 text-xs text-muted-foreground">{note}</div>}
    </div>
  );
}

/** Progressive disclosure: a native <details>, styled like shadcn's collapsible. */
export function Details({ summary, children }: { summary: React.ReactNode; children: React.ReactNode }) {
  return (
    <details className="group my-4 rounded-lg border px-4 py-2.5 text-sm [&[open]>summary]:mb-2">
      <summary className="cursor-pointer select-none font-medium marker:text-muted-foreground">{summary}</summary>
      <div className="leading-6 text-foreground/90 [&_p+p]:mt-2 [&_ul]:ml-5 [&_ul]:list-disc [&_ul]:space-y-1">{children}</div>
    </details>
  );
}

"use client";

import { useState } from "react";
import { ArrowDown, Cpu } from "lucide-react";
import { COMPONENTS, LANES, type Component } from "@/content/architecture";
import { adr, exp, src } from "@/content/links";
import { RefChip, SourceLink } from "@/components/docs/primitives";
import { cn } from "@/lib/utils";

function Node({ c, selected, onSelect }: { c: Component; selected: boolean; onSelect: (id: string) => void }) {
  return (
    <button
      type="button"
      onClick={() => onSelect(c.id)}
      aria-pressed={selected}
      className={cn(
        "w-full rounded-md border px-3 py-2 text-left transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foreground",
        selected ? "border-foreground bg-foreground text-background" : "bg-background hover:border-foreground/50 hover:bg-accent",
      )}
    >
      <span className="flex items-center gap-1.5 text-sm font-medium">
        {c.title}
        {c.model && <Cpu className={cn("size-3.5", selected ? "text-background/70" : "text-muted-foreground")} aria-label="uses a model" />}
      </span>
      <span className={cn("block font-mono text-[11px]", selected ? "text-background/70" : "text-muted-foreground")}>{c.code}</span>
    </button>
  );
}

function Arrow({ label }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-1 py-1 text-muted-foreground" aria-hidden>
      <ArrowDown className="size-3.5" />
      {label && <span className="text-[11px]">{label}</span>}
    </div>
  );
}

const EDGE: Record<string, string> = {
  // label on the arrow leaving a node, where the flow branches
  policy: "admitted (else dropped, with a reason)",
  detect: "no request → retrieve",
  matching: "vague, broad or meaning-only (a clear match goes straight to delete)",
  confirm: "on \"yes\" next turn (anything else keeps them)",
};

export function ArchitectureExplorer() {
  const [selected, setSelected] = useState("extraction");
  const sel = COMPONENTS.find((c) => c.id === selected)!;
  const storage = COMPONENTS.find((c) => c.lane === "store")!;
  return (
    <div className="not-prose my-6">
      <p className="mb-3 text-sm text-muted-foreground">
        Select a component. <Cpu className="inline size-3.5" aria-label="model icon" /> marks the three places a model
        is used; everything else is deterministic code.
      </p>
      <div className="grid gap-4 rounded-lg border bg-muted/30 p-3 md:grid-cols-3 md:p-4">
        {LANES.map((lane) => {
          const nodes = COMPONENTS.filter((c) => c.lane === lane.id);
          return (
            <section key={lane.id} aria-label={lane.title} className="flex flex-col">
              <h3 className="text-sm font-semibold">{lane.title}</h3>
              <p className="mb-2 min-h-8 text-xs leading-4 text-muted-foreground">{lane.when}</p>
              {lane.id === "reply" && <p className="mb-1 rounded-md border border-dashed px-3 py-1.5 text-xs text-muted-foreground">New user message</p>}
              {lane.id === "learn" && <p className="mb-1 rounded-md border border-dashed px-3 py-1.5 text-xs text-muted-foreground">Finished conversation</p>}
              {lane.id === "delete" && <p className="mb-1 rounded-md border border-dashed px-3 py-1.5 text-xs text-muted-foreground">Request detected (② Reply)</p>}
              <Arrow />
              {nodes.map((c, i) => (
                <div key={c.id}>
                  <Node c={c} selected={selected === c.id} onSelect={setSelected} />
                  {i < nodes.length - 1 && <Arrow label={EDGE[c.id]} />}
                </div>
              ))}
              <Arrow label={lane.id === "learn" ? "write" : lane.id === "reply" ? "to the reply model" : "delete"} />
              {lane.id === "reply" && <p className="rounded-md border border-dashed px-3 py-1.5 text-xs text-muted-foreground">Reply model (outside this system)</p>}
            </section>
          );
        })}
        <div className="md:col-span-3">
          <Node c={storage} selected={selected === storage.id} onSelect={setSelected} />
          <p className="mt-1.5 text-center text-[11px] text-muted-foreground">Learn writes · Reply reads · Delete removes and writes tombstones that block re-learning</p>
        </div>
      </div>

      <div className="mt-4 rounded-lg border" aria-live="polite">
        <div className="flex flex-wrap items-baseline justify-between gap-2 border-b px-4 py-3">
          <div>
            <h3 className="text-base font-semibold">{sel.title}</h3>
            <p className="font-mono text-xs text-muted-foreground">
              {sel.code} · <SourceLink path={sel.file} />
            </p>
          </div>
          <span className="text-xs text-muted-foreground">{sel.model ? `Model: ${sel.model}` : "Deterministic code, no model"}</span>
        </div>
        <div className="space-y-4 px-4 py-4 text-sm leading-6">
          <p>{sel.summary}</p>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <p className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Inputs</p>
              <ul className="ml-4 list-disc space-y-1">{sel.inputs.map((x) => <li key={x}>{x}</li>)}</ul>
            </div>
            <div>
              <p className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Outputs</p>
              <ul className="ml-4 list-disc space-y-1">{sel.outputs.map((x) => <li key={x}>{x}</li>)}</ul>
            </div>
          </div>
          <div>
            <p className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Rules and design decisions</p>
            <ul className="ml-4 list-disc space-y-1">{sel.rules.map((x) => <li key={x}>{x}</li>)}</ul>
          </div>
          {sel.figures.length > 0 && (
            <div>
              <p className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Latency, tokens and measured behaviour</p>
              <div className="overflow-hidden rounded-md border">
                <table className="w-full text-sm">
                  <tbody>
                    {sel.figures.map((f) => (
                      <tr key={f.label} className="border-b last:border-0">
                        <td className="w-2/5 px-3 py-1.5 align-top text-muted-foreground">{f.label}</td>
                        <td className="px-3 py-1.5 align-top font-mono text-[13px]">{f.value}</td>
                        <td className="hidden px-3 py-1.5 align-top text-xs text-muted-foreground sm:table-cell">{f.source}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
          {sel.refs.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-xs text-muted-foreground">Evidence:</span>
              {sel.refs.map((r) => (
                <RefChip key={r.label} href={r.kind === "adr" ? adr(r.id) : r.kind === "exp" ? exp(r.id) : src(r.id, r.anchor)}>
                  {r.label}
                </RefChip>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

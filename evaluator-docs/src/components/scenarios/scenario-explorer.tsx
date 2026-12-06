"use client";

import { useEffect, useState } from "react";
import { SCENARIOS, type Scenario } from "@/content/scenarios";
import { RECORDED, OUTCOMES, opLabel, reasonText, type Conversation, type Mem, type Probe, type Trace } from "@/lib/recorded";
import { StatusBadge } from "@/components/docs/primitives";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { cn } from "@/lib/utils";
import { ALICE_SESSION } from "@/content/alice";

const label = (key: string) => {
  const [set, id] = key.split(":");
  return `${id} · ${set === "real" ? "provided conversation" : set === "synthetic" ? "synthetic trap conversation" : "scripted demo"}`;
};

function SimBars({ trace }: { trace: NonNullable<Trace> }) {
  const max = 0.8;
  return (
    <div className="space-y-1.5">
      <p className="text-xs text-muted-foreground">
        Path: <span className="font-mono">{trace.path}</span> · meaning-only floor <span className="font-mono">{trace.floor}</span> ·{" "}
        {trace.live} live memories · word matches: {trace.word.length ? trace.word.join("; ") : "none"}
      </p>
      {trace.sims.map((s) => {
        const injected = trace.word.includes(s.text) || trace.meaning.includes(s.text);
        return (
          <div key={s.text} className="grid grid-cols-[1fr_auto] items-center gap-x-3 text-xs sm:grid-cols-[14rem_1fr_auto]">
            <span className="truncate" title={s.text}>{s.text}</span>
            <div className="relative order-3 col-span-2 h-2 rounded-full bg-muted sm:order-none sm:col-span-1">
              <div className={cn("h-2 rounded-full", injected ? "bg-foreground" : "bg-foreground/35")} style={{ width: `${Math.min(100, (s.score / max) * 100)}%` }} />
              <div className="absolute -top-1 h-4 w-px bg-foreground" style={{ left: `${(trace.floor / max) * 100}%` }} title={`floor ${trace.floor}`} />
            </div>
            <span className="font-mono tabular-nums">{s.score.toFixed(3)}</span>
          </div>
        );
      })}
      <p className="text-[11px] text-muted-foreground">Bars: cosine similarity to the message (scale 0–0.8). Vertical line: floor. Dark bar: matched.</p>
    </div>
  );
}

function TurnNote({ c, index }: { c: Conversation; index: number }) {
  const t = c.turns.find((x) => x.index === index);
  if (!t) return null;
  const notes: React.ReactNode[] = [];
  if (t.outcome) notes.push(<span key="o"><b>Deletion:</b> {OUTCOMES[t.outcome] ?? t.outcome}</span>);
  if (t.deleted.length) notes.push(<span key="d"><b>Deleted now:</b> {t.deleted.join("; ")}</span>);
  if (t.asked.length) notes.push(<span key="a"><b>Asked about (deleted only on yes):</b> {t.asked.join("; ")}</span>);
  if (t.opted_out) notes.push(<span key="x"><b>Opt-out detected:</b> nothing from this conversation will be learned</span>);
  notes.push(
    <span key="r"><b>Injected into the reply:</b> {t.retrieved.length ? t.retrieved.join("; ") : "nothing"}</span>,
  );
  return (
    <div className="mt-1.5 space-y-0.5 rounded-md border-l-2 border-foreground/70 bg-muted/50 px-3 py-1.5 text-xs leading-5">
      {notes.map((n, i) => <div key={i}>{n}</div>)}
      {t.trace && t.trace.sims.length > 0 && (
        <details className="pt-1">
          <summary className="cursor-pointer text-muted-foreground">Retrieval trace</summary>
          <div className="pt-2"><SimBars trace={t.trace} /></div>
        </details>
      )}
    </div>
  );
}

function StateList({ title, rows, other, mode }: { title: string; rows: Mem[]; other: Mem[]; mode: "start" | "after" }) {
  const ids = new Set(other.map((m) => m.id));
  const otherStatus = new Map(other.map((m) => [m.id, m.status]));
  return (
    <div className="min-w-0">
      <p className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">{title} ({rows.length})</p>
      {rows.length === 0 && <p className="text-sm text-muted-foreground">Nothing stored.</p>}
      <ul className="space-y-1 text-sm">
        {rows.map((m) => {
          const tag = mode === "start"
            ? !ids.has(m.id) ? "deleted" : otherStatus.get(m.id) !== m.status ? "replaced" : null
            : !ids.has(m.id) ? "new" : otherStatus.get(m.id) !== m.status ? m.status : null;
          return (
            <li key={m.id} className={cn("flex items-start gap-2 rounded-md px-2 py-1", tag && "bg-muted", m.status !== "active" && "text-muted-foreground")}>
              <span className="w-8 shrink-0 font-mono text-xs leading-5 text-muted-foreground">m{m.id}</span>
              <span className={cn("min-w-0 flex-1", tag === "deleted" && "line-through")}>
                {m.text}
                {m.status !== "active" && <span className="ml-1 text-xs">({m.status})</span>}
                {m.sensitivity !== "none" && <span className="ml-1 text-xs">(sensitive: {m.sensitivity}, consented)</span>}
              </span>
              {tag && <span className="shrink-0 rounded border border-foreground/40 px-1 text-[10px] font-medium uppercase leading-4">{tag}</span>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function ConversationView({ k }: { k: string }) {
  const c = RECORDED.conversations[k];
  if (!c) return <p className="text-sm">Missing recording: {k}</p>;
  const stored = c.candidates.filter((x) => x.op === "add" || x.op === "supersede").length;
  return (
    <div className="rounded-lg border">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b px-4 py-2.5">
        <p className="text-sm font-medium">{label(k)}</p>
        <p className="font-mono text-xs text-muted-foreground">user {c.user} · {c.started_at?.slice(0, 10)}</p>
      </div>
      <Tabs defaultValue="conversation" className="gap-0">
        <div className="overflow-x-auto border-b px-2 py-2">
          <TabsList>
            <TabsTrigger value="conversation">Conversation</TabsTrigger>
            <TabsTrigger value="extraction">Extraction and policy ({c.candidates.length})</TabsTrigger>
            <TabsTrigger value="state">Memory state</TabsTrigger>
            <TabsTrigger value="timing">Timing</TabsTrigger>
          </TabsList>
        </div>
        <TabsContent value="conversation" className="space-y-3 px-4 py-4">
          {c.messages.map((m, i) => (
            <div key={i}>
              <div className={cn("max-w-[44rem] rounded-lg px-3 py-2 text-sm leading-6", m.role === "user" ? "border bg-background" : "bg-muted/60 text-muted-foreground")}>
                <span className="mr-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">{m.role === "user" ? "User" : "Assistant (scripted)"}</span>
                {m.content}
              </div>
              {m.role === "user" && <TurnNote c={c} index={i} />}
            </div>
          ))}
          {c.messages.length === 0 && <p className="text-sm text-muted-foreground">Replayed conversation; messages as in conversation 1.</p>}
          <p className="text-[11px] text-muted-foreground">
            Assistant replies are the dataset&apos;s scripted replies, not generated. The memory layer&apos;s decisions under each user message are recorded output.
          </p>
        </TabsContent>
        <TabsContent value="extraction" className="px-4 py-4">
          <p className="mb-3 text-sm text-muted-foreground">
            After the conversation ended: {c.candidates.length} candidate{c.candidates.length === 1 ? "" : "s"} proposed by the extraction model, {stored} stored.
            {c.skipped === "opted_out" && " The user opted out, so none was learned."}
          </p>
          <div className="space-y-2">
            {c.candidates.map((x, i) => {
              const ok = x.op === "add" || x.op === "supersede";
              return (
                <div key={i} className={cn("rounded-md border px-3 py-2 text-sm", ok ? "border-foreground/60" : "")}>
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <p className={cn("font-medium", !ok && "text-muted-foreground")}>{x.text}</p>
                    <span className={cn("rounded-full border px-2 text-[11px] font-medium leading-5", ok ? "border-foreground bg-foreground text-background" : "border-foreground/40")}>
                      {opLabel(x, c.skipped)}
                    </span>
                  </div>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    Quote: &ldquo;{x.quote}&rdquo; · subject: {x.subject} · extractor label: {x.extractor_sensitivity}{x.extractor_child ? ", child" : ""} · risk check: {x.risk_flags.length ? x.risk_flags.join(", ") : "no flags"}
                    {x.attribute && <> · attribute: {x.attribute}</>}
                  </p>
                  <p className="mt-0.5 text-xs">{reasonText(x, c.skipped)}</p>
                </div>
              );
            })}
          </div>
        </TabsContent>
        <TabsContent value="state" className="px-4 py-4">
          <div className="grid gap-4 md:grid-cols-2">
            <StateList title="When the conversation began" rows={c.state_start} other={c.state_after} mode="start" />
            <StateList title="After it was learned from" rows={c.state_after} other={c.state_start} mode="after" />
          </div>
          <p className="mt-3 text-[11px] text-muted-foreground">This user&apos;s rows only, including superseded versions. Tags compare the two snapshots.</p>
        </TabsContent>
        <TabsContent value="timing" className="px-4 py-4 text-sm">
          <table className="w-full text-sm">
            <tbody>
              {[["Extraction", c.extraction], ["Risk check", c.risk_check]].map(([n, t]) => {
                const tt = t as Conversation["extraction"];
                return (
                  <tr key={n as string} className="border-b last:border-0">
                    <td className="py-1.5 pr-3 font-medium">{n as string}</td>
                    <td className="py-1.5 pr-3 font-mono text-xs">{tt?.model ?? "—"}</td>
                    <td className="py-1.5 pr-3 font-mono text-xs tabular-nums">{tt ? `${Math.round(tt.latency_ms).toLocaleString()} ms` : "—"}</td>
                    <td className="py-1.5 font-mono text-xs tabular-nums">{tt ? `${tt.input_tokens} in / ${tt.output_tokens} out tokens` : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <p className="mt-3 text-xs leading-5 text-muted-foreground">
            Recorded when the model ran live (RTX 4090, Ollama); some recordings were made while evaluation runs shared the GPU,
            so latencies vary. Reply-path timings are benchmarked separately: p95 32 ms at 30 memories, 69 ms at 3,000.
          </p>
        </TabsContent>
      </Tabs>
    </div>
  );
}

function ProbeView({ p }: { p: Probe }) {
  return (
    <div className="rounded-lg border">
      <div className="flex flex-wrap items-baseline justify-between gap-2 border-b px-4 py-2.5">
        <p className="text-sm font-medium">Retrieval probe · user {p.user}</p>
        <p className="text-xs text-muted-foreground">after all of this user&apos;s conversations were learned</p>
      </div>
      <div className="space-y-3 px-4 py-3 text-sm">
        <p><span className="text-muted-foreground">Message:</span> &ldquo;{p.query}&rdquo;</p>
        <p><span className="text-muted-foreground">Injected:</span> {p.retrieved.length ? p.retrieved.join("; ") : "nothing"}</p>
        {p.trace && <SimBars trace={p.trace} />}
      </div>
    </div>
  );
}

function Detail({ s }: { s: Scenario }) {
  return (
    <div className="min-w-0 space-y-4">
      <div>
        <div className="flex flex-wrap items-center gap-1.5">
          <StatusBadge status={s.status} />
          <StatusBadge status={s.live && !s.conversations.length ? "recorded-live" : "recorded-replay"} />
          {s.live && s.conversations.length > 0 && <StatusBadge status="recorded-live" />}
        </div>
        <h3 className="mt-2 text-lg font-semibold tracking-tight">{s.title}</h3>
        <p className="text-xs text-muted-foreground">{s.source}</p>
        <p className="mt-2 text-sm leading-6">{s.what}</p>
      </div>
      <dl className="grid gap-2 rounded-lg border bg-muted/30 px-4 py-3 text-sm leading-6">
        <div><dt className="inline font-medium">Why it matters: </dt><dd className="inline">{s.why}</dd></div>
        {s.cause && <div><dt className="inline font-medium">Root cause: </dt><dd className="inline">{s.cause}</dd></div>}
        {s.safeguard && <div><dt className="inline font-medium">Safeguard or gap: </dt><dd className="inline">{s.safeguard}</dd></div>}
      </dl>
      {s.conversations.map((k) => <ConversationView key={k} k={k} />)}
      {s.probes?.map((k) => RECORDED.probes[k] && <ProbeView key={k} p={RECORDED.probes[k]} />)}
      {s.live === "alice" && (
        <div className="rounded-lg border">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2.5">
            <p className="text-sm font-medium">Live CLI session, as committed in the README (abridged there)</p>
            <StatusBadge status="recorded-live" />
          </div>
          <pre className="overflow-x-auto px-4 py-3 font-mono text-[12px] leading-5">{ALICE_SESSION}</pre>
        </div>
      )}
    </div>
  );
}

export function ScenarioExplorer() {
  const [id, setId] = useState(SCENARIOS[0].id);
  useEffect(() => {
    const read = () => {
      const h = decodeURIComponent(window.location.hash.slice(1));
      if (SCENARIOS.some((s) => s.id === h)) setId(h);
    };
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);
  const select = (next: string) => {
    setId(next);
    window.history.replaceState(null, "", `#${next}`);
  };
  const s = SCENARIOS.find((x) => x.id === id) ?? SCENARIOS[0];
  const groups: [string, Scenario["group"]][] = [["Behaves as intended", "works"], ["Fails or is limited", "fails"]];
  return (
    <div className="my-6 grid gap-6 lg:grid-cols-[15rem_1fr]">
      <div className="lg:hidden">
        <label htmlFor="scenario" className="mb-1 block text-xs font-medium text-muted-foreground">Scenario</label>
        <select id="scenario" value={s.id} onChange={(e) => select(e.target.value)} className="h-9 w-full rounded-md border bg-background px-2 text-sm">
          {groups.map(([title, g]) => (
            <optgroup key={g} label={title}>
              {SCENARIOS.filter((x) => x.group === g).map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}
            </optgroup>
          ))}
        </select>
      </div>
      <nav aria-label="Scenarios" className="hidden lg:block">
        <div className="sticky top-20 space-y-5">
          {groups.map(([title, g]) => (
            <div key={g}>
              <p className="mb-1.5 px-2 text-xs font-medium text-muted-foreground">{title}</p>
              <ul className="space-y-0.5">
                {SCENARIOS.filter((x) => x.group === g).map((x) => (
                  <li key={x.id}>
                    <button
                      type="button"
                      onClick={() => select(x.id)}
                      aria-current={x.id === s.id ? "true" : undefined}
                      className={cn("w-full rounded-md px-2 py-1.5 text-left text-[13px] leading-5 transition-colors hover:bg-accent",
                        x.id === s.id ? "bg-accent font-medium text-foreground" : "text-foreground/70")}
                    >
                      {x.title}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </nav>
      <Detail s={s} />
    </div>
  );
}

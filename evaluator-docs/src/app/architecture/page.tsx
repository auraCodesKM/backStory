import type { Metadata } from "next";
import Link from "next/link";
import { DocPage, H2 } from "@/components/docs/doc-page";
import { ArchitectureExplorer } from "@/components/architecture/architecture-explorer";
import { Callout, SourceLink, StatusBadge } from "@/components/docs/primitives";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

export const metadata: Metadata = { title: "Architecture" };

const BUDGET = [
  { stage: "Request detection + retrieval + context", when: "every message", time: "p95 32 ms (30 memories) · 69 ms (3,000)", tokens: "query embedding only; injected context p95 ≈ 70 tokens", src: "bench.txt, traps_score.log" },
  { stage: "Deletion turn", when: "when a request is detected", time: "p95 65 ms (30) · 170 ms (3,000)", tokens: "none", src: "bench.txt" },
  { stage: "Extraction", when: "once per finished conversation", time: "p50 5.4 s idle GPU; 8.6–11.5 s shared", tokens: "≈1,400 in / 900 out", src: "README, report §8" },
  { stage: "Risk check", when: "once per finished conversation", time: "0.4–4.6 s across the 27 recorded examples (some while evaluations shared the GPU)", tokens: "≈790 in / 410 out", src: "report §8; recorded runs" },
  { stage: "Admission + storage", when: "once per finished conversation", time: "419 ms in the README's recorded live session", tokens: "none", src: "README chat trace" },
];

const WHO = [
  { decision: "Which facts are candidates", by: "Model (extraction)", note: "Proposal only; must quote the user." },
  { decision: "Whether a fact is sensitive", by: "Rules + both models", note: "Strictest label wins; any one can reject, none can admit alone." },
  { decision: "Whether a fact is stored", by: "Code (policy.admit)", note: "Every rejection has a reason." },
  { decision: "Whether a fact replaces another", by: "Code", note: "The model's link is refused unless the attributes match." },
  { decision: "What is injected into a reply", by: "Code + embedding similarity", note: "Floors and gates; no generative model." },
  { decision: "What is deleted", by: "Code only", note: "Similarity may offer; only a clear match or a \"yes\" deletes." },
];

export default function ArchitecturePage() {
  return (
    <DocPage
      href="/architecture/"
      title="System architecture"
      description="Three paths over one SQLite store. Models propose and measure similarity; deterministic code makes every decision that matters for privacy and deletion."
      toc={[
        { id: "explorer", title: "Interactive diagram" },
        { id: "budget", title: "Time and token budget" },
        { id: "who-decides", title: "Who decides what" },
        { id: "files", title: "Where it lives" },
      ]}
    >
      <H2 id="explorer">Interactive diagram</H2>
      <p>
        Learning happens after a conversation ends, so the 300 ms reply budget only covers retrieval and deletion. The
        diagram follows <SourceLink path="ARCHITECTURE.md" /> at the pinned commit.
      </p>
      <ArchitectureExplorer />
      <Callout title="What the diagram does not show">
        <p>
          The reply model itself (the assistant that answers the user) is outside this system: the memory layer hands it
          a context block. Multi-device sync, a queue of ingestion workers and a server store are designed but{" "}
          <strong>not built</strong>; see <Link href="/scaling/">Scaling and future work</Link>.
        </p>
      </Callout>

      <H2 id="budget">Time and token budget</H2>
      <p>
        Measured on one machine (RTX 4090, Ollama). Reply-path figures are from <code>cli.py bench</code>, 200 turns per
        size; per-conversation figures are from the final evaluation runs.
      </p>
      <div className="mt-4 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Stage</TableHead>
              <TableHead>Runs</TableHead>
              <TableHead>Time</TableHead>
              <TableHead>Tokens</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {BUDGET.map((b) => (
              <TableRow key={b.stage}>
                <TableCell className="whitespace-normal align-top font-medium">{b.stage}</TableCell>
                <TableCell className="whitespace-normal align-top text-muted-foreground">{b.when}</TableCell>
                <TableCell className="whitespace-normal align-top font-mono text-[13px]">{b.time}</TableCell>
                <TableCell className="whitespace-normal align-top text-[13px]">{b.tokens}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <p className="mt-3 text-sm text-muted-foreground">
        Sources: <SourceLink path="eval/results/r8/bench.txt" />, <SourceLink path="eval/results/r8/traps_score.log" />,
        report §8. The risk-check range is the recorded latency of the examples on <Link href="/recorded-runs/">Recorded runs</Link>, not a benchmark.
      </p>

      <H2 id="who-decides">Who decides what</H2>
      <div className="mt-4 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Decision</TableHead>
              <TableHead>Made by</TableHead>
              <TableHead>Note</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {WHO.map((w) => (
              <TableRow key={w.decision}>
                <TableCell className="whitespace-normal align-top font-medium">{w.decision}</TableCell>
                <TableCell className="whitespace-normal align-top">{w.by}</TableCell>
                <TableCell className="whitespace-normal align-top text-muted-foreground">{w.note}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <H2 id="files">Where it lives</H2>
      <ul className="list">
        <li><SourceLink path="memory/extract.py" />: extraction prompt, schema and grounding.</li>
        <li><SourceLink path="memory/verify.py" />: the independent risk check.</li>
        <li><SourceLink path="memory/policy.py" />: admission rules and request grammar, pure functions.</li>
        <li><SourceLink path="memory/memory.py" />: <code>ingest</code>, <code>handle_turn</code>, <code>forget</code>, update rules.</li>
        <li><SourceLink path="memory/store.py" />: all SQL, retrieval, tombstones, per-user scoping.</li>
        <li><SourceLink path="memory/llm.py" />: Ollama or any OpenAI-compatible endpoint; recorded-output cache.</li>
        <li><SourceLink path="cli.py" />: evaluator CLI; it has no logic of its own. <StatusBadge status="implemented" /></li>
      </ul>
    </DocPage>
  );
}

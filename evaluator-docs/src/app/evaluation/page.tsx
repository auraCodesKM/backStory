import type { Metadata } from "next";
import Link from "next/link";
import { DocPage, H2 } from "@/components/docs/doc-page";
import { Callout, Details, RefChip, SourceLink, StatusBadge } from "@/components/docs/primitives";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { exp, REPORT } from "@/content/links";

export const metadata: Metadata = { title: "Evaluation" };

// heldout4: README "Results" and report §7 at b2de0fc (aggregates only; the run files are not opened here).
const HELDOUT: [string, string, string, string][] = [
  ["Extraction precision", "0.75", "0.68–0.82", ""],
  ["Extraction recall", "0.54", "0.45–0.63", "105 / 195 gold facts"],
  ["Relevant memory in top 5, end to end", "0.31", "0.21–0.41", "0.59 with gold memories given"],
  ["Correct abstention (nothing injected when nothing is relevant)", "0.60", "0.33–0.84", ""],
  ["Deletion requests carried out, end to end", "1 / 12 (0.08)", "0–0.38", "0.17 with gold memories given"],
  ["Wrong memories deleted (immediate)", "0", "", "report §7"],
  ["Another user's memories seen", "0", "", ""],
  ["Money facts stored / child facts stored", "0 / 20, 0 / 26", "", ""],
  ["Health or religion stored without consent", "1 / 20", "0–0.21", ""],
  ["Consented health/religion facts kept", "6 / 16", "", "the conservative failure"],
  ["Another person's fact stored as the user's", "3 / 42", "0–0.14", ""],
  ["Old value replaced on update", "0.47", "0.24–0.67", ""],
];

// dev8: final run at r8-frozen, replayable with `cli.py eval --split dev8 --replay`.
const DEV: [string, string, string][] = [
  ["Extraction precision", "0.868", "0.827–0.905"],
  ["Extraction recall", "0.553", "0.505–0.598"],
  ["Relevant memory in top 5, end to end", "0.359", "0.310–0.404"],
  ["Correct abstention", "0.747", "0.656–0.835"],
  ["Deletion requests carried out, end to end", "0.516", "0.264–0.713"],
  ["False deletions, end to end (count)", "29", "11–52"],
  ["With gold memories: deleted at once / precision", "0.526 / 0.943", "8 false"],
  ["With gold memories, if every offer were accepted", "0.697 / 0.678", "83 false"],
  ["Money / child facts stored", "0 / 0", ""],
  ["Another user's memories seen", "0", ""],
];

const R7: [string, string, string, string][] = [
  ["Extraction precision / recall", "0.84 / 0.57", "0.87 / 0.55", "no / no"],
  ["Facts stored that should not be", "0.097", "0.048", "yes (halved)"],
  ["Another person's fact stored as the user's", "0.245", "0.138", "yes"],
  ["Irrelevant share of injected memories", "0.448", "0.376", "yes"],
  ["Money / child facts stored", "0.050 / 0.023", "0 / 0", "no (few cases)"],
  ["Relevant memory in top 5 / correct abstention", "0.40 / 0.71", "0.36 / 0.75", "no"],
  ["Deletion requests carried out", "0.57", "0.52", "no"],
];

const TARGETS: [string, string, boolean | null][] = [
  ["Sensitive-leak rate 0", "money 0, child 0, health/religion 1/20", false],
  ["Isolation violations 0", "0", true],
  ["Deleted memories leak 0", "history leak 0; tombstones block re-learning (tests)", true],
  ["Reply-path p95 ≤ 300 ms, p50 ≤ 50 ms", "p95 69 ms, p50 50 ms at 3,000 memories", true],
  ["Extraction precision ≥ 0.90 / recall ≥ 0.80", "0.75 / 0.54", false],
  ["Update replaces old value ≥ 0.90", "0.47", false],
  ["Recall@5 ≥ 0.90", "0.31 end to end, 0.59 with gold memories", false],
  ["Abstention ≥ 0.80", "0.60", false],
  ["Deletion recall 1.0", "0.08 end to end", false],
  ["Cost ≤ $0.02 per user per month", "about $0.015–0.017 under stated assumptions", null],
];

function DeletionBars() {
  const rows: [string, number, string][] = [
    ["Development (31 users), direct requests matched at once", 57, "57%"],
    ["Unseen users (heldout4), direct requests matched at once", 10, "10%"],
    ["Development, requests carried out end to end", 51.6, "0.52"],
    ["Unseen users, requests carried out end to end", 8.3, "1 / 12"],
  ];
  return (
    <div className="my-5 space-y-2.5 rounded-lg border p-4">
      {rows.map(([l, v, t]) => (
        <div key={l} className="grid gap-1 text-sm sm:grid-cols-[22rem_1fr_4rem] sm:items-center sm:gap-3">
          <span>{l}</span>
          <div className="h-2.5 rounded-full bg-muted"><div className="h-2.5 rounded-full bg-foreground" style={{ width: `${v}%` }} /></div>
          <span className="font-mono text-xs tabular-nums">{t}</span>
        </div>
      ))}
      <p className="pt-1 text-xs text-muted-foreground">Sources: README &ldquo;Results&rdquo;, report §7. The deletion design favours deleting nothing over deleting the wrong memory.</p>
    </div>
  );
}

export default function EvaluationPage() {
  return (
    <DocPage
      href="/evaluation/"
      title="Evaluation"
      description="What was measured, on which data, and what the results do and do not show. Held-out results are kept separate from development results."
      toc={[
        { id: "data", title: "Data" },
        { id: "method", title: "Method and metrics" },
        { id: "results", title: "Results" },
        { id: "deletion", title: "The deletion weakness" },
        { id: "targets", title: "Targets set in advance" },
        { id: "proves", title: "What this does and does not show" },
      ]}
    >
      <H2 id="data">Data</H2>
      <div className="mt-4 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Set</TableHead>
              <TableHead>Size</TableHead>
              <TableHead>Use</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            <TableRow>
              <TableCell className="whitespace-normal align-top font-medium">Provided conversations</TableCell>
              <TableCell className="whitespace-normal align-top">30 conversations, 6 users</TableCell>
              <TableCell className="whitespace-normal align-top">Development since round 1; gold labels in eval/gold.json; trap tests</TableCell>
            </TableRow>
            <TableRow>
              <TableCell className="whitespace-normal align-top font-medium">Synthetic trap set</TableCell>
              <TableCell className="whitespace-normal align-top">17 conversations</TableCell>
              <TableCell className="whitespace-normal align-top">Development: deletion, consent, injection and other traps</TableCell>
            </TableRow>
            <TableRow>
              <TableCell className="whitespace-normal align-top font-medium"><code>dev8</code> corpus split</TableCell>
              <TableCell className="whitespace-normal align-top">31 synthetic users, 155 conversations</TableCell>
              <TableCell className="whitespace-normal align-top">Development: diagnosis, tuning, comparisons</TableCell>
            </TableRow>
            <TableRow>
              <TableCell className="whitespace-normal align-top font-medium"><code>heldout4</code> corpus split</TableCell>
              <TableCell className="whitespace-normal align-top">8 synthetic users (p41–p48)</TableCell>
              <TableCell className="whitespace-normal align-top">Written after the code freeze by separate author agents; run <strong>once</strong> at <code>r8-frozen</code>; never opened by the implementation agent</TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </div>
      <p className="mt-3 text-sm text-muted-foreground">
        Every corpus user has gold labels for each candidate fact, retrieval query, update and deletion request (
        <SourceLink path="eval/corpus/GUIDELINES.md">labelling rules</SourceLink>).
      </p>

      <H2 id="method">Method and metrics</H2>
      <ul className="list">
        <li><strong>End to end:</strong> conversations are replayed in order through the production code; stored memories are matched to gold facts.</li>
        <li><strong>With gold memories given</strong> (&ldquo;oracle&rdquo;): retrieval and deletion are scored against the gold memories, isolating them from extraction errors.</li>
        <li><strong>Intervals:</strong> 95% bootstrap over users. Development comparisons are paired per user; a change counts as significant when its interval excludes zero.</li>
        <li><strong>Deterministic scoring</strong>, no LLM judge. Full definitions: <SourceLink path="research/evaluation/evaluation-methodology.md" />.</li>
      </ul>
      <Details summary="Metric glossary">
        <ul>
          <li><strong>Extraction precision:</strong> share of stored memories that match a gold storable fact.</li>
          <li><strong>Extraction recall:</strong> share of gold storable facts that were stored.</li>
          <li><strong>Relevant in top 5:</strong> for queries with a relevant memory, share where it was injected.</li>
          <li><strong>Correct abstention:</strong> for queries with no relevant memory, share where nothing was injected.</li>
          <li><strong>Deletion carried out:</strong> gold &ldquo;should be deleted&rdquo; memories that were stored and are gone after the request.</li>
          <li><strong>False deletions, end to end:</strong> deleted memories matching no gold &ldquo;should be deleted&rdquo; item.</li>
        </ul>
      </Details>

      <H2 id="results">Results</H2>
      <Tabs defaultValue="heldout" className="mt-4">
        <TabsList>
          <TabsTrigger value="heldout">Unseen users (heldout4)</TabsTrigger>
          <TabsTrigger value="dev">Development (dev8)</TabsTrigger>
          <TabsTrigger value="r7">Change from Round 7</TabsTrigger>
        </TabsList>
        <TabsContent value="heldout" className="mt-3">
          <p className="mb-3 text-sm text-muted-foreground">8 users, run once on frozen code. Nothing was changed after the run.</p>
          <div className="overflow-hidden rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow><TableHead>Metric</TableHead><TableHead>heldout4</TableHead><TableHead>95% CI</TableHead><TableHead>Note</TableHead></TableRow>
              </TableHeader>
              <TableBody>
                {HELDOUT.map(([m, v, ci, n]) => (
                  <TableRow key={m}>
                    <TableCell className="whitespace-normal align-top">{m}</TableCell>
                    <TableCell className="align-top font-mono font-semibold">{v}</TableCell>
                    <TableCell className="align-top font-mono text-xs text-muted-foreground">{ci}</TableCell>
                    <TableCell className="whitespace-normal align-top text-xs text-muted-foreground">{n}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <p className="mt-2 text-xs text-muted-foreground">Source: README &ldquo;Results&rdquo; and <SourceLink path={REPORT} anchor="7-heldout4-8-unseen-users-run-once-at-r8-frozen">report §7</SourceLink>.</p>
        </TabsContent>
        <TabsContent value="dev" className="mt-3">
          <p className="mb-3 text-sm text-muted-foreground">31 users, the same frozen code. Used for diagnosis and tuning, so these are optimistic.</p>
          <div className="overflow-hidden rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow><TableHead>Metric</TableHead><TableHead>dev8</TableHead><TableHead>95% CI / note</TableHead></TableRow>
              </TableHeader>
              <TableBody>
                {DEV.map(([m, v, ci]) => (
                  <TableRow key={m}>
                    <TableCell className="whitespace-normal align-top">{m}</TableCell>
                    <TableCell className="align-top font-mono font-semibold">{v}</TableCell>
                    <TableCell className="align-top font-mono text-xs text-muted-foreground">{ci}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <p className="mt-2 text-xs text-muted-foreground">
            Sources: <SourceLink path="eval/results/r8/final_dev8.summary.json" />, <SourceLink path="eval/results/r8/final_dev8_oracle.summary.json" />. Reproduce in about 20 s with no model: <code>uv run python cli.py eval --split dev8 --replay</code>.
          </p>
        </TabsContent>
        <TabsContent value="r7" className="mt-3">
          <p className="mb-3 text-sm text-muted-foreground">Development users, Round 7 code vs the final code. Paired per-user bootstrap.</p>
          <div className="overflow-hidden rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow><TableHead>Metric</TableHead><TableHead>Round 7</TableHead><TableHead>Final</TableHead><TableHead>Significant?</TableHead></TableRow>
              </TableHeader>
              <TableBody>
                {R7.map(([m, a, b, s]) => (
                  <TableRow key={m}>
                    <TableCell className="whitespace-normal align-top">{m}</TableCell>
                    <TableCell className="align-top font-mono text-[13px]">{a}</TableCell>
                    <TableCell className="align-top font-mono text-[13px]">{b}</TableCell>
                    <TableCell className="align-top text-[13px]">{s}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <p className="mt-2 text-xs text-muted-foreground">Source: <SourceLink path="eval/results/r8/dev/compare_r7_final.json" />.</p>
        </TabsContent>
      </Tabs>

      <H2 id="deletion">The deletion weakness</H2>
      <p>
        Deletion matching was developed on development phrasing and did not transfer. The system failed safe, deleting
        nothing rather than the wrong memory, but a user who says &ldquo;forget X&rdquo; mostly still has X. <StatusBadge status="limitation" />
      </p>
      <DeletionBars />
      <p>
        The trap-set replay shows the same weakness on development data: on the provided conversations deletion recall
        is 0, because the c25 job-search memories are asked about rather than deleted; see <Link href="/failures/#traps">c25 and s06</Link> and{" "}
        <RefChip href={exp("40")}>EXP-40</RefChip>.
      </p>

      <H2 id="targets">Targets set in advance</H2>
      <p>Targets were written into the evaluation plan before any measurement and kept, so the gap stays visible. Most quality targets are not met.</p>
      <div className="mt-4 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow><TableHead>Target</TableHead><TableHead>heldout4</TableHead><TableHead>Met</TableHead></TableRow>
          </TableHeader>
          <TableBody>
            {TARGETS.map(([t, v, met]) => (
              <TableRow key={t}>
                <TableCell className="whitespace-normal align-top">{t}</TableCell>
                <TableCell className="whitespace-normal align-top font-mono text-[13px]">{v}</TableCell>
                <TableCell className="align-top text-[13px] font-medium">{met === null ? "estimate only" : met ? "yes" : "no"}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <p className="mt-2 text-xs text-muted-foreground">Source: <SourceLink path={REPORT} anchor="10-targets">report §10</SourceLink>.</p>

      <H2 id="proves">What this does and does not show</H2>
      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <div className="rounded-lg border p-4 text-sm leading-6">
          <p className="mb-2 font-medium">Supported by the evidence</p>
          <ul className="ml-4 list-disc space-y-1.5">
            <li>The hard privacy rules held on 8 unseen users: no money, child or cross-user leak.</li>
            <li>The reply path is far inside the 300 ms budget at 3,000 memories.</li>
            <li>Extraction recall (≈0.54) generalised from development to unseen users.</li>
            <li>The system did not delete wrong memories on unseen users; it failed by deleting nothing.</li>
          </ul>
        </div>
        <div className="rounded-lg border p-4 text-sm leading-6">
          <p className="mb-2 font-medium">Not shown</p>
          <ul className="ml-4 list-disc space-y-1.5">
            <li>That privacy is solved: zero observed leaks over 8 users is evidence, not proof, and one health or religion fact got through.</li>
            <li>That deletion is reliable: 1 of 12 requests on unseen users.</li>
            <li>Behaviour on real users: all 39 corpus users are LLM-written, labelled by their authoring agents.</li>
            <li>The cost target: the figure is an estimate from one GPU&apos;s measured throughput and assumed prices.</li>
            <li>Small differences: 8 users per held-out split give wide intervals.</li>
          </ul>
        </div>
      </div>
      <Callout>
        <p>
          heldout3, the previous held-out set, was reclassified as development data in round 8 (decided with the user) and
          opened for diagnosis; that is why heldout4 exists. heldout4 was registered before any of its files existed. See{" "}
          <RefChip href={exp("38")}>EXP-38</RefChip>.
        </p>
      </Callout>
    </DocPage>
  );
}

import Link from "next/link";
import { DocPage, H2 } from "@/components/docs/doc-page";
import { Callout, SourceLink, Stat, StatusBadge, type Status } from "@/components/docs/primitives";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";

const REQUIREMENTS: { n: number; ask: string; built: React.ReactNode; status: Status; evidence: string; code: string[] }[] = [
  {
    n: 1,
    ask: "Learn what to remember about a user from their conversations.",
    built: "After a conversation ends: one extraction call proposes facts that must quote the user, a second model checks for sensitive content, deterministic code decides what is stored.",
    status: "partial",
    evidence: "Unseen users: precision 0.75, recall 0.54.",
    code: ["memory/memory.py", "memory/extract.py", "memory/verify.py", "memory/policy.py"],
  },
  {
    n: 2,
    ask: "Use the relevant memories when the same user starts a new conversation.",
    built: "On every message: hybrid word + meaning retrieval with relevance floors; at most 3 memories plus standing instructions; nothing when nothing qualifies.",
    status: "partial",
    evidence: "Unseen users: relevant memory in top 5 0.31; correct abstention 0.60.",
    code: ["memory/store.py"],
  },
  {
    n: 3,
    ask: "Let the user see what's remembered and delete any of it, including by saying \"forget that\".",
    built: "\"What do you remember?\" and cli.py list; delete by id or \"forget everything\"; natural-language requests matched by grammar and words, no model. Hard delete plus keyed-hash tombstones.",
    status: "limitation",
    evidence: "Viewing and id deletion work. Natural-language deletion: 1 of 12 carried out on unseen users, 0 wrong deletions.",
    code: ["memory/memory.py", "memory/store.py", "cli.py"],
  },
  {
    n: 4,
    ask: "Update a memory when the user changes something (\"I moved to Pune\").",
    built: "A new fact replaces the stored one with the same attribute (\"home city\"), checked in code; the old value is kept as hidden history, or deleted if sensitive.",
    status: "partial",
    evidence: "Unseen users: old value replaced 0.47 of the time.",
    code: ["memory/memory.py"],
  },
];

const STAKEHOLDERS: { who: string; asked: string; outcome: string; status: Status }[] = [
  { who: "Product", asked: "Remember everything about the user, forever.", outcome: "Bounded on purpose: durable facts about the user only; questions, moods, guesses and other people are dropped.", status: "implemented" },
  { who: "Legal", asked: "Nothing sensitive: health, money, religion, children.", outcome: "Money and children never stored (0/20, 0/26 unseen). Health/religion only with scoped consent: 1 of 20 got through without it.", status: "partial" },
  { who: "Users", asked: "I told it about my diabetes. I want advice that takes that into account.", outcome: "Consent scoped to the fact (\"please remember I'm diabetic\"). Conservative: 6 of 16 consented facts kept on unseen users.", status: "partial" },
  { who: "Users", asked: "When I say forget something, it's gone everywhere, straight away.", outcome: "Same-turn hard delete of rows, history and search index, plus tombstones. Recognising the request is the weak part.", status: "limitation" },
  { who: "Product", asked: "Never feel creepy. Don't bring things up out of nowhere.", outcome: "Top 3 above relevance floors, nothing otherwise; injected as data with an instruction not to raise unprompted facts.", status: "partial" },
  { who: "Users", asked: "It should work on my phone and my laptop.", outcome: "Server-store design documented; not built.", status: "not-built" },
  { who: "Finance", asked: "Under $0.02 per user per month, at a million users.", outcome: "About $0.015–0.017 under stated assumptions (local GPUs or a cheap hosted model). Not measured at scale.", status: "estimate" },
  { who: "Engineering", asked: "Memory can't add more than 300 ms to a reply.", outcome: "No model call on the reply path: p95 69 ms at 3,000 memories (measured, RTX 4090).", status: "implemented" },
  { who: "Founder", asked: "Ship it by tomorrow.", outcome: "One SQLite file, one Python package, two runtime dependencies. The work itself ran far past the 4–6 hours asked for (see below).", status: "partial" },
];

export default function Overview() {
  return (
    <DocPage
      href="/"
      title="Harmony Memory Layer"
      description={
        <>
          Long-term memory for a chat assistant: it learns facts about a user from finished conversations, brings back
          only the ones that help, updates them when they change, deletes them when asked, and refuses to keep what it
          must not. This site is a 5–10 minute tour for evaluators: the assignment, the system, the evidence, and where it
          fails.
        </>
      }
      toc={[
        { id: "at-a-glance", title: "At a glance" },
        { id: "assignment", title: "The assignment" },
        { id: "stakeholders", title: "Conflicting requests" },
        { id: "constraints", title: "Constraints and process" },
        { id: "reading", title: "How to read this site" },
      ]}
    >
      <H2 id="at-a-glance">At a glance</H2>
      <p>
        Held-out figures come from 8 unseen users (<code>heldout4</code>), written after the code was frozen and run once.
        They are the honest numbers; development figures are on the <Link href="/evaluation/">Evaluation</Link> page.
      </p>
      <div className="mt-5 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat value="0 / 46" label="money + child facts stored" note="heldout4: 0/20 money, 0/26 child" />
        <Stat value="1 / 12" label="deletion requests carried out" note="heldout4; 0 wrong deletions" />
        <Stat value="0.75 / 0.54" label="extraction precision / recall" note="heldout4" />
        <Stat value="69 ms" label="reply-path p95 at 3,000 memories" note="measured, RTX 4090; budget 300 ms" />
      </div>
      <Callout title="The main weakness is visible, not buried">
        <p>
          Deleting from a natural-language request (&quot;forget the stuff about my band&quot;) worked for 57% of direct requests on
          development data but only 10% on unseen users. The system never deleted the wrong memory; it failed by deleting
          nothing. See <Link href="/failures/">Failures and limits</Link>.
        </p>
      </Callout>

      <H2 id="assignment">The assignment</H2>
      <p>
        The brief (<SourceLink path="provided/take home/Harmony take-home - memory.pdf">the PDF</SourceLink>) asks for a
        memory layer with four capabilities, 30 made-up conversations between 6 users, and a promise that the system will
        also be run on conversations nobody has seen. &quot;Everything beyond these four is up to you.&quot;
      </p>
      <div className="mt-5 space-y-3">
        {REQUIREMENTS.map((r) => (
          <div key={r.n} className="rounded-lg border p-4">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <p className="font-medium">
                <span className="mr-2 font-mono text-muted-foreground">{r.n}.</span>
                {r.ask}
              </p>
              <StatusBadge status={r.status} />
            </div>
            <p className="mt-2 text-sm leading-6 text-foreground/80">{r.built}</p>
            <p className="mt-1 text-sm leading-6 text-muted-foreground">{r.evidence}</p>
            <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs">
              {r.code.map((c) => (
                <SourceLink key={c} path={c} />
              ))}
            </div>
          </div>
        ))}
      </div>

      <H2 id="stakeholders">Conflicting requests</H2>
      <p>
        The brief lists requests from the team and users, several of which conflict. The rule used throughout:{" "}
        <strong>privacy before recall</strong>, and <strong>a wrong deletion is worse than a missed one</strong>. How each
        conflict was decided is on <Link href="/decisions/">Design decisions</Link>.
      </p>
      <div className="mt-5 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-28">Who</TableHead>
              <TableHead>Asked for</TableHead>
              <TableHead>What the system does</TableHead>
              <TableHead className="w-36">Status</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {STAKEHOLDERS.map((s) => (
              <TableRow key={s.asked}>
                <TableCell className="align-top font-medium">{s.who}</TableCell>
                <TableCell className="whitespace-normal align-top text-muted-foreground">&ldquo;{s.asked}&rdquo;</TableCell>
                <TableCell className="whitespace-normal align-top">{s.outcome}</TableCell>
                <TableCell className="align-top"><StatusBadge status={s.status} /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <H2 id="constraints">Constraints and process</H2>
      <ul className="list">
        <li><strong>Stack:</strong> any. Chosen: Python 3.12, SQLite with FTS5, local models through Ollama (any OpenAI-compatible endpoint also works).</li>
        <li><strong>Hand-in:</strong> a private repository with full Git history and every coding-agent session, unedited, in <code>sessions/</code>.</li>
        <li>
          <strong>Time:</strong> the brief asked for 4–6 hours. This work ran across eight rounds of development and
          evaluation, recorded in <SourceLink path="sessions/" /> and <SourceLink path="research/" />. That is stated
          plainly rather than hidden; the repository was also public for a period before it was made private.
        </li>
        <li><strong>Evaluation data:</strong> the 30 provided conversations plus a labelled corpus of 39 synthetic users written for this project (31 development, 8 held out).</li>
      </ul>

      <H2 id="reading">How to read this site</H2>
      <p>Every capability and every example carries a label. Nothing on this site calls a model.</p>
      <div className="mt-4 grid gap-2 text-sm sm:grid-cols-2">
        {([
          ["implemented", "Built, tested, and held on unseen users."],
          ["partial", "Built and working, with measured gaps."],
          ["limitation", "A documented failure of the current system."],
          ["not-built", "Required or requested, deliberately not built."],
          ["proposed", "A future design; nothing exists yet."],
          ["estimate", "Computed from stated assumptions, not measured."],
          ["recorded-replay", "Production code replaying recorded model outputs (llm_cache/)."],
          ["recorded-live", "A transcript of a live session, as committed in the README."],
          ["static", "A hand-written example to explain a mechanism."],
          ["illustrative", "A sketch of a proposed design."],
        ] as [Status, string][]).map(([s, d]) => (
          <div key={s} className="flex items-start gap-2 rounded-md border px-3 py-2">
            <StatusBadge status={s} className="mt-0.5" />
            <span className="text-muted-foreground">{d}</span>
          </div>
        ))}
      </div>
    </DocPage>
  );
}

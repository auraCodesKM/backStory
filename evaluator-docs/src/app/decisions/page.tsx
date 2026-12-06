import type { Metadata } from "next";
import Link from "next/link";
import { DocPage, H2 } from "@/components/docs/doc-page";
import { Details, RefChip, StatusBadge } from "@/components/docs/primitives";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { adr, exp } from "@/content/links";

export const metadata: Metadata = { title: "Design decisions" };

type Decision = {
  id: string;
  title: string;
  decided: React.ReactNode;
  evidence: React.ReactNode;
  cost: React.ReactNode;
  rejected?: React.ReactNode;
  refs: [string, string][]; // [label, href]
};

const DECISIONS: Decision[] = [
  {
    id: "model-proposes",
    title: "The model proposes; code decides",
    decided: "The extraction model has no write access. It returns candidate facts; tested, deterministic code decides admission, updates, deletion and retrieval. A model label can only make a decision stricter.",
    evidence: "Language models read messy conversations well and guarantee nothing. Keeping decisions in code makes every rejection explainable (a recorded reason) and every guarantee testable: no cross-user reads, no deletion by a model, deleted facts never returning.",
    cost: "Rules are English-centred and miss unfamiliar phrasing; that is exactly where deletion fails on unseen users.",
    refs: [["ADR-07", adr("07")], ["ADR-20", adr("20")]],
  },
  {
    id: "privacy",
    title: "Privacy before recall: never money or children; health and religion only with scoped consent",
    decided: "Money, children and other sensitive categories are never stored, even with consent. Health and religion are stored only with consent given for that specific fact by the account holder, in or right after its sentence.",
    evidence: "\"…but you don't need to remember that\" had been taken as consent on development data, and consent for one fact covered an unrelated blood clot. Scoped consent fixed both (EXP-35). On unseen users: 0/20 money, 0/26 child facts stored.",
    cost: "Conservative: only 6 of 16 consented health facts were kept on unseen users, and 1 of 20 health or religion facts still got through without consent. Merged facts (\"took warfarin after a blood clot\") are kept whole.",
    refs: [["ADR-06", adr("06")], ["ADR-35", adr("35")], ["ADR-38", adr("38")], ["EXP-35", exp("35")]],
  },
  {
    id: "risk-check",
    title: "An independent second model can only reject",
    decided: "A smaller model (Gemma 4 E4B) answers yes/no per fact on money, child, health, religion and other sensitive content. Any yes rejects. Its subject and \"supported\" answers are recorded but not enforced.",
    evidence: "Rules alone caught 61 of 82 money facts; rules plus the check caught 81 of 82, and 98 of 98 health facts, while falsely flagging 6–7 of 678 storable facts (development). Qwen3-4B as the checker was worse and was rejected.",
    cost: "One more model call per conversation (≈790 in / 410 out tokens). It also flags harmless facts: the demo's \"runs in km\" was rejected as health.",
    rejected: "Enforcing its subject and \"supported\" answers: measured too noisy to enforce, so they are recorded only.",
    refs: [["ADR-34", adr("34")], ["EXP-34", exp("34")]],
  },
  {
    id: "boundaries",
    title: "Privacy boundaries: other people, other speakers, opt-out, isolation",
    decided: "A fact about someone else is not the user's memory; a relationship fact may only say who the person is to the user (and their job, home, studies or age). Text typed by someone else on the account is not learned. \"Don't save anything from this chat\" blocks the whole conversation. Every SQL statement is scoped to one user.",
    evidence: "Other person's facts stored as the user's fell from 0.245 to 0.138 on development data (significant); 3 of 42 on unseen users. Another user's memories seen: 0 on every run.",
    cost: "Some useful context about family is not kept; facts about adult children are sometimes dropped as possible child facts.",
    refs: [["ADR-09", adr("09")], ["ADR-38", adr("38")]],
  },
  {
    id: "retrieval",
    title: "Retrieval: gated hybrid, top 3, abstain when nothing is relevant",
    decided: "Word matches (BM25) must also pass a similarity gate; meaning-only matches need a higher floor; ranks are fused; at most 3 memories plus standing instructions; nothing when nothing qualifies. A static-vector fallback keeps the reply path model-free when the embedding model is slow or off.",
    evidence: "With gold memories, Qwen3-Embedding-0.6B raised top-5 recall from 0.58 to 0.62 and correct abstention from 0.73 to 0.81 over BM25 plus static vectors (development). Nomic and MiniLM gained less.",
    cost: "End to end, recall is low: 0.31 relevant-in-top-5 and 0.60 abstention on unseen users. Short messages (\"what should I cook tonight?\") miss stored preferences that sit just below the floor.",
    rejected: "Write-time key expansion (a model writes situations for each memory): raised BM25 recall but cut abstention 0.857 → 0.757, and attached some keys to the wrong memory.",
    refs: [["ADR-29", adr("29")], ["EXP-23", exp("23")], ["EXP-22", exp("22")], ["EXP-17", exp("17")]],
  },
  {
    id: "tombstones",
    title: "Deletion is a database operation with tombstones",
    decided: "A deletion removes the row, its older versions and its search-index entries in one transaction, and writes keyed-hash (HMAC) tombstones of the text and its word stems. Every later write is checked against them, from any path.",
    evidence: "\"Gone everywhere, straight away\" includes a replayed or re-synced conversation: without tombstones the same extraction would learn the fact again. The demo replays its first conversation after deletion and nothing returns.",
    cost: "The HMAC key must live outside the database and be managed; without it the store fails closed. Key rotation is designed, not built.",
    refs: [["ADR-08", adr("08")], ["ADR-23", adr("23")]],
  },
  {
    id: "deletion-safeguards",
    title: "Deletion safeguards: a clear match deletes; anything vaguer asks; similarity never deletes",
    decided: "A request that names one memory with every word deletes it at once (\"forget where I live\" also removes the old city). Partial, broad or several equal matches are listed and deleted only on \"yes\". Memories matched only by meaning are offered, never deleted.",
    evidence: "A wrong deletion is permanent (hard delete plus tombstone, so the fact cannot even be re-learned); a missed deletion can be corrected. On unseen users the design deleted 0 wrong memories. A narrower fix for trap case c25 was measured and rejected: it gained no recall on development data and deleted an unrelated memory (wrong deletions 29 → 30).",
    cost: "The largest gap in the product: 1 of 12 deletion requests carried out on unseen users. When the user moves on without answering a confirmation, nothing is deleted.",
    rejected: "Reading \"what I told you about X\" as \"everything about X\" (EXP-40). Deleting every offered memory without asking: with gold memories stored, the offered set (word and meaning matches together) has precision 0.678 on development data.",
    refs: [["ADR-24", adr("24")], ["ADR-37", adr("37")], ["EXP-37", exp("37")], ["EXP-40", exp("40")]],
  },
  {
    id: "models",
    title: "Model selection: local Qwen3.5-9B for extraction",
    decided: "Qwen3.5-9B (Ollama, Q4_K_M) extracts; Gemma 4 E4B checks risk; Qwen3-Embedding-0.6B embeds. Any OpenAI-compatible endpoint can be configured, but only these were evaluated.",
    evidence: "Against Qwen3-4B-Instruct end to end: questions stored 0.167 → 0.024; irrelevant share of injected memories 0.517 → 0.292 (both significant). Gemma 4 E4B was fastest but had the lowest recall, so it was reused as the checker.",
    cost: "10.3 GB of VRAM for the three models; p50 5.4 s per conversation on an idle GPU.",
    rejected: "Hosted Gemini Flash models: $0.030–0.057 per user per month at paid prices, over target, and every conversation would leave the device. Qwen3.5-4B and Granite 4.1 3B: lower recall, few update links.",
    refs: [["ADR-31", adr("31")], ["EXP-28", exp("28")], ["EXP-29", exp("29")], ["ADR-41", adr("41")]],
  },
  {
    id: "cost-latency",
    title: "Cost and latency: models run after the conversation, once",
    decided: "One extraction and one risk check per finished conversation, never per message and never on the reply path. The reply path does one embedding lookup with a 0.25 s timeout and a model-free fallback; deletion needs no model.",
    evidence: "Reply-path p95 69 ms at 3,000 memories against a 300 ms budget. Estimated cost about $0.015–0.017 per user per month at 1M users under stated assumptions (20 conversations a month; $0.40/GPU-hour, or a cheap hosted model).",
    cost: "Memories from a conversation are available only after it ends. The cost figure is an estimate: throughput was measured on one GPU (≈7.7 extractions a minute), not at scale.",
    rejected: "Per-message extraction: piloted on one development user, 7× input tokens and false admissions 0 → 18% (EXP-15).",
    refs: [["ADR-01", adr("01")], ["EXP-15", exp("15")]],
  },
  {
    id: "storage",
    title: "Storage: one SQLite file, no vector database",
    decided: "SQLite with FTS5, float16 vectors in the row, CHECK constraints, secure_delete. Store is the only SQL boundary.",
    evidence: "A per-user scan of 3,000 memories stays within the reply budget; a vector database would add operations without adding quality at this size. Two runtime dependencies.",
    cost: "Single machine; no multi-device sync. Porting to Postgres means porting one class.",
    refs: [["ADR-03", adr("03")]],
  },
];

const CONFLICTS = [
  ["Product \"remember everything\" vs Legal \"nothing sensitive\"", "Durable facts about the user only. Money and children: never. Health and religion: only with consent scoped to that fact."],
  ["Users \"diabetes-aware advice\" vs Legal", "\"Please remember I'm diabetic\" covers the diabetes, not a knee surgery mentioned earlier. \"You don't need to remember that\" is not consent."],
  ["Users \"gone everywhere, straight away\" vs accidental deletion", "Synchronous hard delete plus tombstones. Clear requests act at once; unclear ones ask. Similarity never deletes."],
  ["\"Never creepy\" vs helpful recall", "At most 3 memories, each above a relevance floor; nothing when nothing qualifies; the reply model is told not to raise facts the user did not."],
  ["Engineering 300 ms vs better models", "Models run after the conversation; the reply path stays at 69 ms p95 with 3,000 memories."],
  ["Finance $0.02 vs model quality", "Local open models; one extraction and one check per conversation."],
  ["Founder \"ship tomorrow\" vs phone and laptop", "One file and one package now; the multi-device server design is documented, not built."],
];

export default function DecisionsPage() {
  return (
    <DocPage
      href="/decisions/"
      title="Design and engineering decisions"
      description="The choices that shape the system, each with the evidence behind it, what it costs, and what was tried and rejected. Every claim links to its decision record or experiment."
      toc={[
        { id: "conflicts", title: "Stakeholder conflicts" },
        { id: "decisions", title: "Decisions in force" },
        { id: "rejected", title: "Tried and rejected" },
      ]}
    >
      <H2 id="conflicts">Stakeholder conflicts</H2>
      <p>
        Two rules decide every conflict: <strong>a missed preference costs one less helpful answer; a stored diagnosis
        without consent is a legal failure</strong>, and <strong>a wrong deletion is worse than a missed one</strong>.
      </p>
      <div className="mt-4 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-2/5">Tension</TableHead>
              <TableHead>Decision</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {CONFLICTS.map(([t, d]) => (
              <TableRow key={t}>
                <TableCell className="whitespace-normal align-top font-medium">{t}</TableCell>
                <TableCell className="whitespace-normal align-top">{d}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <H2 id="decisions">Decisions in force</H2>
      <p>
        Each card is a summary of a decision record in <code>DECISIONS.md</code>. Development figures are from the 31
        development users; unseen-user figures from <code>heldout4</code>.
      </p>
      <div className="mt-5 space-y-4">
        {DECISIONS.map((d) => (
          <section key={d.id} id={d.id} className="scroll-m-20 rounded-lg border">
            <div className="flex flex-wrap items-start justify-between gap-2 border-b px-4 py-3">
              <h3 className="!mt-0 text-[15px] font-semibold">{d.title}</h3>
              <div className="flex flex-wrap gap-1">
                {d.refs.map(([l, h]) => <RefChip key={l} href={h}>{l}</RefChip>)}
              </div>
            </div>
            <dl className="grid gap-3 px-4 py-3 text-sm leading-6">
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Decision</dt>
                <dd>{d.decided}</dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Evidence</dt>
                <dd>{d.evidence}</dd>
              </div>
              <div>
                <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Cost</dt>
                <dd>{d.cost}</dd>
              </div>
              {d.rejected && (
                <div>
                  <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Rejected</dt>
                  <dd className="text-muted-foreground">{d.rejected}</dd>
                </div>
              )}
            </dl>
          </section>
        ))}
      </div>

      <H2 id="rejected">Tried and rejected</H2>
      <p>Failed experiments are part of the record. Each was measured on development data before it was dropped.</p>
      <div className="mt-4 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Approach</TableHead>
              <TableHead>What happened</TableHead>
              <TableHead className="w-24">Record</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {[
              ["\"What I told you about X\" as an all-scope deletion", "Recall unchanged; one unrelated memory deleted (Langkawi retreat, matched only by topic label). Wrong deletions 29 → 30.", "EXP-40", exp("40")],
              ["Enumerate every fact first, then select", "Development recall up, but it did not transfer to tuning users: recall 0.29 → 0.22, precision 0.81 → 0.71; output tokens +60%.", "EXP-15", exp("15")],
              ["Write-time key expansion", "BM25 recall up, abstention 0.857 → 0.757; some keys attached to the wrong memory.", "EXP-22", exp("22")],
              ["Prompt variant v8b (relationship item adds job/home)", "Same recall and privacy as v8c, lower relationship recall (0.438 vs 0.539).", "ADR-39", adr("39")],
              ["TOON serialisation of the context block", "After its format explanation, no token saving at this size; an extra dependency.", "ADR-10", adr("10")],
              ["Hosted Gemini Flash as the default", "Over the $0.02 target at paid prices; every conversation leaves the device.", "ADR-31", adr("31")],
            ].map(([a, w, l, h]) => (
              <TableRow key={a}>
                <TableCell className="whitespace-normal align-top font-medium">{a}</TableCell>
                <TableCell className="whitespace-normal align-top">{w}</TableCell>
                <TableCell className="align-top"><RefChip href={h}>{l}</RefChip></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <Details summary="Did not generalise (development vs unseen users)">
        <ul>
          <li>Deletion matching was tuned on development phrasing: 57% of direct requests matched immediately there, 10% on <code>heldout4</code>.</li>
          <li>Extraction precision: 0.87 on development users, 0.75 on unseen users.</li>
          <li>Both are reported as they are; <code>heldout4</code> was not opened to diagnose them.</li>
        </ul>
      </Details>
      <p className="mt-6 text-sm text-muted-foreground">
        Status of each capability: <StatusBadge status="implemented" /> <StatusBadge status="partial" /> <StatusBadge status="limitation" /> — see the{" "}
        <Link href="/">overview</Link>.
      </p>
    </DocPage>
  );
}

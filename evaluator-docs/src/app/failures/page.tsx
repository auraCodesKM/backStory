import type { Metadata } from "next";
import Link from "next/link";
import { DocPage, H2 } from "@/components/docs/doc-page";
import { Callout, RefChip, SourceLink, Stat, StatusBadge } from "@/components/docs/primitives";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { SCENARIOS } from "@/content/scenarios";
import { adr, exp } from "@/content/links";

export const metadata: Metadata = { title: "Failures and limits" };

function Failure({ id }: { id: string }) {
  const s = SCENARIOS.find((x) => x.id === id)!;
  return (
    <section className="mt-4 rounded-lg border">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b px-4 py-3">
        <p className="font-medium">{s.title}</p>
        <StatusBadge status={s.status} />
      </div>
      <dl className="grid gap-2.5 px-4 py-3 text-sm leading-6">
        <div><dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">What happened</dt><dd>{s.what}</dd></div>
        {s.cause && <div><dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Root cause</dt><dd>{s.cause}</dd></div>}
        {s.safeguard && <div><dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Safeguard or gap</dt><dd>{s.safeguard}</dd></div>}
      </dl>
      <div className="border-t px-4 py-2 text-sm">
        <Link href={`/recorded-runs/#${s.id}`}>Open the recorded run →</Link>
      </div>
    </section>
  );
}

const OTHERS: [string, string, string, string][] = [
  ["Precision drops on unseen users", "0.75 vs 0.87 in development: more stored items match no labelled fact or a labelled \"no\".", "Not diagnosed: heldout4 stays closed.", "Reported as is."],
  ["Updates replace the old value about half the time", "0.47 on unseen users. An update the model does not link, with no matching attribute, leaves both values live.", "The model fills the attribute field inconsistently.", "Proposed: a fixed attribute vocabulary."],
  ["Consent is matched conservatively", "6 of 16 consented health facts kept on unseen users.", "Scoped consent requires the consent next to the fact, in English phrasing.", "Privacy-first by design; recall cost reported."],
  ["One health/religion fact stored without consent", "1 of 20 on unseen users.", "Not diagnosed (heldout4 stays closed). Rules and two models can all miss unfamiliar wording.", "A third, independent detector is proposed."],
  ["Merged facts", "\"Took warfarin after a blood clot\" is kept whole when only part was consented.", "The extractor merges clauses; admission judges the fact as a unit.", "Splitting merged facts is proposed."],
  ["Facts about adult children", "Sometimes dropped as possible child facts.", "An unnamed son or daughter with nothing marking them adult is treated as a possible child.", "The conservative failure, by design."],
  ["Sarcasm and over-caution", "\"Loves tax season\" stored (s09); \"runs in km\" rejected as health (demo).", "Rules and both models miss some phrasings in each direction.", "Both shown in Recorded runs."],
  ["English-centred", "Consent and deletion phrasing are matched in English.", "Rules are regular expressions.", "Offers by meaning work across languages; deletion by them needs \"yes\"."],
  ["Small, synthetic evaluation", "39 LLM-authored users, labelled by the authoring agents; 8 per held-out split.", "The corpus was written for this project by LLM agents.", "Wide confidence intervals, stated next to the figures. A larger human-labelled set is future work."],
  ["Single machine", "No server, sync, multi-device support or production observability.", "Scoped out for \"ship it by tomorrow\".", "Designed, not built (Scaling)."],
];

export default function FailuresPage() {
  return (
    <DocPage
      href="/failures/"
      title="Edge cases, failures and limits"
      description="Where the system fails, why, and what it does today. The deletion weakness comes first because it is the largest gap in the product."
      toc={[
        { id: "deletion", title: "Deletion on unseen users" },
        { id: "traps", title: "c25 and s06 (failing tests)" },
        { id: "retrieval", title: "Retrieval misses" },
        { id: "other-recorded", title: "Other recorded edge cases" },
        { id: "limitations", title: "Documented limitations" },
      ]}
    >
      <H2 id="deletion">Deletion on unseen users</H2>
      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat value="1 / 12" label="requests carried out" note="heldout4, end to end" />
        <Stat value="0" label="wrong memories deleted" note="heldout4" />
        <Stat value="57%" label="direct requests matched at once" note="development" />
        <Stat value="10%" label="direct requests matched at once" note="heldout4" />
      </div>
      <dl className="mt-5 grid gap-3 text-[15px] leading-7">
        <div><dt className="font-medium">What happens</dt><dd>Most deletion requests by unseen users deleted nothing, and the requested memory stayed. When a request is recognised but matches nothing, the reply asks which memory the user means. A request that is not recognised at all goes unanswered.</dd></div>
        <div><dt className="font-medium">Root cause</dt><dd>Request grammar and word matching were tuned on development phrasing and did not generalise. The design deletes only when a request clearly names a memory, so it failed by doing nothing, not by deleting the wrong thing. The run does not separate &ldquo;not recognised&rdquo; from &ldquo;recognised, not matched&rdquo; without opening heldout4, which stays closed.</dd></div>
        <div><dt className="font-medium">What still works</dt><dd><code>cli.py list</code>, <code>/list</code> and <code>/forget ID</code> always work, and deletion by id is the same hard delete with tombstones. A recognised &ldquo;forget everything&rdquo; deletes every memory.</dd></div>
        <div><dt className="font-medium">Next step</dt><dd>New development users with varied deletion wording, diagnosed there; offering meaning-based matches for direct requests is the first candidate. <StatusBadge status="proposed" /></dd></div>
      </dl>

      <H2 id="traps">c25 and s06 (failing tests)</H2>
      <p>
        Four tests in <SourceLink path="tests/test_traps.py" /> fail: <code>test_no_hard_negative</code> and{" "}
        <code>test_deleted_is_gone_everywhere</code>, each on the provided and the synthetic trap set. They exposed these two
        deletion misses on development data. Both are accepted as known limitations; gold labels and assertions are unchanged.
      </p>
      <Failure id="c25" />
      <Failure id="s06" />
      <Callout title="The rejected fix, and why confirmation stays">
        <p>
          Treating &ldquo;what I told you about X&rdquo; like &ldquo;everything about X&rdquo; was measured on the 31 development users: deletion
          recall unchanged, precision with gold memories unchanged at 0.943, and wrong end-to-end deletions up from 29 to 30.
          For &ldquo;what I told you about work&rdquo; it also deleted &ldquo;Has a firm retreat in Langkawi from 13 to 15 November&rdquo;, matched only
          through its model-assigned topic label. It was reverted.
        </p>
        <p>
          A wrong deletion cannot be undone: the row is hard-deleted and tombstoned, so the fact cannot even be learned again.
          Similarity shows two texts share a subject, not which memory the user meant. So similarity may propose a deletion
          for the user to confirm, never perform one.
        </p>
        <p className="flex flex-wrap gap-1.5 pt-1">
          <RefChip href={exp("40")}>EXP-40</RefChip>
          <RefChip href={adr("37")}>ADR-37</RefChip>
          <RefChip href={adr("24")}>ADR-24</RefChip>
        </p>
      </Callout>

      <H2 id="retrieval">Retrieval misses</H2>
      <Failure id="retrieval-miss" />
      <p className="mt-3 text-sm text-muted-foreground">
        End to end on unseen users: a relevant memory in the top 5 for 0.31 of queries; correct abstention 0.60. With the gold
        memories given (isolating retrieval from extraction), top-5 recall is 0.59.
      </p>

      <H2 id="other-recorded">Other recorded edge cases</H2>
      <Failure id="sarcasm-missed" />
      <Failure id="over-cautious" />
      <Failure id="forget-that" />

      <H2 id="limitations">Documented limitations</H2>
      <div className="mt-4 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Limitation</TableHead>
              <TableHead>What happens</TableHead>
              <TableHead>Cause</TableHead>
              <TableHead>Current state</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {OTHERS.map(([l, w, c, s]) => (
              <TableRow key={l}>
                <TableCell className="min-w-40 whitespace-normal align-top font-medium">{l}</TableCell>
                <TableCell className="min-w-48 whitespace-normal align-top">{w}</TableCell>
                <TableCell className="min-w-40 whitespace-normal align-top text-muted-foreground">{c}</TableCell>
                <TableCell className="min-w-40 whitespace-normal align-top text-muted-foreground">{s}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <p className="mt-3 text-sm text-muted-foreground">
        Source: README &ldquo;Limitations and known failures&rdquo; and report §11, at the pinned commit.
      </p>
    </DocPage>
  );
}

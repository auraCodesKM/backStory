import type { Metadata } from "next";
import Link from "next/link";
import { DocPage, H2 } from "@/components/docs/doc-page";
import { CodeBlock } from "@/components/docs/code-block";
import { Details, SourceLink, StatusBadge } from "@/components/docs/primitives";
import { RECORDED, reasonText } from "@/lib/recorded";

export const metadata: Metadata = { title: "How it works" };

function Step({ n, title, children }: { n: number; title: string; children: React.ReactNode }) {
  return (
    <div className="relative border-l pb-2 pl-6">
      <span className="absolute -left-3 top-0 flex size-6 items-center justify-center rounded-full border bg-background font-mono text-xs">{n}</span>
      <p className="font-medium leading-6">{title}</p>
      <div className="mt-1 text-[15px] leading-7 text-foreground/85">{children}</div>
    </div>
  );
}

export default function HowItWorksPage() {
  const c08 = RECORDED.conversations["real:c08"];
  const diabetes = c08.candidates.find((c) => c.text.startsWith("Diagnosed"))!;
  const c12 = RECORDED.conversations["real:c12"];
  const demo3 = RECORDED.conversations["demo:demo-c3"];
  const trip = demo3.turns[0];
  const s02 = RECORDED.conversations["synthetic:s02"];
  const moved = s02.candidates[0];

  const candidateJson = JSON.stringify(
    {
      text: diabetes.text,
      quote: diabetes.quote,
      subject: diabetes.subject,
      topic: diabetes.topic,
      attribute: diabetes.attribute,
      sensitive: diabetes.extractor_sensitivity,
      child: diabetes.extractor_child,
    },
    null,
    2,
  );

  return (
    <DocPage
      href="/how-it-works/"
      title="How it works"
      description="The life of a memory in six steps, each with a short example taken from the recorded runs."
      toc={[
        { id: "ingestion", title: "1. Ingestion" },
        { id: "extraction", title: "2. Extraction" },
        { id: "admission", title: "3. Admission" },
        { id: "retrieval", title: "4. Retrieval" },
        { id: "updates", title: "5. Updates" },
        { id: "deletion", title: "6. Deletion" },
      ]}
    >
      <p>
        Examples on this page are excerpts of <StatusBadge status="recorded-replay" /> output; the full conversations are in{" "}
        <Link href="/recorded-runs/">Recorded runs</Link>.
      </p>

      <H2 id="ingestion">1. Ingestion</H2>
      <div className="mt-4 space-y-4">
        <Step n={1} title="During the conversation, nothing is learned">
          Each user message passes through <code>handle_turn</code> in milliseconds: it can retrieve and delete, but it never
          calls a chat model and never writes a new memory.
        </Step>
        <Step n={2} title="When the conversation ends, it is learned from once">
          <code>ingest</code> runs the model calls outside any transaction, then writes every result together with a
          &ldquo;processed&rdquo; mark. A crash leaves nothing half-written; a second worker on the same conversation writes nothing.
        </Step>
        <Step n={3} title="Opt-outs and deletion requests come first">
          &ldquo;Don&apos;t save anything from this chat&rdquo; blocks the whole conversation (<Link href="/recorded-runs/#opt-out">c16</Link>).
          Deletion requests the live turn did not execute are executed by the same code.
        </Step>
      </div>

      <H2 id="extraction">2. Extraction</H2>
      <p>
        One call to <code>{c08.extraction?.model}</code> proposes candidate facts. Each must quote the user&apos;s own words; code
        then finds the source message from the quote. From provided conversation c08 (
        {c08.extraction ? `${Math.round(c08.extraction.latency_ms).toLocaleString()} ms, ${c08.extraction.input_tokens} in / ${c08.extraction.output_tokens} out tokens, recorded` : "recorded"}):
      </p>
      <CodeBlock lang="json" title="one recorded candidate (abridged fields)" code={candidateJson} />
      <p>
        A second model then answers yes/no per fact on money, child, health and religion. For this fact it flagged{" "}
        <code>{diabetes.risk_flags.join(", ") || "nothing"}</code>; the decision belongs to the next step.
      </p>

      <H2 id="admission">3. Admission</H2>
      <p>
        <SourceLink path="memory/policy.py" /> decides, and records a reason for every rejection. The same conversation
        stored the diabetes fact because the user said &ldquo;Please remember this for future advice&rdquo;:{" "}
        <em>{reasonText(diabetes, null)}</em>. Provided conversation c12 shows a mix:
      </p>
      <div className="mt-4 overflow-hidden rounded-lg border text-sm">
        {c12.candidates.map((c) => (
          <div key={c.text} className="flex flex-col gap-0.5 border-b px-4 py-2 last:border-0 sm:flex-row sm:items-baseline sm:justify-between sm:gap-4">
            <span className={c.op === "add" ? "font-medium" : "text-muted-foreground"}>{c.text}</span>
            <span className="shrink-0 text-xs">{reasonText(c, null)}</span>
          </div>
        ))}
      </div>
      <Details summary="All admission rules">
        <ul>
          <li>Dropped: questions or requests, hypotheticals, exaggeration and sarcasm, other people&apos;s facts, another person typing, transient states, &ldquo;always agree&rdquo;-style instructions.</li>
          <li>Children: a child word, a minor&apos;s age, a name from an earlier rejected child fact, or the model&apos;s child flag.</li>
          <li>Money and &ldquo;other&rdquo; sensitive (sexuality, politics, ethnicity, immigration, criminal record): never.</li>
          <li>Health and religion: consent that is affirmative, not negated, not a question, from the account holder, and in or right after the fact&apos;s sentence.</li>
          <li>Duplicates: ≥ 0.90 similar to a stored memory. Tombstones: a match to a deleted fact is refused.</li>
        </ul>
      </Details>

      <H2 id="retrieval">4. Retrieval</H2>
      <p>
        On every message: word matches (BM25, which must also pass a similarity gate) and meaning matches (similarity ≥{" "}
        {trip.trace?.floor}) are fused by rank; at most 3 are injected, and nothing if nothing qualifies. From the demo, third
        conversation:
      </p>
      <CodeBlock
        lang="text"
        title="recorded retrieval for “Any weekend trip ideas near home?”"
        code={`word matches:    ${trip.trace?.word.join("; ") || "none"}
meaning matches: ${trip.trace?.meaning.join("; ") || "none"}
similarities:    ${trip.trace?.sims.map((s) => `${s.text} ${s.score}`).join(" · ")}
injected:        ${trip.retrieved.join("; ") || "nothing"}`}
      />
      <p>
        The injected block is a short list marked as data, never instructions. The demo&apos;s first two questions in conversation 2
        (pre-run meal, cover letter) injected nothing, which is the intended abstention.
      </p>

      <H2 id="updates">5. Updates</H2>
      <p>
        A new fact replaces a stored one only if their attributes match; code checks the model&apos;s link. In synthetic s02 the
        user moves to Manchester:
      </p>
      <CodeBlock
        lang="text"
        title="recorded update"
        code={`candidate:  ${moved.text}   (attribute: ${moved.attribute || "—"}, change: ${moved.change})
decision:   ${moved.op}
before:     ${s02.state_start.filter((m) => m.status === "active").map((m) => m.text).join(" · ")}
after:      ${s02.state_after.filter((m) => m.status === "active").map((m) => m.text).join(" · ")}`}
      />
      <p>
        The old city is kept as hidden history (never injected); a sensitive old value would be deleted instead. On unseen
        users the old value was replaced only 0.47 of the time: an update the model does not link, with no matching attribute,
        leaves both values live. <StatusBadge status="partial" />
      </p>

      <H2 id="deletion">6. Deletion</H2>
      <p>On the same turn, by code alone. How clearly the request names a memory decides what happens:</p>
      <div className="mt-4 overflow-hidden rounded-lg border text-sm">
        {[
          ["Names one memory with every word", "Deleted now, with its older versions", "\"forget where I live\" (README session); demo \"my dietary preferences\""],
          ["\"everything about X\", \"all the … stuff\"", "Every memory matching X deleted now", "s15 \"forget everything about my health stuff\""],
          ["\"forget everything\" about me", "Every memory deleted; past conversations blocked", "s10 \"Clean slate please\""],
          ["Partial or several equal matches", "Listed; deleted only on \"yes\" next turn", "c25 \"what I told you about my job search\""],
          ["No word matches", "Closest in meaning offered (≥ 0.45); never deleted without \"yes\"", "a request in another language, e.g. Polish \"nie pamiętaj gdzie mieszkam\""],
          ["Nothing close", "Nothing deleted; the reply asks which memory", "demo \"please forget my half marathon\""],
          ["\"forget that\"", "The previous message is never learned; memories it mentioned are offered", "demo conversation 3"],
        ].map(([w, r, e]) => (
          <div key={w} className="grid gap-1 border-b px-4 py-2.5 last:border-0 sm:grid-cols-[1fr_1fr_1fr] sm:gap-4">
            <span className="font-medium">{w}</span>
            <span>{r}</span>
            <span className="text-muted-foreground">{e}</span>
          </div>
        ))}
      </div>
      <p>
        A deletion removes the row, its older versions and its search-index entries in one transaction, and leaves keyed-hash
        tombstones so the fact cannot be learned again from any path (
        <Link href="/recorded-runs/#tombstones">replayed conversation</Link>).
      </p>
    </DocPage>
  );
}

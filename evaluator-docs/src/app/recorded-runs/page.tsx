import type { Metadata } from "next";
import { DocPage, H2 } from "@/components/docs/doc-page";
import { ScenarioExplorer } from "@/components/scenarios/scenario-explorer";
import { CodeBlock } from "@/components/docs/code-block";
import { Callout, Details, SourceLink, StatusBadge } from "@/components/docs/primitives";
import { RECORDED } from "@/lib/recorded";

export const metadata: Metadata = { title: "Recorded runs" };

export default function RecordedRunsPage() {
  const p = RECORDED.provenance;
  return (
    <DocPage
      href="/recorded-runs/"
      title="Recorded test runs"
      description="Real system behaviour on the provided conversations, the synthetic trap set and the scripted demo: what the user said, what the model proposed, what the policy decided and why, the memory before and after, and recorded timings."
      toc={[
        { id: "explorer", title: "Scenario explorer" },
        { id: "provenance", title: "Where this data comes from" },
        { id: "reproduce", title: "Reproduce it" },
      ]}
    >
      <Callout title="Nothing here calls a model">
        <p>
          Every scenario is the production code in <code>memory/</code> replaying model outputs that were recorded when
          the models ran live (<code>llm_cache/</code>). The site shows that output; it does not simulate or generate
          it. One scenario adds a transcript of a live session, labelled <StatusBadge status="recorded-live" />.
        </p>
      </Callout>

      <H2 id="explorer">Scenario explorer</H2>
      <p>
        Pick a scenario. Each conversation has four tabs: the conversation with the memory layer&apos;s decision under every
        user message, the extracted candidates with their policy decisions, the memory state before and after, and timing.
        Scenarios can be linked directly, e.g. <code>/recorded-runs/#c25</code>.
      </p>
      <ScenarioExplorer />

      <H2 id="provenance">Where this data comes from</H2>
      <ul className="list">
        <li>
          <strong>Code:</strong> commit <code>{p.commit}</code>, with the production configuration: extraction{" "}
          <code>{p.extraction_model}</code>, risk check <code>{p.risk_model}</code>, embeddings <code>{p.embedding_model}</code>.
        </li>
        <li>
          <strong>Conversations:</strong> the 30 provided conversations (<SourceLink path="provided/take home/conversations.jsonl" />),
          the 17-conversation synthetic trap set (<SourceLink path="eval/synthetic.jsonl" />), replayed in time order exactly
          as <SourceLink path="eval/score.py" /> does, and the scripted demo (<SourceLink path="demo.py" />). All are development
          data; every person in them is made up. The unseen <code>heldout4</code> users are not used here.
        </li>
        <li>
          <strong>Model outputs:</strong> replayed from <code>llm_cache/</code>. The export replaces the model and embedding
          calls with functions that fail on a cache miss; it recorded <strong>{p.cache_misses} misses</strong>, so every
          decision shown is the recorded one.
        </li>
        <li>
          <strong>Check:</strong> the same replay reproduces the committed trap-set scores (
          <SourceLink path="eval/results/r8/traps_score.log" />) metric for metric.
        </li>
        <li>
          <strong>Display:</strong> the CLI withholds the text of facts rejected for privacy by default. This site shows
          them because the fixtures are synthetic, so the reason for each rejection can be checked.
        </li>
      </ul>
      <Details summary="What a scenario does not show">
        <ul>
          <li>Generated assistant replies: the replies are the dataset&apos;s scripted ones; the memory layer only supplies context.</li>
          <li>Live reply-path latency: replay timings are not representative, so the benchmark figures are quoted instead.</li>
          <li>Anything from <code>heldout4</code>: only its aggregate results are reported, on the Evaluation page.</li>
        </ul>
      </Details>

      <H2 id="reproduce">Reproduce it</H2>
      <p>
        From the memory-system repository root, with its Python environment (<code>uv sync</code>). No model or GPU is
        needed. The scripts live in this site&apos;s <code>scripts/</code> folder.
      </p>
      <CodeBlock
        lang="bash"
        title="regenerate src/data/recorded.json"
        code={`uv run python evaluator-docs/scripts/export_recorded.py evaluator-docs/scripts/out/recorded-full.json
uv run python evaluator-docs/scripts/select_scenarios.py evaluator-docs/scripts/out/recorded-full.json \\
    evaluator-docs/src/data/recorded.json`}
      />
      <p>The demo itself, and the committed trap-set scoring, run the same way:</p>
      <CodeBlock
        lang="bash"
        code={`uv run python cli.py demo                 # the scripted demo, from recorded outputs
uv run python -m eval.score --set both    # provided + synthetic trap sets`}
      />
    </DocPage>
  );
}

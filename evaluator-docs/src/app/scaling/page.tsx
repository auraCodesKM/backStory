import type { Metadata } from "next";
import Link from "next/link";
import { DocPage, H2 } from "@/components/docs/doc-page";
import { Callout, SourceLink, Stat, StatusBadge } from "@/components/docs/primitives";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { REPORT } from "@/content/links";

export const metadata: Metadata = { title: "Scaling and future work" };

const QUALITY_ROADMAP: [string, string, string][] = [
  [
    "1. Deletion matching on unseen phrasing",
    "Write new development users with varied deletion wording and diagnose there (heldout4 stays closed). Offering meaning-based matches for direct requests is the first candidate.",
    "limitation",
  ],
  [
    "2. Sensitive-content and consent detection",
    "Add a third, independent detector for sensitive content, consent phrasing in more languages, and splitting merged facts (e.g. \"took warfarin after a blood clot\").",
    "proposed",
  ],
  [
    "3. Attribution of other people's facts",
    "Handle relationship facts with several clauses so another person's preferences or traits do not leak into the user's store.",
    "proposed",
  ],
  [
    "4. Extraction recall without false memories",
    "Try a second pass over long messages for facts mentioned in passing; accept only if precision holds.",
    "proposed",
  ],
  [
    "5. Update and conflict resolution",
    "Use a fixed attribute vocabulary. Today the model fills the attribute field inconsistently, leaving both old and new values live about half the time.",
    "proposed",
  ],
  [
    "6. Retrieval and abstention",
    "Per-user calibration of relevance floors and query rewriting for short messages (\"what should I cook tonight?\").",
    "proposed",
  ],
  [
    "7. Evaluation",
    "Build a larger, human-labelled held-out set so confidence intervals become narrow enough to measure small differences.",
    "proposed",
  ],
];

const SCALE_DESIGN: [string, string][] = [
  [
    "Phone and laptop",
    "One logical store per user on a server. Devices send finished conversations and read context through an API. No memory lives only on a device, so deletion has one place to happen.",
  ],
  [
    "Background ingestion",
    "A queue of finished conversations and stateless workers. The processed mark and transactional tombstone check (both exist today) already make retries and concurrent workers safe.",
  ],
  [
    "Many users",
    "Postgres with a user_id partition key and row-level security in place of SQLite. Store is the only SQL boundary, so it is the only module to port. Add pgvector only once per-user scans stop being fast (they take milliseconds at 3,000 memories).",
  ],
  [
    "Encryption at rest & key rotation",
    "Per-user data keys wrapped by a KMS (destroying the key crypto-shreds backups). Store a key id with each tombstone so old keys can be kept for checking only during rotation.",
  ],
  [
    "Auditable deletion",
    "An append-only log of deletion events: user, memory ids, time, confirmed question. Ids and hashes only, never the text.",
  ],
  [
    "Schema, model versioning & tenancy",
    "Each memory records the prompt and model version that wrote it; migrations are additive columns (as round 8 did with attribute). A tenant id sits above user_id with separate keys per tenant.",
  ],
];

export default function ScalingPage() {
  return (
    <DocPage
      href="/scaling/"
      title="Scaling and future work"
      description="What is needed to fix the measured gaps, and the server-side architecture designed for multi-device and million-user scale. None of the scale architecture is built yet."
      toc={[
        { id: "quality", title: "Quality work, in order" },
        { id: "architecture", title: "Multi-device and scale design" },
        { id: "cost", title: "Throughput and cost at 1M users" },
      ]}
    >
      <H2 id="quality">Quality work, in order</H2>
      <p>
        Ranked by expected value from the <Link href="/evaluation/">heldout4 evaluation</Link> and{" "}
        <Link href="/failures/">known failures</Link>.
      </p>
      <div className="mt-4 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-64">Area</TableHead>
              <TableHead>Next step</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {QUALITY_ROADMAP.map(([area, next]) => (
              <TableRow key={area}>
                <TableCell className="whitespace-normal align-top font-medium">{area}</TableCell>
                <TableCell className="whitespace-normal align-top">{next}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <H2 id="architecture">Multi-device and scale design</H2>
      <p>
        The current system is single-machine SQLite, scoped out for &ldquo;ship it by tomorrow&rdquo;. The multi-device
        and multi-user design is documented in{" "}
        <SourceLink path="ARCHITECTURE.md" anchor="future-scale-architecture-documented-not-built" /> and{" "}
        <StatusBadge status="not-built" />.
      </p>
      <div className="mt-4 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-52">Need</TableHead>
              <TableHead>Designed approach</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {SCALE_DESIGN.map(([need, design]) => (
              <TableRow key={need}>
                <TableCell className="whitespace-normal align-top font-medium">{need}</TableCell>
                <TableCell className="whitespace-normal align-top">{design}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>

      <H2 id="cost">Throughput and cost at 1M users</H2>
      <p>
        Resource numbers below are measured on one RTX 4090 (<SourceLink path="eval/results/r8/bench.txt" />). Cost at
        1,000,000 users is an <StatusBadge status="estimate" /> from those measurements and stated price assumptions,
        not a production measurement.
      </p>
      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat value="10.3 GB" label="resident VRAM" note="qwen3.5:9b + gemma4:e4b + qwen3-embedding:0.6b" />
        <Stat value="~7.7 / min" label="extractions on 1 GPU" note="Ollama serves one request per model at a time" />
        <Stat value="4.2 KB" label="storage per memory" note="with vectors (1.4 KB without); 60–83 KB/user" />
        <Stat value="$0.015–0.017" label="est. / user / month" note="budget ≤ $0.02; stated assumptions below" />
      </div>
      <Callout title="Assumptions behind the $0.015–$0.017 estimate">
        <ul className="ml-4 list-disc space-y-1.5">
          <li>
            <strong>Usage:</strong> 20 conversations per user per month (≈ 670,000 conversations/day at 1M users).
          </li>
          <li>
            <strong>Local GPUs ($0.017/user/mo):</strong> 1 GPU handles ≈ 11,000 conversations/day at the measured rate,
            so ≈ 60 GPUs at an assumed $0.40/GPU-hour ≈ $17,000/month. A batching inference server (e.g. vLLM) would
            raise throughput per GPU, but was not measured.
          </li>
          <li>
            <strong>Hosted equivalent ($0.015/user/mo):</strong> ≈ 2,200 input and ≈ 1,300 output tokens per conversation
            (extraction + risk check) at an assumed $0.10/1M input and $0.40/1M output tokens. Hosting sends every
            conversation to a third party.
          </li>
        </ul>
        <p className="mt-2 text-xs text-muted-foreground">
          Source: <SourceLink path={REPORT} anchor="8-latency-cost-and-resources" />.
        </p>
      </Callout>
    </DocPage>
  );
}

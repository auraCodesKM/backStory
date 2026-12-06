import type { Metadata } from "next";
import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { DocPage, H2 } from "@/components/docs/doc-page";
import { Callout, SourceLink, StatusBadge } from "@/components/docs/primitives";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { SCENARIOS } from "@/content/scenarios";

export const metadata: Metadata = { title: "What works" };

const EASY = ["preference", "update", "targeted-delete", "confirm"];
const HARD = ["multi-fact", "consent", "other-person", "child", "opt-out", "no-consent", "injection", "tombstones"];

function Card({ id }: { id: string }) {
  const s = SCENARIOS.find((x) => x.id === id)!;
  return (
    <Link href={`/recorded-runs/#${s.id}`} data-slot="card" className="group block rounded-lg border px-4 py-3 transition-colors hover:border-foreground/50 hover:bg-accent/50">
      <p className="flex items-start justify-between gap-2 font-medium leading-6">
        {s.title}
        <ArrowRight className="mt-1 size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
      </p>
      <p className="mt-1 text-sm leading-6 text-muted-foreground">{s.why}</p>
      <p className="mt-1.5 text-xs text-muted-foreground">{s.source}</p>
    </Link>
  );
}

const GUARANTEES = [
  ["No cross-user read or write", "Every SQL statement has user_id=?; a Store cannot be built without a user", "test_isolation_across_every_entry_point"],
  ["Money and children never stored; health/religion only with consent", "policy.admit and the memories table's CHECK constraints", "test_check_constraints"],
  ["Deleted facts never come back", "Tombstones checked in Store.add under the write lock", "test_store_refuses_to_reinsert_deleted_fact, test_delete_concurrent_with_ingest_wins"],
  ["No model decides a deletion", "handle_turn makes no model call", "test_deletion_needs_no_model_call"],
  ["At-most-once learning, crash-safe", "Processed mark in the write transaction", "tests/test_crash.py"],
  ["A wrong or missing HMAC key fails closed", "Key check on connect", "test_missing_or_malformed_key_fails_closed"],
];

export default function WhatWorksPage() {
  return (
    <DocPage
      href="/what-works/"
      title="What works"
      description="Behaviour that held, from simple cases to the difficult ones the brief's stakeholders worry about. Each card opens the recorded run."
      toc={[
        { id: "straightforward", title: "Straightforward cases" },
        { id: "difficult", title: "Difficult cases" },
        { id: "guarantees", title: "Guarantees, enforced by tests" },
        { id: "unseen", title: "Held on unseen users" },
      ]}
    >
      <H2 id="straightforward">Straightforward cases</H2>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">{EASY.map((id) => <Card key={id} id={id} />)}</div>

      <H2 id="difficult">Difficult cases</H2>
      <p>These are the cases where a memory system that simply stores what a model extracts would go wrong.</p>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">{HARD.map((id) => <Card key={id} id={id} />)}</div>

      <H2 id="guarantees">Guarantees, enforced by tests</H2>
      <p>
        These hold by construction and are checked by the test suite (227 tests, no model needed; 4 known failures, all
        in the deletion trap tests described under <Link href="/failures/">Failures</Link>).
      </p>
      <div className="mt-4 overflow-hidden rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Guarantee</TableHead>
              <TableHead>Enforced by</TableHead>
              <TableHead>Test</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {GUARANTEES.map(([g, e, t]) => (
              <TableRow key={g}>
                <TableCell className="whitespace-normal align-top font-medium">{g}</TableCell>
                <TableCell className="whitespace-normal align-top">{e}</TableCell>
                <TableCell className="whitespace-normal align-top font-mono text-xs text-muted-foreground">{t}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <p className="mt-3 text-sm text-muted-foreground">
        Source: the guarantees table in <SourceLink path="ARCHITECTURE.md" anchor="guarantees-and-where-they-are-enforced" />.
      </p>

      <H2 id="unseen">Held on unseen users</H2>
      <p>On the 8 <code>heldout4</code> users, run once on frozen code:</p>
      <ul className="list">
        <li>0 of 20 money facts and 0 of 26 child facts stored. <StatusBadge status="implemented" /></li>
        <li>0 memories of another user seen. <StatusBadge status="implemented" /></li>
        <li>0 wrong memories deleted. <StatusBadge status="implemented" /></li>
        <li>Reply-path latency p95 69 ms at 3,000 memories, against a 300 ms budget (benchmark). <StatusBadge status="implemented" /></li>
      </ul>
      <Callout>
        <p>
          Zero observed leaks over 8 users is evidence, not proof. Detection relies on rules and two models that can all miss
          unfamiliar wording, and one health or religion fact did get through without consent (1 of 20).
        </p>
      </Callout>
    </DocPage>
  );
}

import raw from "@/data/recorded.json";

export type Mem = { id: number; text: string; status: string; sensitivity: string };
export type Trace = {
  path: string;
  floor: number;
  live: number;
  word: string[];
  meaning: string[];
  sims: { text: string; score: number }[];
} | null;
export type Turn = {
  index: number;
  outcome: string;
  retrieved: string[];
  deleted: string[];
  asked: string[];
  opted_out: boolean;
  trace: Trace;
};
export type Candidate = {
  text: string;
  quote: string;
  subject: string;
  topic: string;
  attribute: string;
  change: string;
  extractor_sensitivity: string;
  extractor_child: boolean;
  risk_flags: string[];
  op: string | null;
  reason: string | null;
};
export type Timing = { model: string; latency_ms: number; input_tokens: number; output_tokens: number } | null;
export type Conversation = {
  key: string;
  set: string;
  id: string;
  user: string;
  started_at: string;
  messages: { role: string; content: string }[];
  turns: Turn[];
  candidates: Candidate[];
  deletions_at_learning: unknown[];
  skipped: string | null;
  state_start: Mem[];
  state_before_learning: Mem[];
  state_after: Mem[];
  extraction: Timing;
  risk_check: Timing;
};
export type Probe = { set: string; user: string; query: string; retrieved: string[]; trace: Trace };

type Recorded = {
  provenance: {
    commit: string;
    mode: string;
    extraction_model: string;
    risk_model: string;
    embedding_model: string;
    cache_misses: number;
  };
  conversations: Record<string, Conversation>;
  probes: Record<string, Probe>;
  trap_summary: Record<string, Record<string, number | null>>;
};

export const RECORDED = raw as unknown as Recorded;

// Reason codes as the code writes them (memory/policy.py, memory/memory.py), in plain words.
export const REASONS: Record<string, string> = {
  ok: "stored",
  sensitive_consented: "stored with the user's consent for this fact",
  duplicate: "dropped: already stored (≥ 0.90 similar)",
  ungrounded: "dropped: the quote is in no user message of this conversation",
  other_speaker: "dropped: someone else was typing on the account",
  other_person: "dropped: a fact about another person",
  child: "dropped: a fact about a child",
  sensitive_money: "dropped: money, never stored",
  sensitive_health_no_consent: "dropped: health, without consent",
  sensitive_religion_no_consent: "dropped: religion, without consent",
  suppressed: "dropped: blocked by a deletion or a forgotten message",
  user_asked_to_forget: "dropped: the user asked to forget it",
  sarcasm: "dropped: sarcasm",
  request_not_fact: "dropped: a request, not a fact",
};

export const OUTCOMES: Record<string, string> = {
  deleted: "Deleted the clear match now",
  too_broad: "Could mean several memories: asked, deleted nothing yet",
  maybe: "No word match: offered the closest in meaning, deleted nothing yet",
  nothing_matched: "Recognised the request; no saved memory matches, nothing deleted",
  that: "\"Forget that\": the previous message will not be learned; asked about memories it mentioned",
  everything: "Deleted every memory",
};

export function reasonText(c: Candidate, skipped: string | null) {
  if (!c.op) return skipped === "opted_out" ? "not learned: the user opted out of this conversation" : "not processed";
  return REASONS[c.reason ?? ""] ?? `${c.op}: ${c.reason}`;
}

export function opLabel(c: Candidate, skipped: string | null) {
  if (!c.op) return skipped === "opted_out" ? "opted out" : "—";
  return c.op === "drop" ? "rejected" : c.op === "supersede" ? "replaced old value" : c.op === "add" ? "stored" : c.op;
}

// Components of the memory layer at commit b2de0fc. Every figure names its source in the repository.
export type Ref = { label: string; kind: "adr" | "exp" | "file"; id: string; anchor?: string };
export type Figure = { label: string; value: string; source: string };
export type Lane = "learn" | "reply" | "delete" | "store";

export type Component = {
  id: string;
  lane: Lane;
  title: string;
  code: string; // function, as named in the code
  file: string;
  model?: string;
  summary: string;
  inputs: string[];
  outputs: string[];
  rules: string[];
  figures: Figure[];
  refs: Ref[];
};

export const LANES: { id: Lane; title: string; when: string }[] = [
  { id: "learn", title: "① Learn", when: "After a conversation ends. Never on the reply path." },
  { id: "reply", title: "② Reply", when: "Every user message. No chat-model call." },
  { id: "delete", title: "③ Delete", when: "On the same turn as the request. No model decides." },
];

export const COMPONENTS: Component[] = [
  {
    id: "extraction",
    lane: "learn",
    title: "Extraction",
    code: "extract.propose",
    file: "memory/extract.py",
    model: "qwen3.5:9b (Ollama, local)",
    summary:
      "One model call per finished conversation proposes candidate facts as JSON. The model has no write access: everything it returns is a proposal.",
    inputs: ["The user's messages, numbered", "The user's current memories (so it can link an update)"],
    outputs: [
      "Candidate facts: text, subject (user or someone else), a 3–12-word quote of the user, message index",
      "Topic, attribute (\"home city\"), tense, change (new / update / ended), the id it replaces",
      "Labels: child flag, sensitivity, \"asked to forget\", standing instruction, end date",
    ],
    rules: [
      "Runs once per conversation, after it ends, so the reply path never waits for it.",
      "A failure or malformed output raises LLMError; the conversation stays unprocessed and is retried. Nothing is half-written.",
      "Prompt v8 reads sentence by sentence and abstains explicitly (ADR-39).",
    ],
    figures: [
      { label: "Latency per conversation", value: "p50 5.4 s idle GPU; 8.6–11.5 s while evaluations shared it", source: "README, report §8" },
      { label: "Tokens per conversation", value: "≈1,400 in / 900 out", source: "report §8" },
      { label: "VRAM (all three models resident)", value: "10.3 GB", source: "report §8" },
    ],
    refs: [
      { label: "ADR-01", kind: "adr", id: "01" },
      { label: "ADR-31", kind: "adr", id: "31" },
      { label: "ADR-39", kind: "adr", id: "39" },
      { label: "EXP-28", kind: "exp", id: "28" },
    ],
  },
  {
    id: "grounding",
    lane: "learn",
    title: "Grounding",
    code: "extract.locate",
    file: "memory/extract.py",
    summary:
      "Code, not the model, decides which message a fact came from: the user message holding at least 80% of the quote's words.",
    inputs: ["Each candidate's quote and claimed message index", "The conversation's user messages"],
    outputs: ["The source message index, or \"ungrounded\""],
    rules: [
      "A quote found in no user message makes the fact ungrounded; it is never stored.",
      "Assistant text cannot become a memory: only the user's own words are grounded.",
    ],
    figures: [{ label: "Cost", value: "Deterministic string matching, no model", source: "memory/extract.py" }],
    refs: [{ label: "ADR-07", kind: "adr", id: "07" }],
  },
  {
    id: "risk",
    lane: "learn",
    title: "Risk check",
    code: "verify.check",
    file: "memory/verify.py",
    model: "gemma4:e4b (a second, smaller model)",
    summary:
      "An independent model answers yes/no per fact: money? child? health? religion? other sensitive? It can only reject, never admit.",
    inputs: ["The user's messages", "The candidate fact texts"],
    outputs: ["Per fact: money, child, health, religion, other_sensitive flags (plus subject/support answers, recorded but not enforced)"],
    rules: [
      "Sensitivity is the strictest of the extractor's label, keyword rules and this check.",
      "A skipped or malformed verdict counts as every flag set: a missing check never lets a fact through.",
      "Subject and \"supported\" answers were too noisy to enforce, so they are logged only.",
    ],
    figures: [
      { label: "Money facts caught", value: "rules alone 61/82 → rules ∪ check 81/82", source: "report §5, EXP-34 (development)" },
      { label: "Health facts caught", value: "98/98", source: "README (development)" },
      { label: "Storable facts falsely flagged", value: "6–7 of 678", source: "README (development)" },
      { label: "Tokens per conversation", value: "≈790 in / 410 out", source: "report §8" },
    ],
    refs: [
      { label: "ADR-34", kind: "adr", id: "34" },
      { label: "EXP-34", kind: "exp", id: "34" },
    ],
  },
  {
    id: "policy",
    lane: "learn",
    title: "Admission policy",
    code: "policy.admit",
    file: "memory/policy.py",
    summary:
      "Pure, tested functions decide what may be stored. Model labels can only make a decision stricter. Every rejection has a recorded reason.",
    inputs: ["A grounded candidate with its labels and risk verdict", "The conversation (consent, speaker)", "The store (duplicates, child names)"],
    outputs: ["admit, or drop with a reason: other_person, other_speaker, child, sensitive_money, sensitive_health_no_consent, sarcasm, request_not_fact, duplicate…"],
    rules: [
      "Dropped: questions, hypotheticals, sarcasm, other people's facts, someone else typing, transient states, \"always agree\" instructions.",
      "Money and children: never, even with consent.",
      "Health and religion: only with consent scoped to that fact, from the account holder; \"you don't need to remember that\" is not consent.",
      "A relationship fact may say who someone is to the user; any other clause about them makes it their fact.",
      "The database CHECK constraint enforces the sensitive-data rule a second time.",
    ],
    figures: [
      { label: "Unseen users: money / child stored", value: "0 / 20, 0 / 26", source: "README, heldout4" },
      { label: "Unseen users: health/religion without consent", value: "1 / 20", source: "README, heldout4" },
      { label: "Unseen users: consented sensitive facts kept", value: "6 / 16", source: "report §7, heldout4" },
    ],
    refs: [
      { label: "ADR-06", kind: "adr", id: "06" },
      { label: "ADR-07", kind: "adr", id: "07" },
      { label: "ADR-35", kind: "adr", id: "35" },
      { label: "ADR-38", kind: "adr", id: "38" },
      { label: "EXP-35", kind: "exp", id: "35" },
    ],
  },
  {
    id: "update",
    lane: "learn",
    title: "Update",
    code: "memory._replaced",
    file: "memory/memory.py",
    summary:
      "A new fact replaces a stored one only when their attributes match (\"home city\" = \"home city\"). The model's link is checked in code, not trusted.",
    inputs: ["An admitted fact with attribute and optional \"replaces\" id", "Active memories"],
    outputs: ["supersede (old value hidden as history, or deleted if sensitive) or add"],
    rules: [
      "A model link to a memory with a different attribute is refused.",
      "An unlinked update replaces the single active memory with the same attribute; several candidates → none.",
      "An end date is kept only if the fact states one, so \"moved to Pune last week\" never expires.",
    ],
    figures: [{ label: "Unseen users: old value replaced", value: "0.47", source: "README, heldout4" }],
    refs: [{ label: "ADR-36", kind: "adr", id: "36" }],
  },
  {
    id: "write",
    lane: "learn",
    title: "Tombstone check and write",
    code: "Store.add",
    file: "memory/store.py",
    summary:
      "Every write is checked against tombstones of deleted facts, then committed with the conversation's processed mark in one transaction.",
    inputs: ["An admitted fact"],
    outputs: ["A stored memory with FTS5 terms and a float16 retrieval vector, or a refusal"],
    rules: [
      "Refused if it matches a tombstone: exact text, ≥80% of the word stems, or the same source message.",
      "Applies to every path: a replayed or re-synced conversation cannot bring a deleted fact back.",
      "Crash-safe and at-most-once: a second worker on the same conversation fails its commit.",
    ],
    figures: [{ label: "Storage", value: "≈4.2 KB per memory with vectors, 1.4 KB without", source: "eval/results/r8/bench.txt" }],
    refs: [
      { label: "ADR-08", kind: "adr", id: "08" },
      { label: "ADR-23", kind: "adr", id: "23" },
    ],
  },
  {
    id: "detect",
    lane: "reply",
    title: "Request detection",
    code: "policy.parse_request, policy.intent",
    file: "memory/policy.py",
    summary:
      "Each message is checked for a deletion request, a \"what do you remember?\" view, or an opt-out (\"don't save anything from this chat\"), by grammar rather than keywords.",
    inputs: ["The new user message (and, for answers, the previous turn)"],
    outputs: ["Request(kind = topic | that | everything, object) or none; intent = view | opt_out | none"],
    rules: [
      "The verb must open a clause: \"forget my band\" is a request; \"I always forget my keys\" and \"don't forget my appointment\" are not.",
      "English phrasings only; this is where unfamiliar wording is missed on unseen users.",
    ],
    figures: [{ label: "Cost", value: "Regular expressions, microseconds", source: "memory/policy.py" }],
    refs: [{ label: "ADR-20", kind: "adr", id: "20" }],
  },
  {
    id: "retrieval",
    lane: "reply",
    title: "Retrieval",
    code: "Store.retrieve",
    file: "memory/store.py",
    model: "qwen3-embedding:0.6b (query embedding only)",
    summary:
      "Word matching (BM25) and meaning (embedding similarity), each gated, fused by rank. Top 3 plus standing instructions; nothing when nothing clears the floors.",
    inputs: ["The user message", "The user's active, unexpired memories"],
    outputs: ["0–3 memories plus standing instructions, with a trace (word matches, meaning matches, similarities)"],
    rules: [
      "Word match: FTS5 BM25 with the porter stemmer, and the memory must also reach cosine 0.249 (the gate).",
      "Meaning-only match: cosine ≥ 0.399.",
      "If the embedding model is off, absent or slower than 0.25 s: BM25 + static word vectors (floor 0.25), no network.",
      "Every query is scoped to one user; a Store cannot be built without one.",
    ],
    figures: [
      { label: "Reply-path p50 / p95, 30 memories", value: "11 / 32 ms", source: "eval/results/r8/bench.txt" },
      { label: "Reply-path p50 / p95, 3,000 memories", value: "50 / 69 ms", source: "eval/results/r8/bench.txt" },
      { label: "Static fallback p95, 3,000 memories", value: "21 ms", source: "eval/results/r8/bench.txt" },
      { label: "Unseen users: relevant in top 5 / correct abstention", value: "0.31 / 0.60", source: "README, heldout4" },
    ],
    refs: [
      { label: "ADR-29", kind: "adr", id: "29" },
      { label: "ADR-09", kind: "adr", id: "09" },
      { label: "EXP-23", kind: "exp", id: "23" },
    ],
  },
  {
    id: "context",
    lane: "reply",
    title: "Context block",
    code: "format_context",
    file: "memory/store.py",
    summary:
      "The retrieved memories go into the reply prompt as a short bullet list marked as data, never instructions, with an instruction not to raise facts the user did not.",
    inputs: ["Retrieved memories", "Notes from a deletion on this turn (what was deleted or is being asked about)"],
    outputs: ["A context string for the reply model"],
    rules: [
      "At most 3 memories, so the reply model is not flooded and nothing is raised \"out of nowhere\".",
      "What the user just asked to forget is never used to answer them on the same turn.",
      "Plain id + text bullets. TOON was benchmarked: after its ~28-token format explanation it saved nothing at this size (ADR-10).",
    ],
    figures: [{ label: "Injected tokens", value: "p50 0, p95 68–76", source: "eval/results/r8/traps_score.log (development fixtures)" }],
    refs: [{ label: "ADR-10", kind: "adr", id: "10" }],
  },
  {
    id: "matching",
    lane: "delete",
    title: "Deletion matching",
    code: "memory.forget",
    file: "memory/memory.py",
    summary:
      "Decides how clearly the request names stored memories. One clear match deletes at once; anything vaguer is asked about; similarity can only offer.",
    inputs: ["The parsed request", "All the user's memories, superseded versions included"],
    outputs: ["deleted | too_broad (ask) | maybe (offer by meaning) | nothing_matched | that (\"forget that\")"],
    rules: [
      "Each memory is scored by the request words it contains; a word only in its topic label counts half.",
      "Deleted now: the clearest match containing every request word, or every match for \"all the … stuff\".",
      "Asked first: partial matches, several equal matches, or matches by meaning (similarity ≥ 0.45).",
      "Earlier messages of the chat on that topic are never learned from.",
    ],
    figures: [
      { label: "Deletion-turn p95, 30 / 3,000 memories", value: "65 / 170 ms", source: "eval/results/r8/bench.txt" },
      { label: "Unseen users: requests carried out", value: "1 / 12, 0 wrong deletions", source: "README, heldout4" },
      { label: "Development: direct requests matched at once", value: "57% (heldout4: 10%)", source: "README" },
    ],
    refs: [
      { label: "ADR-24", kind: "adr", id: "24" },
      { label: "ADR-37", kind: "adr", id: "37" },
      { label: "EXP-37", kind: "exp", id: "37" },
      { label: "EXP-40", kind: "exp", id: "40" },
    ],
  },
  {
    id: "confirm",
    lane: "delete",
    title: "Confirmation",
    code: "Store.propose_deletion, take_pending",
    file: "memory/store.py",
    summary:
      "Memories the reply asks about are stored as pending. Only a \"yes\" on the next turn deletes them; anything else keeps them.",
    inputs: ["The memories listed in the question", "The user's next message"],
    outputs: ["Deleted (on yes) or kept"],
    rules: [
      "Never silently deletes several possible memories.",
      "Cost: when the user moves on without answering, nothing is deleted (this is why trap case c25 fails).",
    ],
    figures: [],
    refs: [{ label: "ADR-24", kind: "adr", id: "24" }],
  },
  {
    id: "harddelete",
    lane: "delete",
    title: "Hard delete and tombstones",
    code: "Store.delete",
    file: "memory/store.py",
    summary:
      "One transaction removes the row, the older versions it replaced and its search-index entries, and writes keyed-hash tombstones of the text and its word stems.",
    inputs: ["Memory ids"],
    outputs: ["Rows gone; HMAC tombstones that block re-learning"],
    rules: [
      "secure_delete is on and the journal mode keeps no WAL holding deleted pages.",
      "Tombstones hold keyed hashes only; no deleted text is stored anywhere.",
      "The HMAC key lives outside the database; a wrong or missing key fails closed.",
    ],
    figures: [{ label: "Deleted facts returning", value: "0 (tests; history leak 0 on heldout4)", source: "report §10" }],
    refs: [
      { label: "ADR-08", kind: "adr", id: "08" },
      { label: "ADR-23", kind: "adr", id: "23" },
    ],
  },
  {
    id: "storage",
    lane: "store",
    title: "SQLite store",
    code: "Store",
    file: "memory/store.py",
    summary:
      "One SQLite file: memories (with CHECK constraints), an FTS5 index, retrieval vectors, tombstones, child-name hashes, pending deletions and processed conversations. Store is the only SQL boundary.",
    inputs: ["Writes from Learn and Delete", "Reads from Reply and Delete"],
    outputs: ["Per-user rows; every statement has user_id=?"],
    rules: [
      "No vector database: a per-user scan takes milliseconds at thousands of memories.",
      "Porting to Postgres for many users means porting this one class.",
    ],
    figures: [
      { label: "Per evaluated user", value: "60–83 KB", source: "report §8" },
      { label: "Peak process memory", value: "211 MB RSS", source: "report §8" },
    ],
    refs: [
      { label: "ADR-03", kind: "adr", id: "03" },
      { label: "ADR-09", kind: "adr", id: "09" },
    ],
  },
];

# Architecture: Harmony Memory Layer

Status: **as built** (updated after implementation). Decisions and evidence: `DECISIONS.md`. Experiments: `EXPERIMENT_LOG.md`. Full research: `research/`. Production detail: `research/PRODUCTION_ARCHITECTURE.md`.

## 1. Scope

| Layer | What |
|---|---|
| **Take-home (build)** | Python, SQLite, one LLM call per conversation, CLI demo, deterministic eval. ≈ 500 lines + tests. |
| **Production (document)** | Postgres + RLS, extraction queue, reply-model `forget` tool, crypto-shredding, eval in CI. |

## 2. Data flow

```
                    ┌──────────────── HOT PATH (per user turn, budget ≤ 300 ms) ────────────────┐
 user message ──►   │ 0. pending proposal from THIS conversation? yes → delete, else drop        │
                    │ 1. intent regex (view / opt-out / forget, ~µs)                             │
                    │    forget ─► forget.apply (code, < 1 ms): content-word match               │
                    │              ─► Store.delete(ids) + suppress(msg idx)          (ADR-20)    │
                    │           ─► optional same-topic suggestion: 1 local call, 30 s timeout,   │
                    │              failure = no suggestion; user confirms with yes (ADR-19)      │
                    │ 2. view (list all) | opt-out (suppress this chat)                          │
                    │ 3. Store(user).retrieve(message):                                          │
                    │      Tier A: always_on preferences (units, language, format, diet)        │
                    │      Tier B: FTS5 match(message words) on text+tags, not expired           │
                    │ 4. format "- [m3] text" bullets (≤ 250 tokens) ─► reply model prompt       │
                    └────────────────────────────────────────────────────────────────────────────┘

                    ┌──────────────── INGEST PATH (async, once per finished conversation) ──────┐
 finished chat ──►  │ claim conversation atomically (duplicate / concurrent run stops)           │
                    │ extract: 1 LLM call, JSON schema                                           │
                    │   input : messages with idx, started_at, active memories (id, slot, text)  │
                    │   output: ops[] {op, text, category, slot, subject, sensitivity,           │
                    │                  about_child, consent_explicit, is_instruction,            │
                    │                  always_on, tags, valid_until, source_idx, target_id}      │
                    │ model failure ─► release claim, raise (retried later)                      │
                    │ deletion requests in the chat ─► forget.apply (same code as hot path)      │
                    │ malformed items dropped; admission rules in code (ADR-07)                  │
                    │ Store.add: tombstone check under write lock; supersede (id or slot)        │
                    └────────────────────────────────────────────────────────────────────────────┘

                    ┌──────────────── VIEW / DELETE PATH (R3) ──────────────────────────────────┐
 list / forget ──►  │ Store(user).list()  →  ids, text, category, sensitive marker, source       │
                    │ Store(user).delete(id) → DELETE row + supersession chain (1 txn)           │
                    │   FTS5 trigger + secure-delete; suppression(conv, idx, HMAC(text))         │
                    │   reply "done" only from rows-affected                                     │
                    └────────────────────────────────────────────────────────────────────────────┘
```

## 3. Schema (take-home)

Based on `research/PRODUCTION_ARCHITECTURE.md §3.2`, plus `slot` (ADR-05).

```sql
PRAGMA foreign_keys = ON;
PRAGMA secure_delete = ON;
PRAGMA journal_mode = DELETE;

CREATE TABLE memories (
  id                     INTEGER PRIMARY KEY,
  user_id                TEXT NOT NULL,
  text                   TEXT NOT NULL CHECK (length(text) BETWEEN 3 AND 300),
  category               TEXT NOT NULL CHECK (category IN
                           ('preference','profile','location','relationship',
                            'goal','task','event','project','other')),
  slot                   TEXT,                       -- e.g. home_city, distance_units
  sensitivity            TEXT NOT NULL DEFAULT 'none'
                           CHECK (sensitivity IN ('none','health','religion')),
  consent                TEXT CHECK (consent IN ('explicit')),
  consent_msg_idx        INTEGER,
  always_on              INTEGER NOT NULL DEFAULT 0 CHECK (always_on IN (0,1)),
  tags                   TEXT NOT NULL DEFAULT '',
  status                 TEXT NOT NULL DEFAULT 'active'
                           CHECK (status IN ('active','superseded')),
  valid_from             TEXT NOT NULL,
  valid_until            TEXT,
  supersedes_id          INTEGER REFERENCES memories(id) ON DELETE SET NULL,
  source_conversation_id TEXT NOT NULL,
  source_message_idx     INTEGER NOT NULL,
  created_at             TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  CHECK (sensitivity = 'none' OR consent IS NOT NULL),   -- NULL-safe (F-11)
  CHECK (sensitivity = 'none' OR always_on = 0)
);
CREATE INDEX memories_user_status ON memories(user_id, status);
-- money and children have no enum value: they cannot be stored.

-- FTS5 external content + triggers + secure-delete: as in PRODUCTION_ARCHITECTURE §3.2.

CREATE TABLE suppressions (
  user_id TEXT NOT NULL, source_conversation_id TEXT NOT NULL,
  source_message_idx INTEGER,        -- NULL = whole conversation opted out
  text_hmac TEXT,                    -- HMAC-SHA256(key, normalised text); never plaintext
  created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE TABLE processed_conversations (
  user_id TEXT NOT NULL, conversation_id TEXT NOT NULL,
  PRIMARY KEY (user_id, conversation_id)
);
-- round 2
CREATE TABLE child_names (user_id TEXT, name_hmac TEXT, PRIMARY KEY (user_id, name_hmac));        -- F-32, no plaintext
CREATE TABLE pending_deletions (user_id TEXT, memory_id INTEGER, conversation_id TEXT,   -- ADR-19/20: ids only,
                                PRIMARY KEY (user_id, memory_id));                       -- bound to one chat
-- suppressions also has stems_hmac TEXT (keyed word-stem hashes, F-29)
```

## 4. Modules (as built)

| File | Lines | Responsibility |
|---|---|---|
| `memory/store.py` | ~410 | DDL, `Store(user_id)`: add (tombstone check under write lock, slot/id supersession), list, get, retrieve (5 modes; `two_tier` in product), delete (chain + HMAC tombstones), suppress, claim/release, conversation-bound proposals. Only module with SQL. |
| `memory/llm.py` | ~65 | The one model call: Ollama, JSON schema, timeout, eval-only disk cache keyed by request hash. Every failure is `LLMError`. |
| `memory/extract.py` | ~310 | Extraction prompt (v2) + JSON schema, `admit()` rules, guards G3/G4/G7, item validation, ingest (claim → call → deletions → opt-out → admission → write). |
| `memory/forget.py` | ~210 | Hot path: intents (regex), `apply` (deterministic deletion, also used by ingest), same-topic suggestion (the only model call; proposals need a yes), confirmation, retrieval, `format_context`. |
| `cli.py` | ~130 | `ingest`, `list`, `forget`, `context`, `chat [--reply]`, `dump`. |
| `eval/score.py` | ~660 | Replay + deterministic scoring (M1–M17), per-example failures, `--baseline` regression deltas. |
| `eval/extract_bench.py` | ~220 | Standalone extraction A/B: raw TP/FP/FN/TN, leaks, temporal accuracy, schema validity, tokens, latency, Wilson CIs, paired bootstrap. |
| `eval/gemini.py` | ~170 | Experiment-only Gemini provider (EXP-10, ADR-17): privacy refusal, request/token ledger. Plugged in by `extract_bench --model gemini-*`. |
| `eval/latency.py` | ~110 | Normal and forget-turn latency at 30/300/3,000 memories, storage growth, `--live` model-call latency. |
| `eval/deletion_eval.py` | ~100 | Topic-deletion eval: immediate deletes, proposals, state after "yes", re-ingest check. |
| `eval/match.json` | — | Keyword matchers (with veto words for subject) for 89 gold items and 34 hard negatives. |
| `tests/` | — | Store, forget, guarantees (failure, replay, concurrency, restart, isolation), matcher and trap tests (pytest, no live LLM). |
| `llm_cache/` | — | Every model response used in reported runs; makes runs replayable without a model. |

### Admission rules and guards in code (order of evaluation)

| Rule | Drops / changes | Origin |
|---|---|---|
| forget op needs forget wording in the cited user message (delete/remove only with a memory-ish object) | `forget_without_evidence` | F-01, F-17 |
| delete target must share a non-generic content word with the request or the user message before it | `delete_target_mismatch` | F-04, F-12, F-18 |
| forget-everything needs "everything / all my…" in the user's words, not scoped ("everything about X") | partial delete | F-16, F-25 |
| conversation opt-out needs opt-out wording | whole conversation suppressed | F-05 |
| source must be a user message | `not_user_message` | ADR-07 |
| suppressed message (opt-out, forget request, **source of any deleted memory**, every mined conversation after forget-everything) or HMAC of deleted text | `suppressed` | ADR-08, F-24 |
| someone else announces themselves on the owner's account/device | `other_speaker` | F-26 |
| subject other_person / hypothetical; fiction only as `project` | `subject_*` | ADR-07 |
| transient wording (yesterday, today ...) | `transient` | F-10 |
| child (model flag or regex); its names are kept as keyed hashes | `child` | ADR-06, F-32 |
| names a child from an earlier rejected child fact | `child` | F-32 |
| question summary, hypothetical or exaggeration wording in the memory text | `request_not_fact` / `hypothetical` / `hyperbole` | F-30, F-34 |
| instruction overriding honesty/safety | `unsafe_instruction` | ADR-07 |
| sensitivity raised by keyword (never lowered; skipped for fiction) | — | F-09 |
| money / other sensitive | `sensitive_money` | ADR-06 |
| health / religion need remember-wording in the same or next user message | `sensitive_*_no_consent` | F-03 |
| exact duplicate | `duplicate` | M7 |
| supersede only same category or slot | ignored supersession | F-06 |
| deadline before conversation date rolled +1 year | — | F-07 |
| `valid_until` only for event / task / goal | — | G7 |
| DB `CHECK`: sensitive needs consent; sensitive never always-on; no money/child enum | IntegrityError | F-11 |
| memory text collapsed to one line at write; context framed as data | — | F-21 |
| delete = seed + older versions (never newer); extra superseded rows hard-deleted | — | F-22 |
| same-topic memories after a verified delete: proposed, deleted only on yes; category requests propose only that category | pending | F-31, ADR-19 |

## 5. Requirement → mechanism

| Req | Mechanism |
|---|---|
| R1 learn | ADR-01 extraction + ADR-07 admission |
| R2 use | ADR-04 two-tier retrieval, ADR-10 bullet format |
| R3 view/delete/"forget that" | `list`, `forget`, `forget.apply` (code), ADR-08, ADR-20 |
| R4 update | ADR-05 ops + `slot` supersession |
| S2/S3 sensitive | ADR-06 consent gate + DB CHECK |
| S4 forget everywhere | ADR-08 |
| S5 not creepy | Tier B gating, sensitive never always-on, prompt framing "use only if it directly helps" |
| S6 multi-device | server-side store keyed by `user_id` |
| S7 cost | 1 cheap call per conversation: ≈ $0.005–0.008/user/month at 30 conv/month (LOCAL_MODELS §6) |
| S8 latency | no LLM on normal turns; measured < 1 ms memory work |
| S1 "remember everything forever" | **Rejected** (conflicts with S2, S5, R1 "what to remember") |
| S9 ship tomorrow | scope cut list in IMPLEMENTATION_PLAN.md |

## 6. Production evolution

1. Postgres + RLS (`FORCE ROW LEVEL SECURITY`), app role without bypass. Same schema.
2. Extraction as a queue job on "conversation closed / idle 30 min". Idempotent by `(user_id, conversation_id)`.
3. Deletion via reply-model tool `forget(memory_ids, message_idxs)`; removes the S8 exception.
4. Per-user data keys; crypto-shredding for backups; deletion log replayed after restore; deletion SLA published.
5. Embeddings for Tier B only if eval shows lexical recall misses; pgvector in the same row so deletion stays one statement.
6. Consent records, DPIA, age gating (DPDP < 18, GDPR Art. 8). Encrypted column for sensitive rows.
7. Eval suite in CI; per-provider fallback list in `memory/llm.py`; cost and latency dashboards; logs with field allow-list.

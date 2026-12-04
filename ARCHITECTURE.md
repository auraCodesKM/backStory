# Architecture: Harmony Memory Layer

Decisions and evidence: `DECISIONS.md`. Full research: `research/`. Production detail: `research/PRODUCTION_ARCHITECTURE.md`.

## 1. Scope

| Layer | What |
|---|---|
| **Take-home (build)** | Python, SQLite, one LLM call per conversation, CLI demo, deterministic eval. ≈ 500 lines + tests. |
| **Production (document)** | Postgres + RLS, extraction queue, reply-model `forget` tool, crypto-shredding, eval in CI. |

## 2. Data flow

```
                    ┌──────────────── HOT PATH (per user turn, budget ≤ 300 ms) ────────────────┐
 user message ──►   │ 1. deletion pre-filter (regex, ~0.3 µs)                                   │
                    │      └─ hit ──► resolver LLM call ──► Store.delete(ids) / suppress(idx)   │
                    │                 (documented S8 exception; prod: reply-model tool call)     │
                    │ 2. opt-out detector ("don't save anything from this chat") ─► flag chat   │
                    │ 3. Store(user).retrieve(message):                                          │
                    │      Tier A: always_on preferences (units, language, format, diet)        │
                    │      Tier B: FTS5 match(message words) on text+tags, not expired           │
                    │ 4. format "- [m3] text" bullets (≤ 250 tokens) ─► reply model prompt       │
                    └────────────────────────────────────────────────────────────────────────────┘

                    ┌──────────────── INGEST PATH (async, once per finished conversation) ──────┐
 finished chat ──►  │ skip if processed or opted out                                             │
                    │ extract: 1 LLM call, JSON schema                                           │
                    │   input : messages with idx, started_at, active memories (id, slot, text)  │
                    │   output: ops[] {op, text, category, slot, subject, sensitivity,           │
                    │                  about_child, consent_explicit, is_instruction,            │
                    │                  always_on, tags, valid_until, source_idx, target_id}      │
                    │ admission rules in code (ADR-07) ─► drop / keep                            │
                    │ apply in one transaction: add │ supersede (target_id or same slot) │ delete│
                    │ mark conversation processed                                                │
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
  confidence             REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  created_at             TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  CHECK (sensitivity = 'none' OR consent = 'explicit'),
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
```

## 4. Modules (take-home)

| File | Responsibility |
|---|---|
| `memory/store.py` | DDL, `Store(user_id)`: `add`, `supersede`, `list`, `retrieve`, `delete`, `suppress`, `is_suppressed`, `mark_processed`. Only place with SQL. |
| `memory/extract.py` | `llm_json()` (one provider call), extraction prompt + schema, admission rules, op application. |
| `memory/forget.py` | Deletion/opt-out regex, resolver prompt. (Merge into `extract.py` if small.) |
| `cli.py` | `ingest FILE`, `list USER [--all]`, `forget USER ID`, `context USER "msg"`, `chat USER`, `dump`. |
| `eval/score.py` | Replays real + synthetic conversations, computes M1–M17 subset, writes `eval/report.json`. |
| `tests/test_memory.py` | Isolation, delete-everywhere (incl. raw `.db` bytes), no resurrection, supersede, sensitive CHECK, admission rules. |

## 5. Requirement → mechanism

| Req | Mechanism |
|---|---|
| R1 learn | ADR-01 extraction + ADR-07 admission |
| R2 use | ADR-04 two-tier retrieval, ADR-10 bullet format |
| R3 view/delete/"forget that" | `list`, `forget`, hot-path resolver, ADR-08 |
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
7. Eval suite in CI; per-provider fallback list in `llm_json()`; cost and latency dashboards; logs with field allow-list.

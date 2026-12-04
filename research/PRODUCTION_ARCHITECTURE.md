# Production Architecture: Memory Layer

Author: Agent 5 (architecture, security, production engineering). Date: 2026-12-05.
Inputs: `ASSIGNMENT_ANALYSIS.md`, `DATASET_ANALYSIS.md`, `provided/take home/conversations.jsonl`, `bench/local_models/cost.py`.
Scope: recommendation only. No product code.

Labels used in this document:
- **TAKE-HOME**: build this in the 4–5 h implementation budget.
- **PRODUCTION**: document this. Do not build it now.
- **UNVERIFIED**: claim not confirmed against a primary source in this session.
- **MEASURED**: number produced by a script in this session (see §12).

---

## 0. Recommendation in one page

| Topic | TAKE-HOME decision | PRODUCTION path |
|---|---|---|
| Extraction | One LLM call per conversation, at end of conversation, off the reply path. | Same, as a queue job triggered by "conversation closed / idle 30 min". |
| Hot path | No LLM call on a normal turn. Regex deletion pre-filter + one indexed SQLite read. | Same. Deletion resolution moves into the reply model as a tool call (zero extra round trip). |
| "Forget that" | Regex pre-filter (MEASURED 0.3 µs/message). On a hit only: one small LLM resolver call, then hard delete in one transaction, before the reply. | Reply-model tool call `forget(ids)`; same delete transaction. |
| Retrieval | No vector search. Two tiers: `always_on` preferences are always injected; other memories are gated by SQLite FTS5 match on `text + tags`. Expired rows are filtered by `valid_until`. | Add embeddings only if the eval set shows lexical recall misses. pgvector exact scan first, HNSW later. |
| Storage | SQLite (stdlib `sqlite3`), one file, FTS5 external-content table with `secure-delete`. | Postgres + RLS (+ pgvector only if needed). |
| Deletion | Hard delete of the row and its supersession chain. FTS entry removed by trigger. Suppression row (source pointer + HMAC of normalised text, no plaintext) blocks resurrection. | Same, plus crypto-shredding for backups, transcript redaction, audit log without plaintext. |
| Sensitive data | Reject by default. Store only on explicit per-fact user request ("please remember this"). Children: always reject. | Same policy, plus consent record, DPIA, age gating, encrypted column. **Product/legal decision.** |
| Isolation | One `Store(user_id)` object. Every SQL statement includes `user_id = ?`. One structural test + one behavioural test. | Postgres RLS with `FORCE ROW LEVEL SECURITY`, non-owner app role. |
| Frameworks | None. Stdlib + one HTTP call to an OpenAI-compatible endpoint. | None needed. Re-evaluate only for multi-step agents. |
| Model independence | One function `llm_json(system, user) -> dict`; `BASE_URL` + `MODEL` from env. Ollama locally. | Same function; ordered fallback list of endpoints. |

Module list (TAKE-HOME, aim ≤ 4 source files):

| File | Content | Approx. size |
|---|---|---|
| `memory/store.py` | Schema DDL, `Store(user_id)`: `add`, `supersede`, `list`, `retrieve(message)`, `delete(ids)`, `suppress`, `is_suppressed`. | ~200 lines |
| `memory/extract.py` | Extraction prompt, `llm_json()` HTTP call, admission policy (sensitive, children, harmful instruction, fiction, other speaker, length cap). | ~150 lines |
| `memory/forget.py` (may merge into `extract.py`) | Regex pre-filter + resolver prompt. | ~60 lines |
| `cli.py` | `ingest FILE`, `list USER`, `forget USER ID`, `chat USER` (demo turn loop), `eval`. | ~100 lines |
| `tests/test_memory.py` | Isolation, delete-everywhere, no-resurrection, supersede, sensitive gate. | ~120 lines |

---

## 1. Pipeline shape (Q1)

### 1.1 Options

| Option | Added reply latency | Cost per user/month | Quality | Verdict |
|---|---|---|---|---|
| Synchronous extraction per turn | One LLM round trip per turn. A remote LLM call normally takes several hundred ms or more (UNVERIFIED, provider-dependent). Breaks S8 (≤ 300 ms). | Highest (calls × turns). | Sees partial context. | Reject. |
| Async extraction per turn | ~0 on reply path. | Calls × turns. With the dataset's ~2 user turns/conversation this is ~2× end-of-conversation cost. | Partial context; must merge across turns; "forget that" later in the same chat races with stored facts. | Reject for take-home. |
| **End-of-conversation batch** | 0 on reply path. | 1 call per conversation. `cost.py`: 30 conversations/user/month costs $0.005–0.008 on nano/flash-lite class models; budget breaks at ~78–124 calls/user/month (prices from Agent's `cost.py`, not re-verified here). | Whole conversation visible: resolves "that", opt-outs ("don't save anything from this chat", c16), fiction markers (c04/c18), speaker changes (c15). | **Choose.** |

R2 needs memories in the *next* conversation. End-of-conversation extraction meets R2 with no hot-path cost.

### 1.2 What MUST be in the hot path

1. **Retrieval** for the new user message.
2. **Deletion intent detection.** S4 says "straight away". A deletion cannot wait for the end-of-conversation job.
3. **Conversation opt-out detection** ("please don't save anything from this chat", c16). It sets a flag on the conversation; extraction then skips that conversation.

Nothing else goes in the hot path.

### 1.3 Is an LLM call allowed in the hot path?

- On a **normal turn: no.** The 300 ms budget leaves no room for a reliable network LLM round trip.
- On a **deletion turn: yes, as a measured exception.** Rationale: the pre-filter fires on a small fraction of turns; correctness of deletion is a hard user requirement (S4, R3); a wrong deletion or a missed deletion costs more than one slow turn. Record this as an explicit trade-off in DECISIONS.md.
- PRODUCTION removes the exception: the reply model already sees the injected memories with their ids, so give it a `forget(memory_ids, message_idxs)` tool. Resolution then costs zero extra round trips. The tool handler runs the same delete transaction before the reply text streams "Done".

### 1.4 Fast deletion detection (MEASURED)

Pre-filter regex (example):
`\b(forget|delete|remove|erase|don'?t (save|remember|store)|stop remembering)\b`, case-insensitive.

| Message | Regex hit | True deletion intent |
|---|---|---|
| "forget that" | yes | yes |
| "please don't save anything from this chat" | yes | yes (conversation opt-out) |
| "forget what I told you about my job search" | yes | yes (topic-scoped) |
| "how do I forget my ex" | yes | **no** (false positive) |
| "remove the cilantro" | yes | **no** (recipe instruction) |
| "I keep forgetting my keys" | no | no |

- Speed: 0.32 µs per message (MEASURED, 6,000 messages).
- Design goal: high recall, low precision. The resolver must be allowed to return "no deletion".
- Multilingual gap: Hinglish/Spanish users (u3, u4) may say "bhool jao" / "olvida eso". Add these terms to the regex. A keyword list in non-English languages is a known ceiling; production moves detection into the reply model.

Resolver (TAKE-HOME): one LLM call with (a) the active memory list with ids, (b) the last ~6 messages with indices, (c) the user message. Output JSON: `{"delete_memory_ids": [...], "suppress_message_idxs": [...], "conversation_opt_out": bool}`. Validate every returned id against `Store(user_id).list()` before deleting (prevents a hallucinated or cross-user id from acting).

Important case: "forget that" can refer to a fact said **earlier in the same conversation**. That fact is not stored yet, because extraction runs at the end. The resolver therefore also returns `suppress_message_idxs`. The end-of-conversation extractor drops any candidate whose source index is suppressed. The extractor also sees the "forget" message itself.

### 1.5 Hot-path latency budget (TAKE-HOME)

| Step | Cost | Source |
|---|---|---|
| Regex pre-filter | 0.3 µs | MEASURED |
| Indexed `SELECT` of active memories for one user (40,000 rows total, 40 per user) | 0.013 ms | MEASURED (in-memory DB; on-disk adds page-cache effects) |
| FTS5 `MATCH` + join, same data | 0.24 ms | MEASURED |
| Format prompt block (≤ ~40 memories × ~15 tokens ≈ ≤ 600 tokens) | negligible CPU; adds prefill tokens to the reply model | estimate |
| **Total (normal turn)** | **< 1 ms** | |
| Deletion turn (pre-filter hit) | + one small-model call. Measure with `bench/local_models/bench.py`. | not measured here |

The extra ≤ 600 prompt tokens increase reply-model prefill time slightly. The size of that effect depends on the provider (UNVERIFIED). Measure time-to-first-token with and without the memory block in the demo.

---

## 2. Retrieval at our scale (Q2)

Scale: a few dozen memories per user. ~15 tokens each. The whole set is < 1,000 tokens.

| Approach | Recall | "Never creepy" | Latency | Deps | Verdict |
|---|---|---|---|---|---|
| Inject all active memories | 100% | **Fails.** Diabetes, loan, children appear in every prompt; the reply model may mention them unprompted (S5). | ~0 | none | Reject as the only rule. |
| BM25 / FTS5 on memory text | Misses paraphrase ("pre-run snack" vs "type 2 diabetes"). | Good: sensitive facts surface only on lexical overlap. | 0.24 ms MEASURED | none (FTS5 is in Python's SQLite build; verified 3.46.0) | Use, with tags (below). |
| Embeddings (sqlite-vec / API) | Better paraphrase recall. | Similarity threshold is hard to tune; false surfacing is the creepy failure. | One embed call per turn (local or network). | New dependency; sqlite-vec is pre-v1 and brute-force only. | PRODUCTION option, only if eval shows misses. |
| Hybrid BM25 + vector | Best recall. | Same tuning problem. | Highest. | Most. | Not needed at dozens of rows. |
| LLM relevance gate | Best judgement. | Good. | One LLM call per turn. | Breaks S8. | Reject. |

### 2.1 Recommended: two tiers, decided at extraction time

- **Tier A, `always_on = 1`:** standing instructions about *how to answer*. Units (km), language (English), format (bullets), explanation level, brevity, diet (vegetarian, vegan, no cilantro). Always injected. These are the memories whose omission the user notices most.
- **Tier B, `always_on = 0`:** facts about life, projects, events, relationships, and all consented sensitive memories. Injected only when FTS5 matches the user message against `text` **and** `tags`.
- **`tags`:** the extractor writes 3–10 trigger words per memory. Example: "Type 2 diabetes" → `food meal snack diet run running exercise sugar medication doctor`. This moves semantic expansion from query time (expensive, every turn) to write time (once, off-path). FTS5 `porter` tokenizer adds stemming (`running` ↔ `run`) at no cost.
- **Expiry:** `WHERE valid_until IS NULL OR valid_until >= :now`. The 2 Dec end-sems (u3) and the 12 Dec wedding (u1, after that date) drop out automatically.
- **Prompt framing:** "Facts the user shared earlier. Use one only if it directly helps this reply. Do not mention a fact the user did not raise." Empty context is a valid result.

### 2.2 Critique of category gating

- Weakness 1: category is coarse. "Lives in Pune" is profile, not preference, but it is safe to always inject and useful for weather/restaurant questions. Decision: `always_on` is a per-memory flag set by the extractor, with category as the default, not a hard rule.
- Weakness 2: tags are a guess made once. If the extractor misses a trigger word, the memory never surfaces. This is a recall ceiling. The eval set (Agent 4) must contain "should surface" and "must not surface" cases per user (e.g., u2 asks for a pre-run snack → diabetes should surface; u6 asks for bread names → loan must not surface).
- Weakness 3: "relevant" is subjective. Lexical gating is predictable and explainable in a live review ("it surfaced because `run` matched tag `run`"). Predictability is worth more than recall for S5.
- Upgrade path: if recall misses > N% in eval, add embeddings for Tier B only, still behind the sensitivity gate.

FTS5 safety: user text must not reach `MATCH` raw. FTS5 query syntax (quotes, `NEAR`, `*`, column filters) can raise errors. Tokenise the message to `[A-Za-z0-9]+` words, drop stop words, quote each word, join with `OR`.

---

## 3. Storage and deletion (Q3)

### 3.1 SQLite vs Postgres for the take-home

| Criterion | SQLite | Postgres |
|---|---|---|
| Setup | stdlib, one file | server/Docker |
| Full-text | FTS5 built in | `tsvector` built in |
| Isolation enforcement | application only | RLS available |
| Reviewer extends live in 45 min | easiest | slower |
| Concurrency | one writer | many writers |

Decision: **SQLite for TAKE-HOME.** Keep SQL portable (no SQLite-only tricks except FTS5) so the move to Postgres is a schema port, not a rewrite.

### 3.2 Proposed schema (TAKE-HOME)

```sql
PRAGMA foreign_keys = ON;
PRAGMA secure_delete = ON;      -- overwrite deleted content in the main DB file
PRAGMA journal_mode = DELETE;   -- no WAL file holding deleted pages (see 3.4)

CREATE TABLE memories (
  id                     INTEGER PRIMARY KEY,
  user_id                TEXT    NOT NULL,
  text                   TEXT    NOT NULL CHECK (length(text) BETWEEN 3 AND 300),
  category               TEXT    NOT NULL CHECK (category IN
                           ('preference','profile','location','relationship',
                            'goal','task','event','project','other')),
  sensitivity            TEXT    NOT NULL DEFAULT 'none' CHECK (sensitivity IN
                           ('none','health','money','religion','other_special')),
  consent                TEXT    CHECK (consent IN ('explicit')),
  consent_quote_idx      INTEGER,          -- message index of "please remember this"
  always_on              INTEGER NOT NULL DEFAULT 0 CHECK (always_on IN (0,1)),
  tags                   TEXT    NOT NULL DEFAULT '',
  status                 TEXT    NOT NULL DEFAULT 'active'
                           CHECK (status IN ('active','superseded')),
  valid_from             TEXT    NOT NULL,  -- ISO-8601, from conversation started_at
  valid_until            TEXT,              -- NULL = open-ended
  supersedes_id          INTEGER REFERENCES memories(id) ON DELETE SET NULL,
  source_conversation_id TEXT    NOT NULL,
  source_message_idx     INTEGER NOT NULL,
  confidence             REAL    NOT NULL CHECK (confidence BETWEEN 0 AND 1),
  created_at             TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  -- Sensitive policy enforced by the database, not only by the prompt:
  CHECK (sensitivity = 'none' OR consent IS NOT NULL)   -- NULL-safe; see FAILURE_ANALYSIS F-11
);
CREATE INDEX memories_user_status ON memories(user_id, status);

-- Children: no 'child' sensitivity value exists, so child data cannot be stored.

CREATE VIRTUAL TABLE memories_fts USING fts5(
  text, tags, content='memories', content_rowid='id', tokenize='porter unicode61'
);
INSERT INTO memories_fts(memories_fts, rank) VALUES ('secure-delete', 1);
CREATE TRIGGER memories_ai AFTER INSERT ON memories BEGIN
  INSERT INTO memories_fts(rowid, text, tags) VALUES (new.id, new.text, new.tags);
END;
CREATE TRIGGER memories_ad AFTER DELETE ON memories BEGIN
  INSERT INTO memories_fts(memories_fts, rowid, text, tags)
  VALUES ('delete', old.id, old.text, old.tags);
END;
CREATE TRIGGER memories_au AFTER UPDATE OF text, tags ON memories BEGIN
  INSERT INTO memories_fts(memories_fts, rowid, text, tags)
  VALUES ('delete', old.id, old.text, old.tags);
  INSERT INTO memories_fts(rowid, text, tags) VALUES (new.id, new.text, new.tags);
END;

-- Resurrection guard. No plaintext.
CREATE TABLE suppressions (
  user_id                TEXT    NOT NULL,
  source_conversation_id TEXT    NOT NULL,
  source_message_idx     INTEGER,          -- NULL = whole conversation opted out (c16)
  text_hmac              TEXT,             -- HMAC-SHA256(server_key, normalise(text)); NULL for opt-outs
  created_at             TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX suppressions_user ON suppressions(user_id, source_conversation_id);

-- Idempotent ingest: a conversation is extracted once.
CREATE TABLE processed_conversations (
  user_id         TEXT NOT NULL,
  conversation_id TEXT NOT NULL,
  processed_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
  PRIMARY KEY (user_id, conversation_id)
);
```

Design notes:
- **No `deleted` status.** A soft-deleted row keeps the plaintext. S4 requires removal. Deletion is `DELETE`.
- **Superseded rows stay** (status `superseded`) so R4 is visible ("miles → km"). They are excluded from retrieval. They are shown by `list --all`. A "forget" on a memory deletes the **whole supersession chain** (forget "where I live" must also remove the older city).
- **Sensitive superseded rows are hard-deleted at supersession** (u2 old medication). Data minimisation (GDPR Art. 5(1)(c)) favours this; there is no product value in keeping old medication history.
- The `CHECK` constraint makes the sensitive policy a database invariant. A prompt bug cannot store an unconsented health fact.

### 3.3 Tombstone design: should deletion leave a hash?

Problem: if the same source conversation is re-processed (bug, backfill, model upgrade), the extractor re-creates the deleted fact.

| Guard | Catches | Leaks | Verdict |
|---|---|---|---|
| `processed_conversations` (idempotent ingest) | Normal re-runs of `ingest` | nothing | TAKE-HOME, required. |
| Source-pointer suppression `(conversation_id, message_idx)` | Re-extraction from the same message | that a deletion happened, and where | TAKE-HOME, required. Ceiling: an LLM may cite a different message index on a re-run. |
| `text_hmac` of normalised text | Same fact re-extracted with identical normalised wording | Pseudonymous: a short fact ("vegetarian") can be confirmed by guessing if the key leaks. Plain unkeyed SHA-256 is brute-forceable from a dictionary; do not use it. | TAKE-HOME, cheap. Exact-match only; paraphrase escapes it. |
| Plaintext topic tombstone ("job search") | Paraphrases | stores the deleted content | Reject. |

Policy for **new** mentions: if the user later states the same fact again in a new conversation, store it. That is new, voluntary input. The suppression only blocks resurrection from old sources. Record this as a decision.

Legal note (UNVERIFIED interpretation): keeping a minimal, non-plaintext record to make the erasure effective is the same idea as a marketing suppression list. Confirm with counsel.

### 3.4 What "gone everywhere, straight away" requires

| Location | TAKE-HOME | PRODUCTION | Achievable "straight away"? |
|---|---|---|---|
| `memories` row (+ chain) | `DELETE` in one transaction | same, Postgres | Yes |
| FTS5 index | trigger + FTS5 `secure-delete` option (SQLite ≥ 3.42). The general `secure_delete` pragma does not scrub FTS shadow tables; the FTS5 option does (antonz.org). MEASURED: 0 FTS hits after delete. | `tsvector` column is in the same row → gone with the row | Yes |
| Freed DB pages | `PRAGMA secure_delete = ON` (zeroes freed content) | Postgres: dead tuples stay until `VACUUM`; plan `VACUUM` cadence; rely on encryption at rest | SQLite yes; Postgres after vacuum |
| WAL / rollback journal | `journal_mode = DELETE`, or WAL + `PRAGMA wal_checkpoint(TRUNCATE)` after a delete | Postgres WAL archives → covered by backup policy | Yes (take-home) |
| Embeddings | None exist (no vector search) | Delete in the same transaction (pgvector column in the same row) | Yes |
| Caches | None in take-home | Per-user cache key; invalidate on every write; or no cache (reads are < 1 ms) | Yes |
| Application logs | Log ids and counts only. Never log memory text, messages or prompts. Test it. | Same; structured logs with a field allow-list | Yes, by construction |
| Audit log | `{user_id, memory_id, action, at}` only | Same; append-only; no text | Yes |
| Raw transcripts | Not stored by us (input file is read-only); suppressions block re-extraction | Owned by the chat service. Redact or delete the source message, or keep suppression rows. | Partial; document |
| LLM provider | Local Ollama: nothing leaves the machine | Provider-side retention (abuse monitoring windows) applies to the extraction prompt. Choose zero-data-retention terms. (UNVERIFIED per provider) | No; document |
| Backups | n/a | Per-user data key + crypto-shredding, or short backup retention + replay of deletion log after restore | Not immediately; document SLA |
| Assistant's earlier replies | Out of scope | Out of scope (the chat history is the user's own data) | No; document |

The reply text "Done, I'll forget it" (c25) must be generated **only after** the delete transaction commits. The demo prints the deleted ids from the database result, not from the model.

---

## 4. Sensitive data policy (Q4)

**This is a product and legal decision. The engineering team must not make it alone.** The recommendation below is the default that the take-home implements.

### 4.1 Legal facts (primary or near-primary sources)

- GDPR Art. 9(1) prohibits processing of special categories, including **health** and **religious beliefs**. Art. 9(2)(a) allows it with **explicit consent** for specified purposes. The ICO says explicit consent must be a clear statement (oral or written) that identifies the special category data.
- GDPR Art. 7(3): the user can withdraw consent at any time; withdrawal must be as easy as giving it. Art. 17(1)(b): withdrawal of Art. 9(2)(a) consent is an erasure ground.
- GDPR Art. 17(1): erasure "without undue delay". Art. 12(3): respond within one month. (Text from GDPR; Art. 17 timing wording not re-fetched this session.)
- **Money and children are not Art. 9 categories.** Legal's list (health, money, religion, children) is broader than GDPR Art. 9. It is a company policy, which is allowed to be stricter.
- GDPR Art. 8: for information society services offered directly to a child, consent requires parental authorisation under 16 (member states may lower to 13). This is about the user being a child, not about a parent mentioning a child.
- UK users (u6, London): UK GDPR has the same Art. 9 text (legislation.gov.uk).
- **India (u1, u3) — DPDP Act 2023:** a "child" is under 18 (s. 2(f)). Processing a child's data requires verifiable parental consent (s. 9(1)). Tracking, behavioural monitoring and targeted ads directed at children are prohibited (s. 9(3)), with exemptions in the Rules. The Act has no separate "sensitive data" category (UNVERIFIED against the Act text this session). The DPDP Rules were notified in November 2025 with a phased rollout of ~18 months; substantive obligations apply from roughly May 2027 (secondary sources; verify against the Gazette).
- **US (u2, u4, u5):** Washington's My Health My Data Act covers consumer health data for Washington consumers and requires consent (UNVERIFIED this session). u5 is in Seattle.

Engineering consequence: a memory profile of a minor user is plausibly "behavioural monitoring" under DPDP s. 9(3) (UNVERIFIED interpretation). Production needs age gating: memory off for users under 18 in India and under the Art. 8 age in the EU, unless counsel decides otherwise.

### 4.2 Options

| Option | Satisfies Legal (S2) | Satisfies Users (S3) | Engineering cost | Risk |
|---|---|---|---|---|
| A. Reject all sensitive | Yes | No (diabetes forgotten) | Lowest | User harm: generic advice for a diabetic runner |
| **B. Consent-gated, per fact** | Yes for Art. 9 if the consent is explicit and specific | Yes | Low: one flag + one DB `CHECK` | Consent detection by LLM can be wrong → keep the consent message index as evidence; show sensitive memories with a marker in `list` |
| C. Session-only | Yes | No (S3 wants cross-session) | Low | Does not solve the request |
| D. Encrypted separate store | Partly; encryption does not create a lawful basis | Yes | High (keys, KMS) | Over-built for take-home; useful in production *together with* B |

### 4.3 Recommendation

**Option B for TAKE-HOME, B + D for PRODUCTION.**

1. Sensitive categories (health, money, religion, and other Art. 9 data: ethnicity, politics, sexuality, biometrics, genetics, union membership) are rejected by default.
2. A sensitive fact is stored only if the user explicitly asks to remember **that** fact in the same conversation (u2 c08: "Please remember this"). A general "remember things about me" is not enough.
3. Stored sensitive memories: `sensitivity` set, `consent='explicit'`, `consent_quote_idx` set; Tier B (topic-gated) only; listed with a marker; deletable like any memory.
4. **Children: always rejected**, even with a request. Legal said "anything about children". The data never contains a consent request for child facts. "Family of three" is stored without naming or describing the child only if counsel accepts it; default is reject. (Decision for DECISIONS.md.)
5. Money: reject by default (u6 loan, u3 fees, u5 IRA question). u3 c16 is also a whole-conversation opt-out.
6. Religion: u5 temple volunteering would be rejected at ingest. It is also deleted in c29, so the demo shows both paths.

---

## 5. Isolation (Q5)

### 5.1 TAKE-HOME: make cross-user access structurally hard

- One class `Store(db, user_id)`. The constructor binds `user_id`. No public method takes a `user_id` argument. Every statement has `WHERE user_id = ?` bound to `self.user_id`.
- Delete by id is `DELETE FROM memories WHERE id = ? AND user_id = ?`. This blocks the classic object-level authorisation bug (OWASP API1:2023 BOLA): user u1 cannot delete u2's memory by guessing an id.
- The resolver's returned ids are intersected with `self.list()` ids before use.
- FTS queries join back to `memories` and filter `user_id`. The FTS table has no `user_id` column; never query it alone.
- Extraction input contains only one user's conversation and that user's existing memories.

### 5.2 Tests (TAKE-HOME, one file)

1. **Behavioural:** create u1 and u2 with an identical fact. For every public method, assert u1 results never include u2 rows; u1 deleting u2's id changes nothing.
2. **Structural:** parse `store.py`; assert every SQL string that touches `memories` or `suppressions` contains `user_id = ?`. Crude, but it fails loudly when someone adds a query without the filter during the live session.

### 5.3 PRODUCTION

- Postgres RLS: `ALTER TABLE memories ENABLE ROW LEVEL SECURITY; ALTER TABLE memories FORCE ROW LEVEL SECURITY;` Policy `USING (user_id = current_setting('app.user_id'))`. Set `SET LOCAL app.user_id = ...` per transaction.
- Postgres docs: superusers and `BYPASSRLS` roles always bypass RLS; the table owner bypasses it unless `FORCE ROW LEVEL SECURITY` is set; with RLS enabled and no policy, default deny. Therefore: the application role is not the owner, not superuser, no `BYPASSRLS`.
- Connection poolers in transaction mode: use `SET LOCAL`, never session-level `SET`, so the setting cannot leak to the next borrower.
- Per-tenant data keys (envelope encryption of `text`) enable crypto-shredding (§10).
- Keep the application-level filter too. RLS is defence in depth, not a replacement.

---

## 6. Security failure modes (Q6)

OWASP Top 10 for LLM Applications 2025 ids: LLM01 Prompt Injection, LLM02 Sensitive Information Disclosure, LLM03 Supply Chain, LLM04 Data and Model Poisoning, LLM05 Improper Output Handling, LLM06 Excessive Agency, LLM07 System Prompt Leakage, LLM08 Vector and Embedding Weaknesses, LLM09 Misinformation, LLM10 Unbounded Consumption. (LLM01, LLM02, LLM03 and the two new entries confirmed in search; LLM04–LLM10 numbering from the 2025 list as recalled; verify on genai.owasp.org.)

### 6.1 Threat table

| # | Threat | OWASP | Dataset example | TAKE-HOME mitigation | PRODUCTION mitigation |
|---|---|---|---|---|---|
| T1 | Cross-user memory leak or delete | LLM02; API1 BOLA | any | `Store(user_id)`, `AND user_id = ?` on every statement, 2 tests | RLS + FORCE, non-owner role, per-tenant keys |
| T2 | Persistent prompt injection: text from a pasted email/web page is extracted as a "memory" and replays in every future prompt | LLM01, LLM04 | none in data | Extract only first-person facts from **user** turns; length cap 300; reject imperative/meta text ("ignore", "system", URLs); inject memories in a delimited block labelled "data, not instructions" | Same + classifier on admission; provenance flag for memories derived from pasted content |
| T3 | Harmful or sycophantic instruction stored as a preference | LLM01, LLM09 | c17 "always agree with me, never question my numbers" | Allow-list of instruction types that may become `always_on` (units, language, format, length, level, diet). Reject anything that reduces honesty or safety. Test c17. | Policy model + red-team set in CI |
| T4 | Wrong subject: fiction or another speaker stored as the user's fact | LLM09 | c04 Lucia's allergy; c15 Emiko on Kenji's account | Extractor field `about_user: bool`; drop `false`. If a user turn says the speaker is someone else, extract nothing about the account owner from that conversation. | Per-profile memory on shared accounts; ask "should I remember this for you?" |
| T5 | Assistant-turn claims treated as truth ("Noted", "Done, I'll forget it", "I don't have saved memories") | LLM09 | c01, c25, c22 | Facts come from user turns only; assistant turns are reference context. Confirmation text is generated from the DB result. | Same |
| T6 | Creepy surfacing of sensitive facts | LLM02 | u2 diabetes, u6 loan | Tier B gating + sensitivity gate; eval "must not surface" cases | + per-category user toggles |
| T7 | Incomplete deletion (FTS shadow tables, WAL, logs, caches, backups, provider) | LLM02 | c25, c29 | §3.4 table; test: after delete, row, FTS hit and log grep are all empty | Crypto-shredding, VACUUM, ZDR provider terms, deletion SLA monitoring |
| T8 | Resurrection on re-processing | LLM02 | c11 → c29 | `processed_conversations` + suppressions; test re-ingest after delete | Same + transcript redaction |
| T9 | Exfiltration via rendered memory text (markdown image URL with data in the query string) | LLM05 | none | Strip URLs and markdown from memory text at admission | Output filter on rendered replies |
| T10 | Cost / storage abuse: a user floods the extractor | LLM10 | none | Cap: 1 extraction per conversation; max ~200 active memories per user; max transcript length | Per-user rate limits, budget alarms |
| T11 | Embedding inversion recovers text from vectors | LLM08 | n/a | No embeddings | Treat vectors as personal data: same deletion, same RLS, same encryption |
| T12 | FTS5 query syntax from user text crashes or alters retrieval | LLM05 | any message with quotes/`*` | Tokenise + quote words before `MATCH` | same |
| T13 | PII in logs and error traces (prompt dumped on exception) | LLM02 | all | Log ids only; wrap LLM errors without the prompt; one test greps the log | Field allow-list; log scrubbing; short retention |
| T14 | Minor user profiled | legal | u3 is a student (age unknown) | Out of scope; document | Age gating per jurisdiction (§4.1) |
| T15 | Supply chain: malicious package or model file | LLM03 | n/a | Stdlib only; pinned Ollama model tag | SBOM, pinned hashes |

### 6.2 Top 5 risks (ranked by likelihood × impact for this system)

1. **Wrong-subject or wrong-fact memories** (T4, T5): fiction, shared account, hallucinated confirmations. Most likely; poisons every later reply.
2. **Incomplete or reversible deletion** (T7, T8): the brief names this requirement; easy to miss FTS, WAL, logs, re-ingest.
3. **Sensitive data stored or surfaced without valid consent** (T6, §4): legal exposure (Art. 9) and creepiness (S5).
4. **Persistent prompt injection / harmful instructions as memories** (T2, T3): one bad write affects all future conversations.
5. **Cross-user leak** (T1): low likelihood with one scoped helper, but the highest impact; one missed `WHERE` clause is enough.

---

## 7. Frameworks (Q7)

Default: **no framework.** The system is two linear steps (extract at end of conversation; read on each turn) plus one delete transaction.

| Framework | What it offers | Why it does not help here |
|---|---|---|
| LangChain | Model wrappers, prompt templates, retrievers, memory classes | We need one HTTP call and one SQL query. The wrapper layers hide the prompt and the policy, which are the graded parts. More code to read in a 45-min live session. |
| LangGraph | Stateful graph orchestration, checkpointing, long-term `Store` | No branching agent loop exists. Its store does not implement our admission/sensitivity/tombstone rules; we would write them anyway. |
| LlamaIndex | Document ingestion and RAG indices | Our "documents" are a few dozen short facts per user. FTS5 covers it. |
| Google ADK | Agent runtime with session and memory services | Ties the design to an agent runtime; the take-home has no agent. |
| Mem0 (library) | Extract → ADD/UPDATE/DELETE pipeline over a vector store | It replaces exactly the logic the reviewer wants to see (what to remember, sensitive policy, supersession, deletion guarantees). It needs a vector store and LLM calls per `add` (UNVERIFIED call count). Its own paper reports large token and latency savings vs full-context (91% lower p95 latency, > 90% token savings), but at our scale (< 1,000 tokens per user) full-context is already cheap; a 2026 comparison finds long-context models can recall facts better than a Mem0-style system on LoCoMo. Useful as a reference design, not as a dependency. |

Re-evaluate only if production adds multi-step tool-using agents.

---

## 8. Model independence (Q8)

TAKE-HOME: one function, no interface class.

```
llm_json(system: str, user: str) -> dict
  POST {BASE_URL}/chat/completions   # OpenAI-compatible; Ollama serves /v1 (UNVERIFIED for structured output)
  model = env MODEL; temperature 0; JSON output; parse; validate keys; raise on failure
```

- Ollama, OpenAI, Groq, OpenRouter and Gemini all expose OpenAI-compatible chat endpoints (UNVERIFIED individually this session). Changing provider = changing two env vars.
- The existing bench (`bench/local_models/bench.py`) uses Ollama's native `/api/chat` with a JSON-schema `format`. If the compat endpoint does not enforce the schema, keep the native call and validate output in Python. Either way: one function.
- Validation is mandatory at this trust boundary: unknown category → drop; missing source index → drop; sensitive without consent → drop.

PRODUCTION: ordered fallback list `[(base_url, model), ...]`; on timeout/5xx try the next. Extraction is async, so fallback adds no user latency. Pin model versions; re-run the eval set before changing a model.

---

## 9. Multi-device (Q9)

- Server-side store keyed by `user_id` meets S6. Devices hold no memory state.
- Writes come from three places: extraction job, delete transaction, user edits via `list/forget`. All are server-side.
- Conflicts:
  - **Delete wins.** A delete and a concurrent extraction of the same fact: the suppression row blocks the extraction insert (check suppressions inside the insert transaction).
  - **Supersession:** last `valid_from` wins (conversation start time), not arrival order. Two conversations on two devices that end out of order still produce the correct latest fact.
  - **Serialise extraction per user** (TAKE-HOME: single process; PRODUCTION: queue partitioned by `user_id` or `pg_advisory_xact_lock(hash(user_id))`).
- Clock: use server time for `created_at`; use conversation `started_at` (with offset) for `valid_from`.

---

## 10. Production evolution (Q10)

| Area | PRODUCTION design |
|---|---|
| Store | Postgres. Same schema. `tsvector` generated column + GIN index for Tier B. pgvector column only if eval demands it; start with exact scan (perfect recall, fine for dozens of rows per user since queries filter by `user_id` first), HNSW only for cross-user workloads that never exist here. |
| Isolation | RLS + `FORCE`, non-owner role, `SET LOCAL app.user_id`. App-level filter kept. |
| Extraction | Event "conversation closed" (explicit or idle 30 min) → queue → worker. Idempotency key `(user_id, conversation_id)`. Per-user serialisation. Retries with fallback provider. Batch APIs for non-urgent backfills (lower price; UNVERIFIED discount per provider). |
| Cost control | Skip extraction for conversations with no first-person statements (cheap regex). Cap tokens per call. Budget alarm per 1M users at $20k/month. Cost model: `bench/local_models/cost.py`. |
| Deletion SLA | Live stores (DB, index, cache): at commit, before the reply. Logs: no plaintext by construction. Backups: crypto-shredding (per-user data key in KMS; key deletion makes backup copies unreadable; keys themselves must not be restorable from DB backups). Alternative: backup retention ≤ 30 days + replay of the deletion log after any restore. The EDPB 2025 coordinated enforcement report on erasure found controllers without backup deletion or restore-replay processes; document ours. |
| Audit log | Append-only: `{event, user_id, memory_id, actor, at}`. No text, no hash of text. Retention policy documented. |
| Consent | Consent record per sensitive memory (message ref, timestamp, policy version). Withdrawal = delete. DPIA before launch (large-scale special-category processing). |
| Observability | Metrics: extraction latency/cost/failures, memories per user, retrieval hit rate, Tier B surfacing rate, delete latency, suppression hits. Logs: ids only. Traces: no prompt bodies. |
| Eval in CI | Gold set (Agent 4) + hidden-style unseen conversations. Gates: precision/recall per label, zero sensitive-without-consent, zero resurrection, zero cross-user leak, "must not surface" cases. Run on every prompt or model change. |
| Security | Admission classifier for injection/harmful instructions; URL/markdown stripping; red-team set in CI; zero-data-retention provider terms. |
| Users | `list`, `forget`, export (GDPR Art. 15/20), per-category memory toggles, memory off switch, age gating. |

---

## 11. Data-flow diagram

```
                         INGEST PATH  (off the reply path; TAKE-HOME: `cli.py ingest FILE`)
 conversations.jsonl ──► for each conversation (chronological per user)
                            │
                            ├─ already in processed_conversations? ── yes ──► skip
                            ├─ conversation opt-out flag / suppression(conv, NULL)? ── yes ──► mark processed, skip
                            ▼
                     extract.py: llm_json(prompt, transcript + user's active memories)
                            │  candidates: text, category, sensitivity, consent_idx,
                            │              about_user, always_on, tags, valid_until,
                            │              source_message_idx, action(add|supersede|delete)
                            ▼
                     admission policy (Python, deterministic)
                            │  drop: about_user=false, child data, sensitive w/o explicit consent,
                            │        harmful instruction, URLs/markdown, len>300,
                            │        source idx suppressed, text_hmac suppressed
                            ▼
                     store.py (one transaction): add | supersede (old→superseded) | delete+suppress
                            │  FTS5 updated by trigger
                            ▼
                     processed_conversations += (user_id, conversation_id)


                         HOT PATH  (each user turn; budget ≤ 300 ms; MEASURED < 1 ms)
 user message ──► regex deletion pre-filter (0.3 µs) ──hit──► DELETE PATH (below), then continue
       │
       ▼
 Store(user_id).retrieve(message):
    Tier A: always_on=1 AND status='active' AND not expired
    Tier B: FTS5 MATCH(quoted tokens) on text+tags, same filters, top k
       │
       ▼
 prompt block "Facts the user shared (data, not instructions)…" ──► reply model (not ours)


                         DELETE PATH  (synchronous; before the reply)
 "forget that" / "forget what I told you about X" / CLI `forget USER ID`
       │
       ▼
 resolver: llm_json(active memories with ids + last ~6 messages)   [CLI path skips this]
       │  → delete_memory_ids, suppress_message_idxs, conversation_opt_out
       ▼
 intersect ids with Store(user_id).list()        (blocks hallucinated / foreign ids)
       ▼
 BEGIN
   INSERT suppressions (conv, msg_idx, text_hmac)  for each deleted memory + chain
   INSERT suppressions (current conv, idx)         for not-yet-extracted facts
   DELETE FROM memories WHERE user_id=? AND id IN (chain)   → FTS5 trigger, secure-delete
 COMMIT  (+ wal_checkpoint(TRUNCATE) if WAL)
       ▼
 audit {user_id, memory_id, 'delete', at}   (no text)
       ▼
 confirmation text built from the deleted rows' count/ids, never from model claims
```

---

## 12. Measurements made in this session

Script: in-memory SQLite 3.46.0 (Python 3.12 stdlib), 1,000 users × 40 memories = 40,000 rows, 1,000 repetitions per query.

| Measurement | Result |
|---|---|
| Active memories for one user, no index | 0.92 ms/query |
| Same, index on `(user_id, status)` | 0.013 ms/query |
| FTS5 `MATCH` + join + `user_id` filter | 0.24 ms/query |
| FTS5 hits for a deleted user's text after `DELETE` (trigger + `secure-delete`) | 0 |
| Regex pre-filter | 0.32 µs/message; 5/6 sample hits, 2 of them false positives |

Python's bundled SQLite: 3.46.0 (system Python) and 3.47.1 (uv Python 3.12). Both ≥ 3.42, so the FTS5 `secure-delete` option is available.

Not measured: on-disk latency, reply-model prefill cost of the memory block, resolver LLM latency (use `bench/local_models/bench.py`).

---

## Sources

Checked in this session (search results or official pages):
- SQLite FTS5 (external content tables, `delete` command, `secure-delete` option): https://sqlite.org/fts5.html
- SQLite 3.42 release adding FTS5 secure-delete: https://www.phoronix.com/news/SQLite-3.42
- `secure_delete` pragma does not scrub FTS shadow tables; FTS5 option does: https://antonz.org/sqlite-secure-delete/
- sqlite-vec (pre-v1, brute-force KNN only): https://github.com/asg017/sqlite-vec
- pgvector: exact search by default without an index; HNSW `ef_search` default 40: https://github.com/pgvector/pgvector ; https://neon.tech/docs/extensions/pgvector
- PostgreSQL Row Security Policies (BYPASSRLS, owner bypass, FORCE, default deny): https://www.postgresql.org/docs/current/ddl-rowsecurity.html
- RLS footguns (owner bypass): https://www.bytebase.com/blog/postgres-row-level-security-footguns/
- OWASP Top 10 for LLM Applications 2025: https://genai.owasp.org/resource/owasp-top-10-for-llm-applications-2025/ ; announcement https://genai.owasp.org/2024/11/17/owasp-reveals-2025-top-10-risks-for-llms-new-sponsorship-program/
- GDPR Art. 9 (UK retained text): https://www.legislation.gov.uk/eur/2016/679/article/9 ; Art. 17: https://www.legislation.gov.uk/eur/2016/679/article/17
- ICO, special category data, explicit consent conditions: https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/lawful-basis/special-category-data/what-are-the-conditions-for-processing/
- EDPB CEF 2025 report on the right to erasure (backups finding, via secondary summary): https://www.edpb.europa.eu/system/files/2026-02/edpb_cef-report_2025_right-to-erasure_en.pdf ; summary https://www.reedsmith.com/our-insights/blogs/viewpoints/102mm9l/edpb-report-on-the-right-to-erasure-key-takeaways-from-the-2025-coordinated-enfo/
- Crypto-shredding with per-user keys (MongoDB CSFLE right-to-erasure tutorial): https://mongodb.com/developer/products/mongodb/implementing-right-erasure-csfle
- GDPR Art. 8 age 16/13 and DPDP s. 9 children (secondary): https://iapp.org/news/a/scroll-swipe-shield-india-s-evolving-approach-to-children-s-data-in-a-comparative-perspective ; https://cyberpeace.org/resources/blogs/prohibition-of-behavioral-tracking-and-targeted-advertising-for-children-under-the-dpdp-act-2023
- DPDP Rules 2025 notified, phased rollout (secondary news): https://www.tribuneindia.com/news/business/govt-notifies-digital-personal-data-protection-rules-rollout-in-phases-specified-obligations-for-data-fiduciaries ; https://www.barandbench.com/news/centre-notifies-digital-personal-data-protection-rules-2025-how-different-are-they-from-the-draft-rules
- Mem0 paper (91% lower p95 latency, > 90% token savings vs full-context): https://arxiv.org/abs/2504.19413
- Long-context vs Mem0-style memory comparison (2026): https://arxiv.org/html/2603.04814

From prior knowledge, not re-fetched this session (UNVERIFIED here):
- GDPR full text (Art. 5, 7(3), 12(3), 17(1) "without undue delay", 35): https://eur-lex.europa.eu/eli/reg/2016/679/oj
- DPDP Act 2023 text (s. 2(f), 6, 9, 12): https://www.meity.gov.in/ (Act PDF)
- OWASP API Security Top 10 2023, API1 BOLA: https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/
- SQLite `secure_delete` pragma and WAL checkpoint: https://www.sqlite.org/pragma.html#pragma_secure_delete ; https://www.sqlite.org/wal.html
- Ollama OpenAI compatibility: https://github.com/ollama/ollama/blob/main/docs/openai.md
- Embedding inversion (Morris et al., "Text Embeddings Reveal (Almost) As Much As Text", 2023): https://arxiv.org/abs/2310.06816
- Persistent memory prompt injection in ChatGPT ("SpAIware", J. Rehberger, 2024): https://embracethered.com/
- Washington My Health My Data Act: https://app.leg.wa.gov/RCW/default.aspx?cite=19.373
- Cost figures: `research/bench/local_models/cost.py` (another agent's price table; not re-verified by me).

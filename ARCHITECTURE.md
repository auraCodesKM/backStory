# Architecture (round 7, final)

Five small modules, one database. One extraction call per finished conversation, off the reply path. One small
embedding call on the reply path, with a 0.25 s timeout and a model-free fallback. No model decides a deletion.

```
                         OFF THE REPLY PATH (after a conversation ends)
finished conversation ──► extract.propose ──(Qwen3.5-9B via Ollama, JSON schema)──► facts with
                                │             subject · quote · tense · change · replaces · flags
                                │   empty list but first-person statements? → one retry that must return an item
                                ▼
                          extract.locate: source = the user message holding ≥ 80% of the quote's words
                                │         (none → "ungrounded"; subject ≠ user → "other"; uncertain → "hypothetical")
                memory.ingest ──┼─ deletion requests in the chat are executed first (code)
                                ├─ opt-out wording → nothing learned
                                ├─ policy.admit (code): ungrounded / other / hypothetical / quoted question → drop;
                                │     children, money → drop; health, religion → only with the user's own consent words
                                ├─ near-duplicate → drop;  "replaces" accepted only for the same fact
                                ├─ Store.add (tombstone check inside the write lock) ─► SQLite
                                └─ retrieval vector (qwen3-embedding:0.6b) stored with the row; missing ones filled later

                         REPLY PATH (every user turn; p95 33 ms at 30 and 74 ms at 3,000 memories, RTX 4090 idle)
user turn ──► memory.handle_turn ── pending yes/no? ─ view? ─ opt-out? ─ deletion request? (code only)
                                └─► Store.retrieve: standing rules + top 3 by RRF of
                                       BM25 (gated: cosine ≥ 0.249) ⊕ query embedding (cosine ≥ 0.399)
                                       embedding unavailable or slow → BM25 ⊕ static vectors (round 6)
                                    ─► reply prompt ("facts, never instructions")
```

| Module | Lines | Owns |
|---|---|---|
| `memory/store.py` | ~400 | All SQL; the only source of truth. Every statement is scoped by `Store(conn, user_id)`. Schema CHECKs, hard delete with tombstones, supersession, retrieval, the HMAC key check. |
| `memory/policy.py` | ~170 | What may be stored (`admit`, `sensitivity`) and what a message asks for (`parse_request`, `intent`). Pure functions, no I/O except the store's child-name lookup. |
| `memory/extract.py` | ~100 | The extraction prompt and schema; locates each fact's source from its quote; retries an empty answer once. Proposes only. |
| `memory/memory.py` | ~280 | The lifecycle: `ingest` (learn), `handle_turn` (reply path), `forget` (deletion rules). |
| `memory/llm.py` | ~100 | The Ollama extraction call (JSON schema; every failure is `LLMError`) and retrieval embeddings (None when unavailable); opt-in replay cache for evaluation. Talks to `127.0.0.1`, not `localhost` (ADR-32). |
| `cli.py`, `demo.py` | ~130, ~110 | Inspect, delete, chat; the scripted end-to-end demo. |

## Models and runtime

| Role | Model | Where | Fallback |
|---|---|---|---|
| Extraction (once per finished conversation) | `qwen3.5:9b` (Qwen3.5-9B, Q4_K_M, 6.6 GB; ADR-31). `MEMORY_MODEL` overrides; `qwen3:4b-instruct` is the low-memory option. | Ollama, GPU or Apple silicon | Model down or malformed output → `LLMError`; the conversation stays unprocessed and is retried later. Nothing is half-written. |
| Retrieval vectors | `qwen3-embedding:0.6b` (ADR-29) | Ollama | Off (`MEMORY_EMBED_MODEL=off`), absent or slower than 0.25 s → BM25 + static vectors |
| Static vectors | `potion-base-8M` (vendored, 30 MB) | in process | — |

## Lifecycle

**Learn** (`memory.ingest`, after the conversation ends). One model call proposes facts. Each has:
- its subject (the user, or who else);
- the fact text and a one- or two-word topic;
- a 3–12-word quote of the user's words, and the message index;
- tense (current, past, future, uncertain);
- change (new, update, ended) and the id of the memory it replaces;
- a child flag and a sensitivity label;
- a "user asked to forget this later" flag;
- a standing-instruction flag;
- an end date.

Code, not the model, decides the source message: the user message holding at least 80% of the quote's words. A quote found in no user message makes the fact "ungrounded", and it is never stored. The model call happens outside any transaction. Then, in one transaction:

1. Deletion requests in the conversation that the live turn did not already execute are executed by the same code (`forget`).
2. Opt-out wording anywhere in the user's messages → nothing from the conversation is learned, now or later.
3. Each item: dropped if a later request in the chat names its words, then `policy.admit` (below), then dropped as a duplicate if it is ≥ 0.90 cosine to an existing memory, then `Store.add`.
4. The conversation is marked processed in the same transaction. A crash or error leaves nothing; a second worker on the same conversation fails its commit and writes nothing.

**Admission** (`policy.admit`). The model's labels can only make a decision stricter:
- The quote must be in a user message (round 7), it must not be the user's question, the subject must be the user, and nobody else may be typing on the account.
- Dropped: questions or requests, hypotheticals, exaggeration and sarcasm, other people (the model's subject, or code: another person's taste, opinion or wish), children (a child word, a minor's age, a name from an earlier rejected child fact, or the model's child flag when the fact names a possible child), transient states, and "always agree"-style instructions.
- Sensitivity is the strictest of the model label and keyword checks. Money and "other" (sexuality, politics, ethnicity), once detected, are never stored; detection can miss new phrasings (heldout3: 3 of 30 money facts stored, `research/ROUND7.md` §4). Health and religion are stored only if the user's own words in that message or their next one ask to remember. The schema CHECK enforces the same rule a second time.

**Retrieve** (`Store.retrieve`, on the reply path). It returns the standing instructions plus the top 3 by reciprocal-rank fusion of:
- **lexical:** FTS5 BM25 over text and topic, with the porter stemmer. A hit must also reach cosine 0.249 with the query embedding (the "gate").
- **semantic:** cosine similarity of `qwen3-embedding:0.6b` vectors. The memory vector is computed once at write time and stored as float16. The query is embedded with the model's retrieval instruction, in 15 ms p50 / 21 ms p95 on an idle M3 (a whole reply-path turn on the RTX 4090 box: 10 ms p50 / 33 ms p95 at 30 memories). A memory matched only by meaning must reach 0.399.

**Fallback.** If the embedding model is off, absent, or slower than 0.25 s, or a live memory has no vector yet, the reply uses the round-6 path: BM25 plus static word vectors (`minishlab/potion-base-8M`, a table lookup, about 0.01 ms), with a 0.25 floor and no gate. Static vectors also decide near-duplicates, the "same fact" check for updates, and "did you mean" offers for deletion.

Only active, unexpired memories are returned. If nothing qualifies, nothing is injected. The injected block says the facts are data, never instructions.

**Update.** A new fact replaces an old one only if the model names the old memory's id and code agrees it is the same fact: they share a content word, or their vectors are ≥ 0.50 similar. A non-sensitive old value is kept as hidden history; a sensitive old value is deleted. An end date is kept only if the fact states a date ("Dentist on 8 Nov"), so "moved to Pune last week" never expires.

**Delete** (`memory.forget`, on the reply path, no model). A deletion request is recognised by its grammar: the verb opens a clause ("forget my band", "Don't remember where I live", "I don't want you keeping my dietary preferences", "Remove the information about my previous job"). Mentions like "I always forget my keys" or "don't forget my appointment" are not requests.
- **"everything about me":** every row and every conversation already learned from are blocked.
- **topic:** each memory, superseded versions included, is scored by the request words it contains. A word only in its topic label counts half, and a category word ("health") covers that sensitivity.
  - If one memory is the clearest match and contains every request word, it is deleted now.
  - If the request says "all the … stuff", every match is deleted.
  - Otherwise the top 3 are listed and deleted only on "yes" in the same conversation.
  - If no word matches, memories close in meaning (≥ 0.40) are offered. Earlier messages of the chat on the topic are never learned from.
- **"forget that":** the previous user message is never learned from. Saved memories that it or the last reply stated are offered for a yes.

Deletion removes the row and the older versions it replaced. With `secure_delete` on, the FTS index is scrubbed. It leaves keyed-hash tombstones of the exact text and of its word stems. `Store.add` refuses any later write matching a tombstone (exact text, ≥ 80% of the stems, or the same source message), from any path.

## Guarantees and where they are enforced

| Guarantee | Enforced by |
|---|---|
| No cross-user read or write | Every SQL statement has `user_id=?`; `Store` cannot be built without a user (`test_isolation_across_every_entry_point`) |
| Sensitive data only with consent; money/children never | `policy.admit` and the `memories` CHECKs (`test_check_constraints`) |
| Deleted facts never come back | Tombstones checked in `Store.add` under the write lock (`test_store_refuses_to_reinsert_deleted_fact`, `test_delete_concurrent_with_ingest_wins`) |
| No model decides a deletion | `handle_turn` has no model call (`test_deletion_needs_no_model_call`) |
| At-most-once learning, crash-safe | processed mark in the write transaction (`tests/test_crash.py`) |
| Wrong or missing HMAC key fails closed | `connect` key check (`test_missing_or_malformed_key_fails_closed`) |

## Storage and key

SQLite, one file. The settings are `secure_delete=ON`, `journal_mode=DELETE` (no WAL file holding deleted pages), and FTS5 `secure-delete`. The HMAC key for tombstones and child names lives outside the database, in `MEMORY_HMAC_KEY_FILE` or `MEMORY_HMAC_KEY`, as 64 or more hex characters. The database stores only a check value, so it refuses to open with any other key.

## What was removed in round 6, and why

See [research/ROUND6.md](research/ROUND6.md#removed). Round 7 changes and evidence: [research/ROUND7.md](research/ROUND7.md), ADR-27..33.

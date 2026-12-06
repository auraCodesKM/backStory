# Engineering audit (2026-12-05, before simplification at `a7d0ed5`)

Scope: every production module (`memory/*.py`, `cli.py`), how the eval and tests reach into them, and the guarantees the take-home asks for (learn, retrieve, view/delete/forget, update; < $0.02 / user / month; < 300 ms added latency).

## 1. Current architecture

```
cli.py ──► memory/extract.py ──► memory/store.py (SQLite + FTS5, only SQL)
   │          │  ▲   └─► memory/jev.py      (optional TypeSafe check, env flag)
   │          │  │   └─► memory/gemini.py   (optional cloud provider, lifetime 40-request ledger)
   │          ▼  │ (lazy import: cycle)
   └────► memory/forget.py (hot path: intents, resolver LLM, related LLM, retrieval)
```

| Module | Lines | Owns |
|---|---|---|
| `store.py` | 398 | schema, per-user `Store`, add/supersede, delete + tombstones, child-name hashes, pending deletions, 5 retrieval modes |
| `extract.py` | 435 | LLM transport + cache + provider dispatch, prompts v2/v3/v4, 13 regexes, `admit()`, ingest pipeline, **model-driven deletion**, deletion word-overlap check, date rolling |
| `forget.py` | 178 | intent regexes, **resolver LLM**, related-topic LLM, confirmation, retrieval call |
| `gemini.py` | 170 | cloud provider + experiment budget ledger |
| `jev.py` | 61 | optional third-party sensitivity check |
| `cli.py` | 134 | demo commands |

## 2. Main sources of complexity

1. **Deletion is decided in two places by two different mechanisms.** At ingest, the extraction model's `forget` ops pick target ids (filtered by a word-overlap check); in the hot path, a separate resolver LLM picks ids and flags (filtered by the same check with a different window). The overlap helper lives in `extract.py`, its callers in both modules, hence the import cycle.
2. **The resolver LLM adds nothing measurable.** Replacing it with "every active memory, then the existing word-overlap check" gives **identical results on every forget turn** of the real and synthetic replays (deletion precision/recall, leaks, ops; checked by cache identity of the follow-up call). Its only effect is 10–30 s of latency on forget turns and a second, probabilistic voice in a decision the brief says must be ours.
3. **Experiment switches live in the production path.** `ingest_conversation(rules=False)` turns off every admission rule (an ablation, EXP-06) and is reachable from the public function; `slots=False` likewise. A policy layer with an off switch is not a policy layer.
4. **Experiment code lives in the production package.** Prompts v3/v4 (not adopted), the Jev hook inside `admit()` (EXP-08: changed 0 decisions; sends memory text to a third party), and the Gemini provider whose budget ledger would stop a real deployment after 40 requests.

## 3. Correctness, privacy and concurrency findings

| # | Severity | Finding | Evidence |
|---|---|---|---|
| A1 | **P0 privacy** | "Forget everything" mid-conversation deletes stored rows and suppresses past conversations, but not the **current** one: facts said earlier in the same chat are learned at ingest. | `handle_user_turn` → `delete_all()` suppresses only `processed_conversations` |
| A2 | **P0 deletion** | Tombstones are checked in `admit()` only. Any other caller of `Store.add` (or a delete that lands between `admit` and `add`) can re-insert a deleted fact. | `Store.add` has no suppression check |
| A3 | P0 robustness | A resolver failure or timeout on a forget turn raises out of `handle_user_turn`: the user's reply fails. The hot-path call has a 300 s timeout. | `llm_json(..., timeout=300)` |
| A4 | P1 concurrency | Two workers ingesting the same conversation both pass `is_processed()` and both write: duplicates. | check-then-act |
| A5 | P1 failure | Malformed model output is turned into "no memories" and the conversation is **marked processed**: it is silently lost, never retried. | `_invalid` branch |
| A6 | P1 robustness | A model reply with a non-dict memory item (`["x"]`) raises `AttributeError` and aborts the ingest. | `mem.get` on str |
| A8 | **P0 deletion** | A same-topic proposal had no conversation binding: "yes, a pasta recipe please" opening the next chat confirmed yesterday's proposal and deleted the memories. | `pending_deletions` keyed by user only |
| A7 | P2 | Tombstones block a deleted fact forever, including if the user later volunteers it again. Intentional (F-29), but a UX cost. | `is_suppressed(text)` |

## 4. What should remain (already the simplest reliable option)

- **SQLite + FTS5, one `Store(user_id)` that owns all SQL**; NULL-safe consent CHECKs; FTS secure-delete; hard delete + keyed tombstones. Small, testable, no server.
- **One extraction call per finished conversation, qwen3:4b + prompt v2**, with deterministic admission rules after it. Every alternative tried (v3, v4, qwen3:8b, Gemini) failed to beat it on held-out data.
- **Two-tier retrieval** (always-on preferences + FTS on text and tags), no LLM, ≈ 0.05 ms. Inject-all was measured and fails abstention.
- **Slot supersession**, ancestors-only chain delete, sensitive old values hard-deleted on supersede.
- **Topic-deletion proposals with confirmation** (ADR-19): the one place where a probabilistic judgement is useful, because a human confirms it and it can only *suggest*.
- Child-name hashes and the question/hypothetical/hyperbole rules: deterministic, restrict-only, cheap.

## 5. What should be simplified or removed

| Change | Why | Risk control |
|---|---|---|
| Replace the resolver LLM with one deterministic `forget.resolve()` used by **both** the hot path and ingest; ignore the extraction model's `forget` ops | Removes an LLM call, a prompt, a schema and the duplicate path; deletion becomes predictable | Replay identical on real + synthetic; deletion cases re-measured |
| New `memory/llm.py` (Ollama call + eval cache) | Breaks the extract ↔ forget cycle; one place for timeouts | Request body unchanged → cache keys unchanged → every recorded run replays |
| Remove `rules=` / `slots=` switches | No production off-switch for policy | EXP-06 results stay recorded; reproducible at `a7d0ed5` |
| Remove `memory/jev.py` and its hook | No measured gain (EXP-08), third-party data flow inside the policy layer | Findings stay in research/; reproducible at `a7d0ed5` |
| Move Gemini provider and prompts v3/v4 to `eval/` | Experiment tooling, not product code | Benchmarks replay from `eval/` |
| Keep the extraction schema's `forget` field | Changing the schema changes cache keys and would force a re-run of every recorded extraction | Field documented as ignored |

## 6. Target architecture

```
cli.py
  ├─► memory/extract.py   extraction call + admission rules (+ forget.resolve for deletion requests)
  └─► memory/forget.py    hot path: view / opt-out / forget (deterministic) / confirm, retrieval,
                          optional same-topic suggestion (LLM, confirmation-gated)
          both ──► memory/llm.py    one Ollama JSON call, timeout, eval-only cache
          both ──► memory/store.py  per-user SQL; enforces consent (CHECK), tombstones (in add), claims
```

Decision boundaries: **policy = code** (identity, consent, sensitivity, deletion and its propagation, expiry, supersession, admission, retrieval permission); **LLM = proposals only** (candidate memories at ingest; same-topic suggestions the user must confirm).

## 7. Plan (executed in this order)

- **P0:** fix A1, A2, A3, A8; deterministic deletion in one function; tests for each.
- **P1:** `llm.py`; remove switches, Jev, in-package Gemini and v3/v4; A4 atomic claim; A5/A6 predictable failure; tests.
- **P2:** re-run original eval (must match baseline), deletion eval, latency (normal path, forget path, model call) and cost.
- **P3:** README rewrite, ARCHITECTURE update, ADR-20.

Not changed: retrieval modes stay in `Store.retrieve` (no safety effect; they keep EXP-05 reproducible). A7 is documented, not changed (no demonstrated failure in the data; changing tombstone scope is a privacy trade-off for the product owner).

## 8. Outcome (after implementation)

- Every finding A1–A6 and A8 was reproduced on `a7d0ed5` with the model stubbed, fixed, and covered by a regression test (FAILURE_ANALYSIS F-37..F-44). A7 is documented, not changed.
- Product code 1,376 → 1,140 lines; two modules removed from the product (`jev.py` deleted, `gemini.py` moved to `eval/`), one added (`llm.py`); the import cycle is gone; no switch can turn the policy off.
- Original replay eval identical (all metrics and failure records). Topic deletion: immediate 14/21 unchanged, 0 false deletions, 18/21 after confirmation (was 19/21). Forget turn live p50 4.8 s → 2.5 s. Details: EVALUATION_REPORT §13, ADR-20.
- Claim in §2.2 checked against the final implementation: the replay is identical; on the deletion cases the immediate step is identical and one confirmed proposal is lost.

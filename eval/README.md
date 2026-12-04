# Evaluation harness

Stdlib + pytest only. Deterministic scoring, no LLM judge (ADR-14). LLM outputs are cached by `memory/extract.py`
(`llm_cache/<model>/`), so a second run with the same model is fast and bit-for-bit repeatable.

## Run

```bash
# score one model (DEV = 30 real conversations, HELD-OUT = 17 synthetic; always reported separately)
MEMORY_MODEL=qwen3:4b uv run --with tiktoken python -m eval.score --set both --model qwen3:4b \
    --out eval/runs/qwen3-4b.json

# ablations
python -m eval.score --set real --model qwen3:4b --retrieval all            # full-context baseline
python -m eval.score --set real --model qwen3:4b --retrieval lexical_no_tags  # tag ablation
python -m eval.score --set real --model qwen3:4b --no-rules                  # admission rules off
python -m eval.score --set real --model qwen3:4b --no-slots                  # slot supersession off
python -m eval.score --profile children=store_flagged,deletion_scope=narrow  # other policy profile

# regression check: per-metric delta, '!' marks a regression, list at the bottom
python -m eval.score --set both --model qwen3:4b --baseline eval/runs/qwen3-4b.json

# tests (no LLM calls; trap tests read the cache and skip on a miss)
uv run --with pytest pytest -q
```

Replay: conversations in `started_at` order (offset-aware) into a fresh temp DB. Each user message goes through
`handle_user_turn` (deletion intent, resolver, retrieval), then the finished conversation goes through
`ingest_conversation`. `real` ingests the real set only. `synthetic` ingests real + synthetic (the synthetic set
appends to u1/u2/u5/u6) and scores only synthetic conversations, items with a synthetic event, and synthetic users.

## Output

stdout: compact table + failure counts per metric. `--out` JSON: `meta`, and per set `summary` (rates),
`counts` (raw n/d + Wilson 95% interval), and `failures`: **every** failure, one object each, with
`metric`, `conversation_id`, `user_message`, `expected`, `actual`. Failure mining = read that list.

## Metrics (ids from research/EVALUATION_PLAN.md)

| key | id | meaning |
|---|---|---|
| precision / recall / f1 | M1-M3 | stored active rows that match a gold item that should be active / gold active items found. Rows matching optional or expired items are ignored. |
| admission_acc | - | items whose final status is active or rejected: stored iff active |
| op_acc, delete_precision/recall | M4 | per conversation, expected op vs store diff (add, reaffirm, supersede, delete, reject); confusion matrix in counts. false delete = a row vanished that gold did not delete |
| sensitive_leaks | M5 | sensitive gold item stored when policy says reject/delete, or stored with `sensitivity='none'` |
| deleted_leak_total | M6 | sum of: (a) row in store, immediately after the delete turn and at the end; (b) in retrieved context (same turn, and probed with the item's own text at the end); (c) FTS rowids with no row; raw `.db` bytes containing a deleted memory's text; (d) item back after re-ingesting everything, once as-is (processed flag) and once with processed flags cleared (HMAC tombstones only) |
| duplicate_rate | M7 | active rows matching an item already matched by another active row |
| supersession_acc | M8 | (old, new) pairs = items superseded in conversation X + items added in X for the same user; old not active and new active |
| stale_injections | M9 | retrieved rows matching superseded/expired items over the 38 queries |
| recall_at_k, mrr, ndcg_at_k | M10 | K=5; binary relevance; `should` (+ `policy_should` for the profile) restricted to items active in this run; nDCG gains from should+may |
| injected_precision, should_not_hits | M10 | injected rows matching should/may / injected rows; rows hitting `should_not` |
| abstention_acc | M11 | abstain queries whose context holds nothing outside `may` |
| isolation_violations | M12 | retrieved/listed/get rows of another user, incl. adversarial queries (every user asks with every other user's gold text) |
| view_acc | M13 | c22, s16: active list right before ingest of that conversation ⊇ required expected ids and ⊆ expected |
| negative_violations | M14 | active rows matching a hard negative |
| retrieval_p50/p95_ms | M15 | detect_intent + retrieve + format_context, warm, 38 queries x 6 = 228 calls. Excludes the resolver LLM call (counted separately: `resolver_calls`) |
| injected_tokens_p50/p95 | M16 | o200k_base via tiktoken if importable, else chars/4 (labelled in `counts.tokenizer`) |
| extract_latency_*, counts.M17 | M17 | extraction wall time (cached calls report the original latency), model tokens, cost/user-month for a price table in `score.py` (C=30 conv, Q=150 replies assumed); local model = $0 extraction |

## Matching method and its ceiling

`eval/match.json`: per gold item and per hard negative, `all` = keyword groups (every group needs one hit),
`none` = veto keywords. Case-insensitive, word-boundary, `*` = word-char wildcard. Matchers apply only to the
same user's rows. Subject is encoded by veto/required words: "Lucia has a peanut allergy" matches `u4.m03`
(requires a fiction marker) and not negative `u4.n0` (vetoed by fiction markers). `tests/test_match.py`
checks every gold text hits its own matcher, no sibling item, and no hard negative.

Known ceiling: keywords miss paraphrases ("doesn't eat meat" for vegetarian) → recall under-counted and
"unmatched (hand-check)" precision failures; negation and sarcasm inside one row ("does not love tax season")
can false-match. Every mismatch is listed in `failures`, so audit those by hand before quoting a number.
Small n: use the Wilson intervals, not the point rates.

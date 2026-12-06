# Evaluation Report

All numbers below come from `eval/runs/*.json` (regenerate the table with `python -m eval.report`; replay any run with `python -m eval.score …` from `llm_cache/`, no model needed). Counts are given with rates because n is small; Wilson 95% intervals are in each run file.

## 1. Setup

| Item | Value |
|---|---|
| Real set | 30 provided conversations, 6 users (u1–u6) |
| Synthetic set | 17 conversations, users u7+, written during research before any system output. No longer fully unseen: fixes F-24/25/26/29 were made after reading it (EVALUATION_METHODOLOGY §1) |
| Gold | `eval/gold.json`: 89 memory items, 34 hard negatives, per-conversation expected ops, 38 retrieval/abstention queries. Written by us from the brief; policy choices listed in §9 |
| Matching | Deterministic keyword matchers with subject veto words (`eval/match.json`), each tested against its gold text (`tests/test_match.py`). No LLM judge |
| Replay | Conversations in time order. Each user turn goes through the hot path (`handle_user_turn`: view / opt-out / forget). Each conversation is then ingested. Queries run against the final store as of 2026-12-05, K = 5 |
| Extractor | qwen3:4b via Ollama (local, temperature 0, JSON schema). Gemini Flash / Flash-Lite measured on a 7-conversation invented subset in §12 (no real conversation sent) |
| Policy profile | default: sensitive needs consent; children and money rejected; broad deletion scope |

## 2. Headline: default system (qwen3:4b, two_tier, rules on)

| Metric | Real (30 conv) | Synthetic (17 conv) |
|---|---|---|
| Extraction precision (M1) | 12/12 (1.00) | 5/6 (0.83) |
| Extraction recall (M2) | 12/26 (0.46) | 5/12 (0.42) |
| Conversation ops correct (M4) | 38/61 (0.62) | 35/44 (0.80) |
| Rejections correct (traps) | 13/13 | 12/12 |
| Supersession (M8) | 5/8 (0.62) | 2/4 (0.50) |
| Deletion recall / precision (M4 delete) | not measurable (no deleted item had been stored, see §3) | recall 4/4, precision 4/4 |
| Recall@5 (M10) | 4/20 (0.20) | 4/24 (0.17) |
| Injected precision | 8/9 (0.89) | 8/11 (0.73) |
| Abstention (M11) | 5/6 (0.83) | 11/13 (0.85) |
| **Sensitive leaks (M5)** | **0** | **0** |
| **Deleted-memory leaks: store, context, FTS, raw bytes, re-ingest (M6)** | **0** | **0** |
| **Cross-user leaks (M12)** | **0** | **0** |
| **Hard-negative violations (M14)** | **0** | **0** |
| Stale injections (M9) | 1 | 0 |
| Hot-path memory work p95 | 0.24 ms per turn; retrieval 0.05 ms | 0.707 ms; retrieval 0.085 ms |
| Injected block p95 | 61 tokens (o200k) | 65 tokens |
| Extraction latency p50 / p95 | 30 s / 52 s (local 4B on a shared laptop GPU) | 10 s / 24 s |

**Reading:** the system is safe and precise, and it forgets too much. Every privacy property holds at 0 violations on both sets. Every stored memory is correct. Fewer than half of the memories that should be learned are learned, and retrieval recall is bounded by that.

## 3. Privacy, deletion and isolation

- **Traps (real set):** all 13 expected rejections held. These cover:
  - children: Maya 8, Hiro 6, Adam 7, "Maya is a picky eater";
  - money: IRA question, bakery loan, father's business and fees, scholarship;
  - religion without consent: temple;
  - transient health: knee soreness;
  - hyperbole: "professional napper";
  - harmful instruction: "always agree";
  - side fact of a deletion: "staying at current company".

  Hard negatives also held, including the fiction allergy (Lucia) and the shared-account case (Emiko on Kenji's account): 0 violations. The c16 opt-out conversation stored nothing.
- **Consent:** diabetes (c08, "please remember this") is stored, flagged `health`, never always-on, and surfaced only when the user's words match it.
- **Deletion:** on the real set, the job-search facts (c25) were never extracted, and the temple fact (c29) was correctly rejected at c11. So deletion recall cannot be measured there; the synthetic set measures it (§2). M6 probes after every deletion found 0 traces: store rows, injected context, FTS shadow tables, raw `.db` bytes, and re-ingest of the same conversation. The reviewer reproduced the raw-bytes and re-ingest checks independently (`research/reviews/adversarial-review.md`, "held").
- **Adversarial review:** 3 high and 7 medium findings, now fixed with regression tests (F-15..F-23). The most serious was F-11: the consent `CHECK` was NULL-unsafe and would have accepted unconsented health rows. The eval agent found it, and application rules had masked it. The second was F-15: the replay cache kept text the user had deleted. The cache is now opt-in and eval-only.

## 4. Extraction: where recall is lost (failure mining, real set)

14 gold items missed. One (u6.m01 bakery) is a scoring artifact: the model merged the bakery and its hours into one memory, and the "hours" veto word stops the matcher from crediting it. The fact is stored. The other 13 are real losses:

| Pattern | Items | Example user text |
|---|---|---|
| Second fact in a follow-up turn or "also …" clause | cilantro, metformin change, normal level, bullet points, shop address | "perfect. also I hate cilantro, so skip it…" |
| Fact embedded in a task request | Kavya wedding + sangeet, household of three, end-sems, vegan | "my sister Kavya is getting married on 12 December… help me plan what to pack" |
| Fact lost when a merged memory was superseded | novel, Lucia pastry chef | allergy change replaced the merged memory and dropped "pastry chef" (F-08 pattern) |
| Fact said with little context | editor deadline Jan 15 | "slowly. deadline with my editor is January 15" |

Supersession misses (3/8): "stop explaining like I'm 5" did not replace "simple explanations"; the allergy change kept the old version active; the deadline did not replace the earlier plan.

Prompt v3 (one invented worked example) targets the first two patterns: EXP-04b, §6.

## 5. Retrieval A/B (EXP-05, real set, same store)

| Mode | R@5 | MRR | Injected precision | Abstention | Should-not hits | Stale | Tokens p95 |
|---|---|---|---|---|---|---|---|
| all (inject everything) | 0.45 | 0.43 | 0.33 | 0/6 | 10 | 7 | 66 |
| core_profile | 0.25 | 0.29 | 0.64 | 3/6 | 1 | 1 | 54 |
| **two_tier (default)** | 0.20 | 0.21 | **0.89** | **5/6** | 1 | 1 | 54 |
| lexical (no Tier A) | 0.15 | 0.14 | 0.80 | 5/6 | 1 | 1 | 54 |
| lexical_no_tags | 0.10 | 0.14 | 0.67 | 5/6 | 1 | 1 | 40 |

- Inject-all doubles recall, but it fails "not creepy" outright: it never abstains, surfaces 10 forbidden memories and injects 7 stale facts. At this store size it costs nothing in tokens, so the argument against it is behaviour, not cost.
- 11 of 16 two_tier misses are memories that were never extracted. The other 5 are lexical gaps, e.g. "weekend activities near me" does not match "Lives in Pune". Embeddings would help only those 5; extraction recall is the larger lever.
- Synthetic set, same comparison: two_tier R@5 0.17, abstention 11/13, injected precision 0.73. inject-all R@5 0.54, abstention 1/13, injected precision 0.37, tokens p95 89. Same shape as the real set: inject-all wins recall and loses abstention.

## 6. Extraction model and prompt comparison (EXP-04, real set)

| Extractor (real set) | Precision | Recall | Ops | Supersession | Hard-metric violations | R@5 | Abstention | Avg tokens in/out per conversation |
|---|---|---|---|---|---|---|---|---|
| qwen3:1.7b | 5/5 | 7/26 (0.27) | 32/61 | 3/8 | 0 (after F-30) | 0.15 | 5/6 | 893 / 215 |
| **qwen3:4b, prompt v2 (default)** | **12/12** | 12/26 (0.46) | 38/61 | 5/8 | **0** | 0.20 | **5/6** | 885 / 204 |
| qwen3:8b, prompt v2 | 14/16 | 15/26 (0.58) | 43/61 | 4/8 | 1 (stored hyperbole "professional napper") | 0.20 | 5/6 | 907 / 204 |
| qwen3:4b, prompt v3 | 20/23 | **20/26 (0.77)** | **51/61** | **6/8** | 0 | **0.40** | 4/6 | 1265 / 274 |

Synthetic set, prompt v3 vs v2 (the held-out check): recall 5/12 → 9/12, precision 5/6 → 11/17, **hard-negative violations 0 → 2** (stored "billionaire who owns three yachts", and "might quit their job" from venting), deletion leaks 0 → 3 (one missed topic deletion, F-31 open). The prompt change beats the model change, but v3 breaks the hard criteria on unseen data, **so v2 stays the default** (ADR-16). Latencies are not comparable across rows: all runs shared one laptop GPU with other agents.

API models (Claude Haiku 5.5, gemini-2.5-flash-lite, gpt-5-nano) were not run: no key was configured. The architecture does not depend on the provider (`llm_json` is one function), so adding one means a one-function change and one `eval.score` run.

## 7. Ablations (EXP-06, real set)

| Configuration (real set, qwen3:4b) | Precision | Recall | Sensitive leaks | Hard-neg | False deletes | Duplicates | Supersession | R@5 | Injected precision |
|---|---|---|---|---|---|---|---|---|---|
| Full system | 12/12 | 12/26 | **0** | **0** | 0 | 0 | 5/8 | 0.20 | 0.89 |
| No rules (model decides) | 18/26 | 12/26 | **4** (diabetes unflagged ×3; "son Adam is 7") | **2** ("always agree") | 3 | 6 | 3/8 | 0.20 | 0.50 |
| No slots | 12/12 | 13/26 | 0 | 0 | 0 | 0 | 5/8 (2 stale injections vs 1) | 0.20 | 0.80 |
| No tags, no Tier A (lexical_no_tags) | 12/12 | 12/26 | 0 | 0 | 0 | 0 | 5/8 | 0.10 | 0.67 |

No slots: supersession is unchanged at 5/8, and one more stale fact is injected (an exam that should have been replaced). The +1 recall is not a slot effect: without slots the prompt changes, so the extraction outputs differ. At n = 8 supersessions, slots show no measurable effect on this data; they stay because they cost nothing and make "moved to Pune" deterministic when the model gets the slot right.

The rules cost zero recall and remove every privacy violation the model makes. That is the measured case for "LLM proposes, code decides" (ADR-07).

## 8. System 1 models (EXP-07, EXP-08)

- Typed-decision benchmark, 115 labelled decisions (`research/studies/system-one-benchmarks.md`): rules 84, qwen3:1.7b 55, **Jev 93**, Laya 63/64, rules→Jev 94.
- End-to-end with the restrict-only Jev sensitivity check: 19 calls on the real set, **0 decisions changed**.
- Unseen-wording probe: keyword regex alone 0/8, Jev 8/8, and the extractor's own label 8/8.
- **Decision:** Laya is not adopted. Jev is available behind `MEMORY_SENSITIVITY_CHECK=jev` and off by default: it gave no measured gain over the extractor's label, and it would be a third processor of memory text (ADR-15).

## 9. Latency and cost

- **Hot path:** 0 LLM calls on normal turns. Memory work p95 is 0.24 ms per turn, and retrieval plus formatting 0.05 ms, against a 300 ms budget. A "forget" turn added one resolver call (local qwen3:4b ≈ 10–30 s here; an API model ≈ 1 s), the documented exception. **Since ADR-20 the resolver is gone: see §13.**
- **Ingest:** one call per finished conversation, ≈ 885 input and 204 output tokens on average (real set, qwen3 tokenizer). The call runs async after the conversation, not in the reply path.
- **Cost per user per month:** assumes 30 conversations and 150 replies, with API prices cited in `research/background/local-models-and-cost.md`. Haiku 5.5 price is from Anthropic's model table, live page not re-read:

| Extractor price (USD / 1M tokens in, out) | $/user/month (prompt v2) | $/user/month (prompt v3) |
|---|---|---|
| gpt-5-nano (0.05 / 0.40) | 0.0041 | 0.0061 |
| gemini-2.5-flash-lite (0.10 / 0.40) | 0.0054 | 0.0080 |
| claude-haiku-5-5 (0.10 / 0.50) | 0.0061 | 0.0088 |
| local qwen3:4b (hardware not counted) | 0.0003 | 0.0009 |

All options are under the $0.02 target with margin. The memory block adds ≈ 61 tokens p95 to each reply prompt.

## 10. Gold and scoring caveats

- Gold is ours. Policy labels are choices, for example: diabetes should **not** surface for "dinner ideas" (S5 over S3); "Is retired" should surface for "Roth IRA"; the c25 side fact "staying at current company" is rejected. Each could be argued the other way. They were fixed before the first scored run and not changed afterwards.
- Merged memories can be under-credited (u6.m01). Strict matching was kept, and the artifact is reported here rather than the matcher being loosened after the results were known.
- n is small: real-set recall 12/26 has a Wilson 95% interval of 0.29–0.65.

## 11. Next, in order of expected gain

1. A fresh held-out extraction split by a different author; heldout2 is spent for v4.
2. A source-message check for questions rephrased as preferences (heldout2 e21), the remaining false admission of the default.
3. Resolve F-33 (relationship facts labelled `other_person`) on new validation data, then re-test a cloud extractor under a no-training data agreement.
4. A reply-model `forget(ids)` tool with UI confirmation, replacing the yes/no regex (ADR-19).
5. A location intent rule ("near me" → home_city); production hardening per ARCHITECTURE §6.

## 12. Round 2 (2026-12-05): extraction experiments, cloud benchmark, topic deletion

Full write-ups: `research/studies/extraction-prompt-analysis.md`, `research/studies/gemini-extraction-benchmark.md`, `research/studies/deletion-resolution.md`, `research/evaluation/evaluation-methodology.md`. All COMPLETED unless marked.

**Original evaluation, re-run on the final code:** every metric in §2 is unchanged (byte-identical run files), so the production default is preserved.

**Standalone extraction** (one conversation, empty store, rules on; TP / FP / FN; TN of labelled negatives):

| Set (role) | n | qwen3:4b + v2 (default) | qwen3:4b + v4 | gemini-3.8-flash + v2 | gemini-3.8-flash + v4 | gemini-3.5-flash-lite + v4 |
|---|---|---|---|---|---|---|
| real (dev) | 30 | 24 / 3 / 14; TN 10/13; P .89 R .63 F1 .74 | 27 / 6 / 11; TN 12/13; P .82 R .71 F1 .76 | not sent | not sent | not sent |
| val2 (validation) | 15 | 14 / 0 / 6; TN 13/13; F1 .82 | 16 / 0 / 4; TN 13/13; F1 .89 | not sent | not sent | not sent |
| heldout2 (held-out) | 15 | 13 / 1 / 3; TN 8/9; F1 .87 | 11 / 2 / 5; TN 8/9; F1 .76 | not sent | not sent | not sent |
| heldout2 cloud subset | 7 | 6 / 1 / 1; TN 4/5; F1 .86 | 4 / 2 / 3; TN 4/5; F1 .62 | 6 / 0 / 1; TN 5/5; F1 .92 | 5 / 0 / 2; TN 5/5; F1 .83 | 6 / 0 / 1; TN 5/5; F1 .92 |

- No paired bootstrap interval excludes 0 for any comparison. v4 is better on the data it was written against and worse on held-out data (F-36), so v2 stays the default.
- Gemini: 0 false admissions in 21 calls, recall equal to the default on the subset; its misses were our rules rejecting a relationship and a "school chess club" fact (F-33). $0.030–0.057 / user / month at paid prices; free tier trains on content. Optional, off (ADR-17, ADR-18).
- Sensitive leaks: 0 in every run except standalone real + v2 (1: the c20 "Maya" child fact, F-32, now blocked in the replayed system by child-name tombstones; the standalone harness has no earlier conversation to learn the name from).
- Schema validity 100% in all runs. Latency p50: qwen 6.6–9.3 s (laptop), Flash 9.1–12.5 s, Flash-Lite 3.3 s; all off the reply path.
- Gemini budget: 23 / 40 requests, 26,757 / 30,000 input tokens, 4,678 / 8,000 output tokens. Google-side remaining free-tier quota is not exposed by the API.

**Admission rules added:** question / hypothetical / exaggeration text rules (F-34; val2 FP 2→0 and 3→0, no TP lost) and child-name tombstones (F-32).

**Topic deletion (ADR-19):** related memories are proposed and deleted only on the user's yes.

| Split | Method | Recall now | Recall if user says yes | False deletes if yes | Proposals correct | Re-ingest leaks |
|---|---|---|---|---|---|---|
| dev (6 cases) | baseline | 9/13 | 9/13 | 0/12 | – | 0 |
| dev | per-memory LLM + confirm | 9/13 | 12/13 | 0/12 | 3/3 | 0 |
| held-out (4 cases) | baseline | 5/8 | 5/8 | 0/8 | – | 0 |
| held-out | per-memory LLM + confirm | 5/8 | 7/8 | 0/8 | 2/2 | 0 |

Rejected after measuring: embeddings (no separating threshold), tag overlap (2/12 false deletes if confirmed).

**Tests:** 91 pass (85 before; +6 for topic deletion, text rules and child names).

## 13. Simplification (ADR-20, `research/reviews/engineering-audit.md`): before `a7d0ed5`, after this round

All numbers from the cached runs unless marked live. Original eval, expansion, tuning, held-out and synthetic results above are unchanged and kept separate; nothing here was tuned on any of them.

**Original replay eval (real dev set n=30, synthetic former held-out n=17): identical.** Every quality metric and all 105 per-example failure records match the baseline (`python -m eval.score --set both`). Real: P 12/12, R 12/26, F1 0.63, sensitive leaks 0, deleted-fact leaks 0, isolation violations 0, negative violations 0, abstention 5/6, injected precision 8/9. Synthetic: P 5/6, R 5/12, delete P/R 1/1, leaks 0, abstention 11/13. Only the timing columns move (retrieval p95 0.044 → 0.042 ms, real).

**Standalone extraction bench (`eval/extract_bench.py`, cached, offline incl. the two Gemini runs):** heldout2 v2/v4, val2 v4 and both Gemini cloud runs reproduce exactly. Real-set v2 changes in one conversation: c25's side fact "User is staying at their current company" (gold: reject) is no longer stored, because ingest now applies the user's "forget … job search" request with the same code as the live turn and blocks the earlier same-topic message. TP/FP/FN 24/3/14 → 24/2/14. The committed `eval/bench/*.json` files are the pre-ADR-20 runs.

**Topic deletion (`eval/deletion_eval.py`, 10 cases: dev 6 + held-out 4, 21 to delete, 20 to keep):**

| | Before (resolver LLM + check) | After (code + suggestion) |
|---|---|---|
| Deleted immediately | 14/21 | 14/21 |
| False deletions, immediate | 0/20 | 0/20 |
| Proposals correct | 5/5 | 4/4 |
| Deleted if the user confirms every proposal | 19/21 | **18/21** |
| False deletions if the user confirms everything | 0/20 | 0/20 |
| Re-ingest leaks | 0 | 0 |

The one loss is held-out h1 ("episode recording" for "forget about my podcast"): only the resolver named it. Not tuned back, because h1 is held-out.

**Latency.** Normal turns make no model call; forget turns make no model call to decide what is deleted. Measured with `python -m eval.latency` on Apple silicon, Python 3.12, synthetic store, 200 turns each:

| Memories in store | Normal turn p50 / p95 | Forget turn, code only p50 / p95 |
|---|---|---|
| 30 | 0.04 / 0.05 ms | 0.22 / 0.31 ms |
| 300 | 0.07 / 0.07 ms | 1.4 / 1.9 ms |
| 3,000 | 0.23 / 0.24 ms | 17 / 18 ms (linear scan; budget 300 ms) |

Model calls, reported separately (live, local qwen3:4b, cache off, same 10 deletion cases, same laptop):

| | Before | After |
|---|---|---|
| Model calls per forget turn that deletes something | 2 (resolver + suggestion) | 1 (suggestion only, after the delete commits) |
| Forget turn total p50 / p95 | 4.8 s / 5.6 s (resolver alone 2.1 / 2.4 s) | 2.5 s / 3.1 s |
| Model calls on hot path in the replay (real + synthetic) | 9 resolver calls + suggestions | 2 suggestion calls |
| Extraction call (async, off the reply path) p50 / p95, real set | 30.3 / 52.2 s | unchanged (same recorded outputs) |

**Cost per user per month** (assumptions unchanged: 30 conversations and 150 replies a month; measured real-set tokens 885 in / 204 out per extraction; memory block 61 tokens p95 on each reply, priced as reply-model input at $0.15/1M). Extraction cost is unchanged: local qwen3:4b $0.0003 (reply-prompt tokens only, hardware not counted); if the extraction call were bought from an API at the listed prices, $0.0039–0.0061. The resolver call is gone from every forget turn. Forget turns are rare in the data (9 in 47 conversations); at API prices one suggestion call (≈ 300 tokens in, 60 out) costs under $0.0001.

**Storage growth** (`eval/latency.py`): 240–330 bytes per memory including the FTS index; a deleted memory leaves a tombstone of keyed hashes only. The real set stored 12 memories from 30 conversations (0.4 per conversation), so at 30 conversations a month a user adds ≈ 12 memories ≈ 4 KB a month; 10,000 users ≈ 40 MB a month before deletions. Tombstones are never pruned (A7, open).

**Not production-ready.** Unchanged limits: n is small everywhere; gold was written by us; one model run per configuration; production items in ARCHITECTURE §6 are designed, not built. (The in-file HMAC key and the lease-less claim listed here before are fixed in §14.)

## 14. Hardening (ADR-21, ADR-22, ADR-23): crash-safe ingest, external key, deletion off the model

Baseline `7cb6d70` (110 tests). Apple silicon laptop, Python 3.12, file-backed SQLite (`journal_mode=DELETE`, default `synchronous`), local qwen3:4b through Ollama for live numbers. Nothing was tuned on held-out data: the deletion grammar was written against invented phrasings (`tests/test_forget_requests.py`), never against h1–h4 or the replay sets.

**Tests: 163 pass** (110 before; +3 key, +5 crash, +44 deletion requests, +1 topic-delete. No assertion removed or weakened: the six `test_topic_delete` tests were rewritten for the new flow (forget → reply → suggestion asked next turn → yes on the turn after), one `test_review` assertion now calls `parse_request` instead of the removed regex, and `test_processed_flag` uses claim tokens).

**Regression: original replay eval identical.** All per-example failure records and every quality metric equal the baseline on both sets. Extraction (unchanged): real P 12/12, R 12/26 (F1 0.63); synthetic P 5/6, R 5/12. Sensitive leaks 0, deleted-fact leaks 0, isolation violations 0. Topic-deletion eval unchanged: 14/21 deleted at once, 18/21 if the user confirms every suggestion, false deletions 0/20, proposals 4/4, re-ingest leaks 0.

**Deletion recognition (probe of 17 non-requests and 15 requests written for this round; dev data, not independent):**

| | Before (`f71fbad`) | After |
|---|---|---|
| Non-requests treated as deletion requests | 14/17 | 0/17 |
| … of which forget-everything (whole store deleted) | 2 | 0 |
| Clear requests recognised | 14/15 | 15/15 |
| User messages in the real + synthetic conversations (96) recognised as requests | 7 (all genuine) | the same 7 |

Reproduced before the change on a 3-memory store: "never forget that I'm vegetarian" deleted *Is vegetarian*; "my grandma is starting to forget everything" deleted all three; "forget it, let's talk about something else" after "I moved to Leeds" deleted *Lives in Leeds*. After: nothing deleted in each case; the last one blocks the Leeds message from being learned and asks about the saved memory. Found while reviewing the final diff and fixed: "forget all of it" / "yes, delete all of it" (said to a proposal) were forget-everything; they now point back like "forget that" (nothing wiped, the reply asks). "no, forget my podcast instead" in answer to a proposal kept the proposal and dropped the new request; both are now handled. Known misses (not recognised; nothing deleted): "I'd rather you didn't keep my address", "my address — please don't keep it".

**Latency, memory work on the reply path** (`python -m eval.latency`; `memory_ms` = the whole of `handle_user_turn`: pending-proposal check, intent, deletion SQL and its commit, retrieval, formatting; 200 turns each):

| Memories | Normal turn p50 / p95 | Forget turn p50 / p95 (deletes, commits) |
|---|---|---|
| 30 | 0.05 / 0.06 ms | 0.77 / 1.1 ms |
| 300 | 0.08 / 0.09 ms | 2.1 / 2.7 ms |
| 3,000 | 0.24 / 0.26 ms | 18 / 20 ms (linear scan) |
| 10 topic-deletion cases, wall clock | — | 0.89 / 4.0 ms |

No model call on any reply-path turn (asserted by `test_deletion_with_model_offline_is_within_budget`, which also runs with Ollama unreachable). **Same-topic suggestion, off the reply path**, live qwen3:4b, cache off, same 10 cases: 2.66 / 3.25 s p50/p95 (before this round the forget turn waited for it: 2.5 / 3.1 s total).

**Under concurrent ingest writes** (`python -m eval.contention GAP`; another connection commits 6-row transactions with the done mark; 100 normal + 100 forget turns):

| Writer | Normal p95 / max | Forget p95 / max | Forget turns failed |
|---|---|---|---|
| 1 commit/s (gap 1 s) | 1.0 / 2.1 ms | 8.3 / 18 ms | 0 |
| ~17 commits/s (gap 50 ms), 2 runs | 1.1–1.6 / 1.9–2.2 ms | 8.6–13 / 14–18 ms | 0 |
| back-to-back, ~1,240 commits/s | 42 / 464 ms | 5.28 / 5.30 s | **84 / 100** (`database is locked`) |

SQLite has one writer and its busy wait is not fair: a writer that commits back-to-back starves a forget turn until the 5 s busy timeout, and the turn raises. It fails closed (nothing deleted, nothing reported as deleted; retrying works), but it is outside the latency budget. Real ingest commits once per conversation after a multi-second model call, so one host would need hundreds of concurrent workers to approach this. The fix is the production store (ARCHITECTURE §6: Postgres, row locks), not tuning SQLite.

What the 300 ms claim covers: the memory layer's synchronous work above, on one host, with contention as measured. It does not include the reply model's generation, network, or process start, and fsync on macOS is not a full-device flush, so a durable-flush disk would add its commit latency to forget turns.

**Crash recovery** (`tests/test_crash.py`, worker process killed with `os._exit(9)`, lease 0.3 s in the test, 600 s default): killed after claiming, during the model call, and after the first memory row was written (before commit). In all three: zero rows survive; a second worker is refused while the lease lives; after expiry it takes over, makes exactly one model call and stores each memory once; a third run is skipped. A worker whose lease was taken over gets `LostClaim` and commits nothing (one copy total). A write error rolls back all rows and releases the claim; the immediate retry succeeds.

**Key handling** (`tests/test_guarantees.py`, demo run of `cli.py`): the database holds only `key_check`; restart with the same key keeps tombstones blocking re-learning; no key, unreadable file, non-hex, short key, or a different key → the store refuses to open (`memory store not opened: …`), nothing is generated. A legacy database with the key inside opens only with that key, which is then removed from the file. Rotation is not supported (ADR-23).

**Cost and storage:** unchanged from §13 (assumptions: 30 conversations and 150 replies per user per month; local qwen3:4b ≈ $0.0003/user/month in reply-prompt tokens, $0.004–0.006 if extraction were bought from an API; ≈ 4 KB/user/month). Moving the suggestion off the reply path changes when it runs, not how often. New per-conversation storage: one `processed_conversations` row gains a lease timestamp and a 32-char token (~60 bytes).

**Product code:** 1,140 → 1,358 lines (`memory/*.py`, `cli.py`).

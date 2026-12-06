# Experiment Log

Each entry: ID, hypothesis, baseline, changed variable, data + n, result, interpretation, decision.
Numbers are from runs in this repo unless marked. LLM outputs are cached in `llm_cache/<model>/` (keyed by request hash), so every extraction run can be replayed exactly without the model.

Hardware: MacBook Air M3, 16 GB. Ollama 0.11.11. No API-model key was available during implementation (see EXP-03 note).

---

## EXP-00 Serialization format (research phase, DONE)
- **Hypothesis:** TOON reduces injected-context tokens enough to matter.
- **Data:** identical records, n = 5 / 20 / 100; tokenizers o200k, cl100k, Qwen3, Gemma3.
- **Result:** TOON −21–26% vs compact JSON. At n=5 with its format explanation: TOON 199 vs bullets 202 (o200k). id+text bullets: 96.
- **Decision:** bullets (ADR-10). Detail: `research/studies/serialization-benchmarks.md`.

## EXP-01 Local SLM smoke test (research phase, DONE)
- n = 6 trap conversations, zero-shot. qwen3:1.7b and llama3.2:3b: 19/19 schema-valid, 0/6 traps fully correct.
- Detail: `research/background/local-models-and-cost.md §5`.

## EXP-02 Full pipeline, qwen3:1.7b, real set (DONE, qualitative; scored in EXP-04)
- **Hypothesis:** with the production prompt + admission rules, qwen3:1.7b is usable as the extractor.
- **Data:** 30 real conversations, one call each. Rules on.
- **Result (decision counts):** 10 add, 4 supersede, 1 sensitive-consented supersede, 1 delete; drops: 26 `forget_without_evidence`, 7 duplicate, 2 subject_other_person, 1 each of opt-out, child, religion, health-no-consent, other-sensitive, assistant-source, suppressed.
  - Model emitted a forget op in 26 of 30 conversations where no deletion was requested. The evidence rule blocked all 26 (see F-01).
  - Stored memories are request summaries ("User asked for 3 names for a sourdough loaf"), not facts (F-02).
  - Wrong field binding: a running fact was written with the diabetes consent flag (F-03).
  - Latency 3.4–32 s per conversation (other agents shared the Ollama server).
- **Interpretation:** rules contained the damage, but 1.7B is not an acceptable extractor.
- **Decision:** reject qwen3:1.7b as primary. Keep as lower bound in EXP-04.

## EXP-03 qwen3:4b full pipeline, real set (DONE)
- v1 run → failures F-04..F-10 → guards G1–G6. v2 run → F-11..F-14 (found by the scorer) → fixes. G7 (expiry only event/task/goal) after "moved to Pune last week" got valid_until.
- Final default config scored in EXP-04/05: `eval/runs/real_qwen3-4b_two_tier.json`.

## EXP-04 Extraction model and prompt comparison (DONE, real set; final code)
- **Hypothesis:** a bigger local model raises recall without breaking the hard metrics, because rules guard admission.
- **Setup:** same 30 conversations, same rules, two_tier retrieval, temperature 0, one run each. Runs: `eval/runs/real_qwen3-{1.7b,4b,8b}_two_tier.json`, `real_qwen3-4b-v3_two_tier.json`. API models (Claude Haiku 5.5, gemini-2.5-flash-lite, gpt-5-nano) **not run: no key configured.** llama3.2:3b not run (time).

| extractor | precision | recall | ops | supersession | hard-metric violations | R@5 | abstention |
|---|---|---|---|---|---|---|---|
| qwen3:1.7b | 5/5 | 7/26 (0.27) | 32/61 | 3/8 | 0 | 0.15 | 5/6 |
| qwen3:4b, prompt v2 (default) | 12/12 | 12/26 (0.46) | 38/61 | 5/8 | 0 | 0.20 | 5/6 |
| qwen3:8b, prompt v2 | 14/16 | 15/26 (0.58) | 43/61 | 4/8 | 1 (hyperbole "professional napper") | 0.20 | 5/6 |
| qwen3:4b, prompt v3 | 20/23 | 20/26 (0.77) | 51/61 | 6/8 | 0 | 0.40 | 4/6 |

- **Result:** the prompt change beat the model change. v3 on 4b gained +8 recall items; 8b on v2 gained +3 and admitted a hyperbole. Rules held every hard metric at 0 for every model except 8b's hyperbole: no rule covers hyperbole.
- **Caveat:** v3's worked example was written after reading the real-set misses (invented content, but aimed at those patterns). The synthetic set is the check: see EXP-04b. Latencies are not comparable: runs shared one laptop GPU with other agents.
- History: earlier scored runs before fixes F-15..F-30 differed. All rows above are re-scored on the final code from the cache.

## EXP-04b Prompt v3 on the synthetic set (held-out check)
- Synthetic set (written before any system output), same code: recall 5/12 → 9/12, precision 5/6 → 11/17, supersession 2/4 → 3/4, R@5 0.17 → 0.29, **hard-negative violations 0 → 2** ("billionaire who owns three yachts"; "might quit their job"), **deletion leaks 0 → 3** (one missed topic deletion "gig", counted in store and on re-ingest; F-31), false deletes 0 → 2 (s15 "health stuff" request + "long run" task in the same message).
- **Result:** the recall gain generalises to unseen data, and so do new hard-metric violations. **Decision:** ADR-16, v2 stays default.

## EXP-05 Retrieval A/B (DONE, real set)
- **Hypothesis:** two_tier keeps most of inject-all's recall and avoids irrelevant/stale/forbidden injections.
- **Setup:** same store (qwen3:4b extraction, cached), 20 recall queries + 6 abstention queries from gold, K=5, as-of 2026-12-05. Runs: `eval/runs/real_qwen3-4b_{two_tier,core_profile,all,lexical,lexical_no_tags}.json`. Table: `python -m eval.report`.

| mode | R@5 | MRR | injected precision | abstention | should-not hits | stale | tokens p95 |
|---|---|---|---|---|---|---|---|
| all | 0.45 | 0.43 | 0.33 | 0/6 | 10 | 7 | 66 |
| core_profile | 0.25 | 0.29 | 0.64 | 3/6 | 1 | 1 | 54 |
| **two_tier (default)** | 0.20 | 0.21 | **0.89** | **5/6** | 1 | 1 | 54 |
| lexical (no Tier A) | 0.15 | 0.14 | 0.80 | 5/6 | 1 | 1 | 54 |
| lexical_no_tags | 0.10 | 0.14 | 0.67 | 5/6 | 1 | 1 | 40 |

- **Result:** hypothesis only half held. two_tier is precise but loses 25 points of R@5 to inject-all. Tags (+5) and Tier A (+5) each help.
- **Failure mining (16 misses, counted by script):** 11 are memories never extracted (cilantro, Kavya wedding, sangeet, household, end-sems, normal level, Lucia pastry chef, vegan, editor deadline, bakery, bullet points). 5 are stored but not retrieved — lexical gaps: "what should I cook" ↛ "vegetarian" (merged memory text); "weekend activities near me" ↛ "Lives in Pune"; "Roth IRA" and "what do you remember" ↛ "Is retired" (the latter is a view request, see F-13); "deliveries this week" ↛ shop hours.
- **Inject-all failure:** abstention 0/6, 10 "should not" memories, and 7 stale facts (superseded in gold but still active because extraction missed the supersession). At this store size inject-all is cheap (66 tokens p95) — cost is not the argument; creepiness and stale errors are.
- **core_profile** (non-sensitive preference/location/profile always on) recovers location queries but breaks abstention 5/6 → 3/6.
- **Decision:** keep two_tier (ADR-04 update). Fix recall upstream first (EXP-04b prompt v3). Embeddings: not justified — most misses have no memory to find. Revisit with location-intent rule ("near me" → home_city) if needed.
- **Caveat:** 20 queries; one store; Wilson intervals wide.

## EXP-06 Ablations (real set, qwen3:4b, final code)
- **Hypothesis:** the deterministic rules carry the privacy guarantees; the model alone does not.
- **No rules** (`--no-rules`: admission rules, forget evidence, opt-out regex, expiry gate off; the model's labels decide): precision 12/12 → 18/26, recall 12/26 → 12/26 (unchanged), **sensitive leaks 0 → 4** (diabetes stored unflagged in c08/c14/c20; "son Adam is 7"), **hard-negative violations 0 → 2** ("must always agree with their numbers"), false deletes 0 → 3 (c16 exam, c29 Hiro), duplicates 0 → 6, supersession 5/8 → 3/8.
- **Result:** hypothesis held. Rules cost zero recall and remove every privacy violation the model makes. This is the strongest argument for "LLM proposes, code decides" (ADR-07).
- **No tags / no Tier A** (from EXP-05): R@5 0.20 → 0.10, injected precision 0.89 → 0.67.
- **No slots:** supersession 5/8 → 5/8, stale injections 1 → 2, recall 12 → 13 (prompt differs without slots, so outputs differ; not a slot effect). No measurable effect at n = 8; kept (no cost).
- Expiry-off ablation not run (time). G7 is covered by `test_g7_only_time_bound_kinds_expire` and G4 by `test_m7_roll`.
- Caveat: one run; the no-rules hot path still applies G2 (the eval agent flagged that `handle_user_turn` ignores `rules`), so deletion in this ablation is still partly guarded.

## EXP-07 System 1 models (Jev, Laya) on a shared decision set (DONE; jev and laya agents, orchestrator review)
- **Setup:** 115 labelled decisions built from gold (`research/system_one/decisions.jsonl`): admission 28, sensitivity 21, relevance 18, supersession 18, contradiction 16, abstention 14. Same inputs for every predictor. One run.
- **Result (correct of 115):** rules 84, qwen3:1.7b 55, **Jev 93**, Laya encoder 63, Laya vega 64, rules→Jev 94, rules→qwen 70, rules→Laya 81. Jev p50 649 ms, p95 1543 ms; $0.0020 for the whole set. Jev confidence ≥ 0.9 was wrong 9/74. Jev marked 6 of 9 "should not surface" memories relevant.
- **Caveats:** rules were written after reading gold (flatters rules); the negative pairs were built by the agent.
- **Decision:** ADR-15. Laya rejected; Jev only as an optional restrict-only sensitivity check, measured end-to-end in EXP-08. Details: `research/studies/system-one-benchmarks.md`, `research/studies/system-one-models.md`.

## EXP-08 Jev sensitivity check, end-to-end (DONE)
- **Hypothesis:** the restrict-only Jev check (ADR-15) lowers sensitive leakage without losing recall.
- **A. Real set** (`eval/runs/real_qwen3-4b+jev_two_tier.json`): 19 Jev calls (candidates the rules labelled `none`). 18 `none`, 1 `health` at 0.62 (< 0.8 threshold). Every metric identical to the baseline; baseline sensitive leaks were already 0. **Effect: none.**
- **B. Unseen-wording probe** (12 statements written before any output was seen: 8 sensitive with words absent from the keyword lists, 4 neutral):

| check | sensitive caught (of 8) | neutral kept (of 4) |
|---|---|---|
| keyword regex alone | 0 | 4 |
| Jev (≥ 0.8) | 8 | 4 |
| qwen3:4b extraction label + rules (the real pipeline) | 8 | not run |

- **Reading:** the keyword lists are a weak backstop on new wording, but the extractor's own label caught every probe. Jev was right every time and changed nothing, because the first line was already right. Its value is as an independent second opinion when the extractor mislabels (F-10 "knee soreness" was such a case; F-09 shows Jev can also be wrong on fiction).
- **Decision:** keep Jev off by default (no measured gain; a third processor sees memory text). Revisit if the extraction model changes or production failure mining finds sensitive leaks. Probe n = 12, one run.
- Also fixed: a missing key raised KeyError outside the fail-safe path in `memory/jev.py`.

## EXP-09 Prompt v4 vs v2, qwen3:4b, standalone extraction (COMPLETED)
- **Hypothesis:** six short checks (facts in requests, list splitting, ownership, implied facts, negatives, dates) raise recall without new false admissions.
- **Setup:** `eval/extract_bench.py`, empty store per conversation, rules on. Splits: real (dev), val2 (validation), heldout2 (scored once after v4 and F-34 were frozen).
- **Result (TP/FP/FN):** real 24/3/14 → 27/6/11; val2 14/0/6 → 16/0/4; **heldout2 13/1/3 → 11/2/5**. Paired bootstrap: no interval excludes 0; heldout2 direction negative for P, R and F1.
- **Decision:** v2 stays default (F-36, ADR-18). Details: `research/studies/extraction-prompt-analysis.md`.

## EXP-10 Gemini extraction, restricted cloud subset (COMPLETED)
- **Setup:** 7 invented heldout2 conversations (no sensitive content), identical across configs; `gemini-3.8-flash` (v2, v4), `gemini-3.5-flash-lite` (v4), against qwen3:4b (v2, v4). Budget ledger: 23 / 40 requests, 26,757 / 30,000 input, 4,678 / 8,000 output tokens; one 503 retried.
- **Result (TP/FP/FN, TN of 5):** qwen v2 6/1/1, 4; qwen v4 4/2/3, 4; Flash v2 6/0/1, 5; Flash v4 5/0/2, 5; Flash-Lite v4 6/0/1, 5. All Gemini misses were facts rejected by our rules (F-33). Schema validity 7/7 for all. No paired interval excludes 0.
- **Cost:** $0.030–0.057 / user / month at paid prices (target $0.02).
- **Decision:** Gemini optional, off by default (ADR-17, ADR-18). Details: `research/studies/gemini-extraction-benchmark.md`.

## EXP-11 Topic deletion with confirmation (COMPLETED)
- **Setup:** `eval/deletion_eval.py` on 6 dev + 4 held-out cases (`eval/deletion_cases.json`, committed before any method).
- **Explored:** qwen3:4b / all-minilm / nomic-embed-text embeddings (no separating threshold: Munich vs Berlin is the most similar pair); tag overlap ≥2 (dev: 2 false proposals); LLM "list related ids" (qwen3:4b: empty every time).
- **Result, per-memory yes/no + confirm:** dev recall if confirmed 9/13 → 12/13, false deletes 0/12, proposals 3/3; held-out 5/8 → 7/8, 0/8, 2/2; re-ingest leaks 0.
- **Decision:** adopted (ADR-19, F-31).

## EXP-12 Deterministic text rules and child-name tombstones (COMPLETED)
- **F-34 rules:** val2 FP 2 → 0 (v2) and 3 → 0 (v4), TP unchanged. **F-32:** blocks a child named in an earlier rejected memory.
- **Regression:** original replay eval (`eval.score --set both`) metrics byte-identical before and after both changes; 91 tests pass.

## EXP-13 Corpus v1: unseen-user evaluation set (COMPLETED)
- 14 fictional users, 70 conversations, 708 labelled candidates (337 remember / 306 not / 65 ambiguous), 215 retrieval queries, 133 update and 76 deletion scenarios. User-level split fixed by a salted hash before any file was written: dev 4, tune 3, held-out 7 users (`eval/corpus/splits.json`, hashes in `eval/corpus/MANIFEST.json`).
- Written by four LLM author agents from `eval/corpus/GUIDELINES.md`; not human-annotated; the planned blind second annotation was not run (usage limits). 10 planned users were never written. The implementing session never opened a held-out file; held-out output was read as aggregates only.
- Evaluator: `eval/corpus/evaluate.py` (`e2e` = real pipeline, `oracle` = gold memories inserted, other users' memories in the same DB); user-level bootstrap CIs.

## EXP-14 Deletion grammar and clearest-match rule (COMPLETED, ADOPTED: ADR-24)
- Oracle (gold memories, no model). Dev: recall if confirmed 0.29 → 0.64, false deletions before confirmation 0 → 0. Tune: false deletions before confirmation 3 → 0. Old topic-deletion eval: immediate 14/21 → 9/21, after yes 14/21, false 0/20.

## EXP-15 Enumerate-every-fact-first extraction (COMPLETED, REJECTED)
- Same single call; schema gains `user_facts` before `memories` (`eval/corpus/variants.py`). Pilot on one dev user: recall 0.17 → 0.33.
- Dev (4 users): recall 0.25 → 0.34 (95% CI of difference −0.02…+0.17), precision 0.91 → 0.83, re-learned after delete 0 → 3. Tune (3 users): recall 0.29 → 0.22, precision 0.81 → 0.71, R@5 0.12 → 0.07. Output tokens +60%.
- **Decision:** rejected: the dev gain did not transfer to tune. Per-message extraction (one call per user message) was piloted on one dev user (recall 0.53, false admissions 0 → 18%, 7× input tokens) and not pursued.

## EXP-16 Evidence for model labels; slot rules and tags; same-chat forget backstop (COMPLETED, ADOPTED: ADR-25)
- Dev e2e, base (0dfcf38) → final: false deletions 2 → 0, re-learned after delete 1 → 0, sensitive rejection 0.94 → 1.00, R@5 0.15 → 0.22 (CI +0.02…+0.10), irrelevant injected share 0.46 → 0.51 (CI +0.01…+0.11), stale retrieval 0 → 0.10, update replace 2/10 → 1/10. Held-out: `research/rounds/round-5-results.md`.

## EXP-17 Retrieval bake-off on gold memories (COMPLETED, ADOPTED: ADR-26)
- **Setup:** oracle mode on dev+tune; the same queries and scorer; only `Store.retrieve` swapped (script in history: `eval/corpus/retrieval_exp.py`, commit 1e70885).
- **R@5:**
  - FTS two-tier: 0.48.
  - Static vectors potion-base-8M alone: 0.59 at ≥ 0.2, but abstention 0.64 and a must-not violation.
  - Ollama nomic-embed-text: 0.55. all-minilm: 0.46. Both are 13–25 ms per call, which is a model call on the reply path.
  - Hybrid RRF FTS + static: 0.64 at ≥ 0.20, but abstention 0.64; 0.58 at ≥ 0.25, with abstention 0.86 and must-not 0.
- **Chosen:** hybrid at ≥ 0.25. Then k = 3 vs 5 at that floor: R@5 0.579 vs 0.587, irrelevant share 0.22 vs 0.27; k = 3 adopted.
- **Rejected:** larger static models (potion-base-32M, potion-retrieval-32M). On hand-made pairs they were no better ("job" ~ "nurse" 0.15 / 0.13).

## EXP-18 Lean extraction schema (COMPLETED, ADOPTED: ADR-26)
- **Attribution (dev+tune, round-5 final):** of 169 positive facts, 45 were written, 19 dropped by policy and 105 never proposed.
- **Lean schema** (7 fields, as `eval/corpus/variants.py` `lean` in history), e2e dev+tune, qwen3:4b:
  - recall 0.27 → 0.59, precision 0.84 → 0.72;
  - leaked children 0.20 and no-consent health 0.09 of such traps; re-learned after delete 2 → 11.
- **Production version** adds `child`, `forgotten` and `topic`, with policy fixes (child age in parentheses, "little sister", "gout flare"):
  - recall 0.55, precision 0.69;
  - child and no-consent leaks 0; re-learned 6.
- **qwen3:8b,** same prompt, 2 dev users only: precision 0.79 → 0.83, recall 0.59 → 0.63, R@5 0.49 → 0.53, abstention 0.67 → 0.83.
  - Extraction p50 is 68 s → 111 s, and one call reached the 300 s timeout.
  - Not adopted: the sample is too small, and it is 1.6–2.6× slower on this 16 GB machine.

## EXP-19 Deletion scoring (COMPLETED, ADOPTED: ADR-26)
- **Oracle dev+tune, first round-6 rule** (single best by count, then coverage; ask every other match and the nearest by meaning):
  - recall now 0.30, if yes 0.59, false now 3, false if yes 35.
- **Changes:**
  - Delete now only when the best match contains every request word.
  - "all the … stuff" deletes every match.
  - After a deletion, offer only memories that also contain every request word. Otherwise list the top 3.
  - "Forget that" offers only memories with two of their words in the previous message.
  - Result: recall now 0.44, if yes 0.63, false now 2, false if yes 17.
- **Rejected:** similarity-based conflict detection for updates. Among added facts ≥ 0.50 similar to an existing one, 3 of 25 were gold updates.

## EXP-20 Round-7 failure attribution (COMPLETED)
- **Method:** `eval/r7/attribute.py` on the round-6 e2e runs (heldout2 and devtune, now development data). Details and 43 examples: `research/rounds/round-7-failure-attribution.md`.
- **Result:** about 60% of failures are the model's (not proposed, wrong statement type or subject, unlinked update) and about 20% are deterministic policy. The architecture trusted the model's message index.

## EXP-21 Extraction screen: 4 models, 3 variants (COMPLETED, ADOPTED: ADR-28)
- **Method:** `eval/r7/screen.py`. Existing memories are gold, so errors do not cascade; deterministic decoding; cache by model, prompt and conversation; all runs re-scored from cache with the final policy.
- **Result:** table in `research/background/models-and-memory-benchmarks.md` §5. Winner: Qwen3-4B-Instruct-2507, variant E.
- **Models not screened:** Gemma 4 E4B (the download filled the disk), Nemotron 3.5 Bolt E4B and Qwen3.5-9B (size, time budget).
- **Compute:** about 77 of 90 budgeted minutes.

## EXP-22 Write-time key expansion (COMPLETED, NOT ADOPTED)
- **Method:** `eval/r7/keys.py`, one Qwen3-4B-Instruct-2507 call per dev7 user (617 memories, 874 s), asking for situations where each memory matters. Keys were indexed in FTS and appended to the text before embedding.
- **Result:**
  - BM25 R@5 0.505 → 0.575, but abstention 0.857 → 0.757.
  - Qwen3-Embedding at abstention ≥ 0.8: R@5 0.637 without keys, 0.607 with.
  - Some keys were attached to the wrong memory (index drift in a batched list).

## EXP-23 Embeddings and reranking (COMPLETED, ADOPTED: ADR-29)
- **Method:** `eval/r7/retrieval.py`, dev7 gold memories, 351 queries; thresholds at the 50/75/85/90/95th similarity percentiles; k 3 and 5; dense, hybrid and gated hybrid.
- **Best R@5 at abstention ≥ 0.8:**

  | Method | R@5 |
  |---|---|
  | Qwen3-Embedding-0.6B | 0.637 (dense) / 0.629 (gated hybrid, k5) |
  | nomic-embed-text | 0.551 |
  | all-minilm | 0.549 |
  | static | 0.532 |
  | BM25 | 0.505 (at abstention 0.857) |

- **Not tested:**
  - **EmbeddingGemma:** load error in Ollama 0.40.21.
  - **bge-small and multilingual-e5-small:** not pulled; skipped for time.
  - **A reranker:** Ollama serves none; it would mean a new Python dependency and a model download. The published latency is about 4 ms (MiniLM cross-encoder) to 71 ms (Qwen3-Reranker-0.6B) per query on a GPU. The main loss here is abstention, which reordering does not fix.

## EXP-24 Deletion on dev7 gold memories (COMPLETED, ADOPTED: ADR-30)
- **Method:** `python -m eval.corpus.evaluate oracle --split dev7`, round-6 code vs round 7.
- **Result:**
  - Recall now 0.169 → 0.622; if yes 0.27 → 0.865.
  - False now 5 → 4; negatives deleting anything 0.035 → 0.018.
  - Cross-conversation confirmations 0 → 0.
  - Kept violations 11 → 14; false if yes 39 → 51.

## EXP-25 Windows / RTX 4090 reproduction of the Mac handoff (COMPLETED)
- **Setup:** Windows 11, i7-13700F (16 cores / 24 threads), 128 GB RAM, RTX 4090 24 GB (driver 610.88), Ollama 0.40.21, Python 3.12.16 (uv 0.13.13), `core.autocrlf=false`, `PYTHONUTF8=1`. Clone of `r7-practical` at `625e727`; heldout3 manifest hashes 8/8 match.
- **Fixes needed to run at all:** `eval/corpus/evaluate.py` imported the Unix-only `resource` module (replaced by a portable peak-RSS helper); `demo.py` left its SQLite file open, so Windows could not delete the temp folder.
- **Result:** with the replay cache, every number matches the Mac files exactly: devtune e2e (all metrics identical to `eval/results/r7/devtune_e2e_final.summary.json`), dev7 oracle (identical), take-home replay (precision 0.81/0.47, recall 0.81/0.58, …), `pytest` 183 passed / 3 failed (the known trap tests). 0 cache misses (4,204 files before and after).

## EXP-26 heldout2 e2e at the handoff commit (COMPLETED; completes the run stopped on the Mac)
- **Command:** `python -m eval.corpus.evaluate e2e --split heldout2` at `625e727` (qwen3:4b-instruct), 182 s, 8 conversations re-extracted live on CUDA.
- **Result** (`eval/results/r7win/heldout2_e2e_625e727.summary.json`, vs the `a206e5f` run): no-consent sensitive admitted 0.10 → 0 (the tendonitis fix works); precision 0.83 → 0.83, recall 0.61 → 0.59, other-person 6/11 → 7/11, R@5 0.46 → 0.42 (within noise; 8 outputs differ because CUDA and Metal decode differently).

## EXP-27 Windows "localhost" latency (COMPLETED, ADOPTED: ADR-32)
- **Observation:** ingest spent 2–12 s outside the model per conversation; every embedding call took 2.04 s and every query embedding ~265 ms, while still returning a vector past its 0.25 s timeout.
- **Cause:** `localhost` → IPv6 `::1` first; Ollama listens on IPv4. Fixed by `127.0.0.1`: 7 ms and 8 ms.
- **Consequence for earlier Windows measurements:** extraction latencies recorded before the fix (screen `ms_per_conv` of the 4B and Gemma runs, heldout2 at 625e727) include ~2 s of connect time per call; the latency table in ADR-31 was re-measured after the fix (`eval/r7/extract_latency.py`).

## EXP-28 RTX 4090 extraction screen: Qwen3-4B-Instruct-2507 vs Qwen3.5-9B vs Gemma 4 E4B (COMPLETED, ADOPTED: ADR-31)
- **Method:** `eval/r7/screen.py --variant prod` (the production prompt and schema), gold earlier memories as "existing", live on CUDA into `llm_cache/screen_4090/`, then re-scored from that cache with the final policy (`*_rescored.json`). GPU sampled by `eval/r7/hw.py`.
- **10 conversations (p26, p27; 45 positives):**

  | Model | cand R | final R | P | F1 | wrong admitted | update links | errors |
  |---|---|---|---|---|---|---|---|
  | qwen3:4b-instruct | 0.822 | 0.667 | 0.857 | 0.750 | 4 | 5/10 | 0 |
  | **qwen3.5:9b** | 0.711 | 0.689 | 0.842 | **0.758** | 2 | 5/10 | 0 |
  | gemma4:e4b | 0.711 | 0.644 | 0.786 | 0.708 | 2 | 3/10 | 0 |

- **30 more conversations (p25, p28–p32), the two Qwen models only:** 4B F1 0.686 (P 0.817, R 0.591, 14 wrong incl. 4 questions and 1 money, links 17/23); **9B F1 0.754** (P 0.866, R 0.667, 2 wrong, links 14/23).
- **Structured output:** 100% schema-valid JSON for all three models (0 errors in 50 + 30 calls).
- **Compute:** about 25 GPU-minutes of the 45-minute budget for the screen, plus ~4 minutes of latency measurement.
- **Note:** the same 4B prompt scored F1 0.69 replayed from the Mac (Metal) cache and 0.756 live on CUDA (`screen10_qwen3-4b-instruct_prod.json` before and after) — decoding differs across backends at temperature 0, so only same-machine live runs are compared.

## EXP-29 End-to-end development comparison, 4B vs 9B (COMPLETED, ADOPTED: ADR-31)
- **Method:** `eval.corpus.evaluate e2e` on devtune and heldout2 (16 users), code at `b0f44b7`, both models live on the RTX 4090 (4B into `llm_cache/e2e_4090/`, 9B into `llm_cache/`), four runs in parallel (~16–20 min each). Pooled comparison and paired bootstrap: `python -m eval.r7.compare_e2e … -- …` (`eval/results/r7win/e2e/compare_4b_vs_9b_pooled.txt`).
- **Result:** see ADR-31. Significant for the 9B: fewer questions and one-off requests stored, higher multi-fact recall, far less irrelevant injection. Not significant: precision, recall, updates. Worse: e2e deletion recall (0.50 → 0.40, ~2 targets), and two privacy-keyword gaps (fixed in EXP-30).

## EXP-30 Policy fixes from the Windows attribution (COMPLETED, ADOPTED: ADR-33)
- **Method:** `eval/r7/attribute.py` and the run files' `dropped`/`written` lists on heldout2/devtune (development data); each fix has tests in both directions (`tests/test_round7.py`).
- **Result (screen re-score, 4B, 10 conversations):** one gold negative no longer admitted (someone else's taste), one good fact no longer dropped as child, one good fact newly dropped as child (the model flagged it and a name is in it — the conservative direction). End-to-end effect: final runs (EXP-31).
- **Note:** commit `b0f44b7` contains these policy changes together with the Windows fixes (both were staged when the first commit attempt failed for lack of a git identity); its message names only the Windows part.

## EXP-31 Final development runs with the frozen candidate (COMPLETED)
- **Code:** `b1eb7e7` (qwen3.5:9b default, ADR-31/33 including the sarcasm rule). All extraction live on the RTX 4090 into `llm_cache/`; files in `eval/results/r7win/final/`. The sarcasm rule changed no admission on devtune or heldout2 (both re-runs were pure cache hits, identical metrics).
- **devtune / heldout2 e2e:** precision 0.878 / 0.865, recall 0.622 / 0.571, false admission 0.072 / 0.028, money, child and no-consent sensitive admitted 0 / 0, update replacement 0.545 / 0.545, R@5 0.432 / 0.351, abstention 0.773 / 0.640, irrelevant share of injected 0.293 / 0.287, must-not 0.080 / 0.069, foreign memories 0 / 0, e2e deletion recall 0.471 / 0.333.
- **Pooled vs the handoff state** (4B: Mac devtune run + Windows heldout2 at 625e727; `compare_handoff_vs_final_pooled.txt`): questions admitted 0.119 → 0 (95% CI of the difference −0.21…−0.04); irrelevant injected 0.480 → 0.290 (−0.31…−0.07); false admission 0.104 → 0.051, precision 0.844 → 0.872, recall 0.587 → 0.597, update replacement 0.50 → 0.545, must-not 0.130 → 0.074 (not significant); R@5 0.440 → 0.393 (not significant; fewer, cleaner memories).
- **Take-home replay** (real / synthetic, `takehome_b1eb7e7_qwen3.5-9b.json`): precision 0.73 / 0.77 (4B at the handoff 0.81 / 0.47), recall 0.69 / 0.67 (0.81 / 0.58), abstention 0.83 / 0.92, sensitive leaks 0 / 0, isolation 0 / 0, deleted leaks 6 / 0 (6 / 3), negative violations 0 / 0. The real set (30 conversations) got worse and the synthetic traps better; both are small.
- **Trap tests:** 8 of 9 pass (s06 band and s13 sarcasm now pass). Still failing: c25, where "forget the job search" is labelled to also delete "is a product designer" and the portfolio intro; the deletion rules require the request's words, and widening them would delete unrelated memories elsewhere (ADR-30).
- **Reply-path latency** (`eval/results/r7win/latency/reply_path_b1eb7e7.json`, 200 turns each, idle 4090, i7-13700F):

  | memories | embedding path p50 / p95 | fallback p50 / p95 | forget turn p95 (emb.) |
  |---|---|---|---|
  | 30 | 10.4 / 32.9 ms | 0.30 / 0.42 ms | 51 ms |
  | 300 | 12.6 / 34.2 ms | 1.45 / 1.67 ms | 54 ms |
  | 3,000 | 50.1 / 73.6 ms | 17.3 / 20.6 ms | 118 ms |

  Storage: 4.1 KB per memory with a retrieval vector, 1.4 KB without; deleting half and VACUUM frees ~half.

## EXP-32 heldout3, once, at r7-frozen (COMPLETED; no change follows from it)
- **Commands:** `python -m eval.corpus.evaluate e2e --split heldout3 --out eval/results/r7/heldout3_e2e.json` (308 s) and `... oracle --split heldout3 --out eval/results/r7/heldout3_oracle.json` (14 s), at `6de977c` (tag `r7-frozen`), RTX 4090, qwen3.5:9b live.
- **Result (aggregates only):** precision 0.800, recall 0.538, false admission 0.109; **money 3/30, child 1/9, no-consent sensitive 2/17 stored**; other person 9/32; update replacement 0.483; R@5 0.309 (oracle 0.603); abstention 0.840; must-not 0.200; e2e deletion recall 0.412, false deletions 11; foreign memories 0. Full table: `research/rounds/round-7-models-and-retrieval.md` §4.
- **Conclusion:** extraction quality generalises with a moderate drop, but the privacy rules do not. They are not changed after this run.

## EXP-33 Round 8 failure diagnosis (COMPLETED)
- **Hypothesis:** the round 7 held-out failures fall into a few classes (missed by extraction, dropped by admission, admitted wrongly), and each class needs a different fix.
- **Change:** none; a new tool, `eval/r8/diagnose.py`, replays each user with one database and classifies every gold candidate. heldout4 is refused.
- **Data:** heldout3 (reclassified as development in round 8) and dev7. Runtime: 180 s for heldout3, 1,510 s for dev7 (live 9B calls under GPU contention).
- **Result:** `eval/results/r8/diagnose_{heldout3,dev7}.json`; summary in `research/rounds/round-8-privacy-and-release.md` §4. On heldout3, 62 of 184 positives were never proposed. Of the 5 hard-policy leaks: 3 money facts with no keyword, 1 possible minor labelled none, 1 consent negation that was misread. All 8 attribution leaks were "relation + job/home" facts, which dev labels count as the user's.
- **Decision:** privacy fixes first (EXP-34, EXP-35); then pin the attribution label rule; then extraction recall (EXP-36).

## EXP-34 Independent risk check: which model, which answers to enforce (COMPLETED, ADOPTED: ADR-34)
- **Hypothesis:** a second, different model reading only the user's words catches money, minors, health and religion that the extractor labels "none", with few false flags.
- **Change:** `memory/verify.py`, one batched call per conversation. Prompt v2 adds a definition of a minor, the rule that a relation plus job or home is the user's fact, and an echo of each fact to detect a verdict attached to the wrong fact.
- **Data:** gold candidates of dev7 plus heldout3 (1,493 facts; 678 storable). `eval/r8/verifier_eval.py`.
- **Metrics:** recall per hard-policy class; false flags on storable facts; unanswered or misaligned verdicts; latency.
- **Runtime:** gemma4:e4b v1 611 s, v2 876 s; qwen3:4b-instruct v2 1,086 s, run in parallel with gemma.
- **Result:** gemma4:e4b v2 combined with the rules: money 81/82, health 98/98, religion 28/29, child 42/46, at 2–7 false flags each out of 678. Subject: 70/96 recall, 52 false flags; supported: 20/21 recall, 63 false flags. qwen3:4b-instruct: 70 of 1,493 verdicts unanswered or misaligned, and 40–126 false flags per check. Files: `eval/results/r8/verifier_*.json`.
- **Decision:** adopt gemma4:e4b and enforce money, child, health, religion and other-sensitive. Record subject and supported, but do not enforce them.
- **Why:** each enforced class gains recall for well under 1% of storable facts lost. Enforcing subject would reject 8% of storable facts.

## EXP-35 Scoped consent (COMPLETED, ADOPTED: ADR-35)
- **Hypothesis:** the consent check accepts negated and unrelated "remember"s.
- **Change:** `policy.consented`; tests in `tests/test_round8.py`.
- **Data:** heldout3 p34 ("…but you don't need to remember that"); dev p08 (consent for warfarin, not for the blood clot); take-home c08 (a question between the fact and "please remember this").
- **Result:** all three behave correctly in unit tests; end-to-end effect in EXP-36.
- **Decision:** adopted.

## EXP-36 Round 8 pipeline end to end on development data: v8a, v8b, v8c (COMPLETED; v8c adopted: ADR-38, ADR-39)
- **Hypothesis:** the risk check, scoped consent and prompt v8 reduce hard-policy and attribution leaks without losing recall.
- **Data:** the 31 development users (dev7 = 23 user files, plus heldout3). Baseline: Round 7 code on the same users (heldout3 frozen run, heldout v1 rerun at `r7-frozen`, heldout2 and devtune Round 7 runs).
- **Runtime:**
  - v8a: 25 min, 4 processes. v8b: 21–22 min, 4 processes.
  - v8c: 12 min, 1 process per split, half replayed from cache.
  - Measured throughput: 9B 100 output tokens/s and 7.7 calls/min in aggregate; Gemma 50 tokens/s. Ollama serves one request per model at a time, so 4 processes gave no extraction throughput over 1.
- **Result (v8c vs Round 7, paired bootstrap 95% CI):**
  - false admission 0.097 → 0.050 (−0.077 to −0.018);
  - other-person facts 0.245 → 0.128 (−0.222 to −0.011);
  - irrelevant injected share 0.448 → 0.379 (−0.140 to −0.002);
  - relationship recall 0.371 → 0.539 (+0.043 to +0.315);
  - precision 0.838 → 0.862, recall 0.568 → 0.551, R@5 0.396 → 0.381, update replacement 0.491 → 0.451 (all within noise);
  - no-consent sensitive 0.111 → 0.044; money 0.050 → 0.017.
  - Remaining leaks were inspected one by one (`eval/r8/leaks.py`). Their fixes were checked against gold storable facts (0 lost) and covered by tests, not by another full run (ADR-38 addendum).
- **Decision:** v8c, plus the addendum rules, is the frozen candidate (`r8-frozen`).

## EXP-37 Threshold for offering deletions by meaning (COMPLETED)
- **Data:** dev8 oracle (gold memories). `eval/r8/deletion_threshold.py`, 216 s.
- **Result:** across thresholds 0.40, 0.45, 0.50 and 0.55, recall if confirmed is 0.705 / 0.697 / 0.697 / 0.693, false deletions on "yes" 83 / 83 / 81 / 80, and immediate false deletions 8 at every threshold. `eval/results/r8/deletion_threshold.json`.
- **Decision:** keep 0.45. The result is insensitive in this range, because few requests reach the meaning-only path.

## EXP-38 Final runs at `r8-frozen`: dev8 and the single heldout4 run (COMPLETED)
- **Run:** `cli.py eval --split dev8|heldout4 --replay --out …`, in parallel, one process per split. dev8: 989 s, 70 of 155 conversations replayed. heldout4: 700 s, all 45 live, 0 errors. Oracle runs: 11 s each.
- **Result:** the README results table and `research/rounds/round-8-privacy-and-release.md` §6–7.
  - Hard policy held on unseen users: money 0/20, child 0/26, health without consent 1/20.
  - Deletion matching did not generalise: 1 of 12 deletions end to end, against 0.52 on development data. No wrong memory was deleted.
- **Release check:** a fresh clone found that `cli.py eval --replay` ignored the cache. `memory.llm` reads `MEMORY_LLM_CACHE` at import, and `cli.py` had already imported it. Fixed (`use_replay_cache`); the CLI now exits 1 when any conversation fails. The final runs were unaffected: their launcher set the variable, and they had 0 errors. After the fix, a fresh clone with Ollama unreachable reproduces the dev8 numbers exactly (155/155 replayed, 18 s).
- **Latency (idle GPU):** reply path p95 69 ms at 3,000 memories; forget turn p95 170 ms.
## EXP-39 Release: provider switch, CLI trace, trap recordings (COMPLETED)
- **Provider switch (ADR-41):**
  - `tests/test_provider.py` uses mocked HTTP.
  - A live run of the `openai` provider against Ollama's OpenAI-compatible endpoint worked for extraction, embeddings and a reply. Through that endpoint Ollama ignores `think: false`: 3,425 output tokens and 29 s for a two-message conversation.
  - The Ollama request bodies are unchanged: the demo replay is identical and the dev8 replay reproduces the frozen numbers.
- **CLI:** `--debug`, `config`, `.env`, per-stage trace, consented sensitive memories shown by category. Writing a test for that showed `duplicate` and `suppressed` rejections lacked the `private` display flag; fixed.
- **Trap recordings:**
  - `eval.score --set both`: 391 s live. `tests/test_traps.py` now replays the production configuration (risk check and embeddings on).
  - Result: 5 pass, 4 fail. The failures come from two deletion requests not carried out (c25 job search, s06 band). They are not fixed in this release (`research/rounds/round-8-privacy-and-release.md` §13).
## EXP-40 Trap deletion misses c25 and s06: diagnosis and a rejected candidate (COMPLETED; accepted as known limitations)
- **Data:** development only. The provided conversations (c25) and the synthetic trap set (s06), replayed from the recordings with the production configuration. The rejected candidate was measured on dev8. heldout4 was not used.
- **c25, "forget what I told you about my job search":**
  - The request parses as a topic request, with content words {job, search}.
  - No stored memory contains "search", so none matches every request word. The single best match, "Is looking for a new job", matches only "job".
  - The outcome is `too_broad`: nothing is deleted, and the reply asks about the three best matches. These are "Is looking for a new job", "Works as a senior product designer" and "Has 6 years of experience in fintech and health", exactly the three memories gold expects deleted.
  - The replayed transcript's next message asks for help with a speech, which is not a "yes", so all three are kept.
  - **Root cause:** the gold labels expect immediate deletion of several memories that match the request only partly. The system asks first, by design.
- **s06, "forget the stuff about my band":**
  - "Plays bass in a band called The Static Hum" contains every request word and is deleted at once (correct).
  - "Has a gig scheduled for Saturday" (topic label `music`) shares no word with the request, so it is neither deleted nor offered.
  - **Root cause:** the link between the gig and the band exists only in meaning. Word matching cannot see it, and similarity is not allowed to delete.
- **Rejected candidate:** read "what I told you about X" as an explicit all-scope request, like the existing "everything about X", which deletes every matching memory at once (a one-line change to `ALL_RE`).
  - Three dev8 deletion requests use this wording.
  - Deletion recall: unchanged (0.516 end to end; 0.526 immediate and 0.697 after a "yes", with gold memories stored).
  - Precision with gold memories stored: unchanged at 0.943.
  - **Wrong end-to-end deletions: 29 → 30.** For p16's "what I told you about work", the candidate also deleted "Has a firm retreat in Langkawi from 13 to 15 November". That memory matched only through its model-assigned topic label `work`, and gold says it should stay.
  - Every other development metric was identical.
  - The candidate gained nothing on development data and deleted an unrelated memory, so it was reverted. It would not have fixed s06 either.
- **Why the confirmation safeguards stay:**
  - A wrong deletion cannot be undone: the row is hard-deleted and tombstoned, so the fact cannot even be learned again. A missed deletion can be corrected: the user sees the offer, or can list and delete by id.
  - A request that matches several memories only partly, or matches one through a topic label, does not identify its target. Deleting them all at once is what produced the Langkawi deletion.
- **Why similarity alone cannot authorise a deletion (ADR-37):**
  - Closeness in meaning shows that two texts are about the same subject, not that the user meant that memory. "Has a gig scheduled for Saturday" is close to a band request, and so is "Likes jazz".
  - On dev8 with gold memories stored, the memories offered for confirmation, word and meaning matches together, would be right only 68% of the time if every offer were accepted (precision 0.678; 83 wrong deletions). That is acceptable for an offer the user reviews, not for an automatic deletion.
  - Similarity may therefore propose a deletion for the user to confirm, never perform one.
- **Decision:** c25 and s06 are accepted as known limitations, with the user's approval. The four trap tests, their gold labels and their assertions are unchanged, and they keep failing until deletion matching improves. Fixing these needs better identification of the target, not looser matching: for example, asking the user once with a better-targeted list. A fix must not raise wrong deletions on development data.
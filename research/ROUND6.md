# Round 6: simplify, then measure on users nobody tuned on

**Short version:** the rewrite has fewer modules and one path per operation, and it is clearly better at what it was weakest at.
- Recall: 0.25 → 0.54.
- End-to-end R@5: 0.11 → 0.31.

It is clearly worse at:
- extraction precision;
- abstention;
- keeping other people's facts out;
- deleting without a confirmation: more "forget" requests end in a question, and an unanswered question leaves the fact stored.

Two money facts were stored on the fresh held-out set, which breaks a hard constraint, and 4 of the take-home trap tests now fail. Most minimum targets are not met. The numbers below are from one frozen run per system on a fresh held-out set and are reported as measured.

## Evaluation set and protocol

| | |
|---|---|
| Held-out set | `heldout2`: users p25–p32. 8 users, 40 conversations, 177 facts to remember, 145 facts not to remember, 120 retrieval queries (93 with a relevant memory), 12 update-replace scenarios, 33 deletion targets. |
| Who wrote it | Four LLM author agents, two users each, from `eval/corpus/GUIDELINES.md`. They had no access to `memory/`, results or prompts. **Not human-labelled**: this is an independent *model-written* set, not independent ground truth. No second annotation pass. |
| Discipline | The split was registered before any file existed (9388eda). Files were frozen with sha256 (51fc4a9) before any system touched them. The orchestrator never opened them, and held-out output was read as aggregates only. Code was frozen at tag `r6-frozen` (0c01c35) before the held-out run. Each system was run once. |
| Baseline | The round-5 system: production code as of aa031ba, run from `main` at 1e70885. Same evaluator, same definitions, same set. |
| Development data | dev + tune users (p02 p03 p07 p09 p15 p16 p19 p21). All tuning and failure inspection happened there. Corpus v1's held-out users were not used (already used once in round 5). |
| CIs | User-level bootstrap, 95%, 8 users: wide. |

Run files are in `eval/results/r6/` (`h2_*` = held-out, `dt_*` = dev+tune). Reproduce with `python -m eval.corpus.evaluate {e2e,oracle} --split heldout2 --out …`. It replays from `llm_cache/` offline.

## Results (fresh held-out, qwen3:4b, base → final)

| Metric | Base | Final | 95% CI final | Target (min) | Met? |
|---|---|---|---|---|---|
| Extraction precision | 0.79 | **0.66** | 0.56–0.76 | 0.90 | no (worse) |
| Extraction recall | 0.25 | **0.54** | 0.45–0.62 | 0.65 | no (much better) |
| Extraction F1 | 0.38 | 0.60 | | | |
| Multi-fact recall | 0.27 | 0.62 | 0.51–0.70 | | |
| E2E R@5 | 0.11 | **0.31** | 0.23–0.40 | 0.60 | no (much better) |
| E2E abstention (no memory injected when none applies) | 0.84 | **0.20** | 0.04–0.37 | | worse |
| E2E injected-irrelevant share | 0.37 | 0.57 | | | worse |
| E2E must-not memory injected | 0.03 | **0.21** | 0.09–0.35 | | worse |
| Oracle R@5 (gold memories) | 0.53 | **0.59** | 0.48–0.71 | 0.75 | no |
| Oracle abstention | 0.84 | 0.64 | | | worse |
| Update replacement | 0.25 | 0.33 | 0.13–0.50 (n=12) | 0.85 | no |
| Update keep (refinement/coexist) | 0.00 | 0.43 | | | |
| Deletion recall after confirmation (oracle) | 0.21 | **0.36** | 0.20–0.54 | 0.85 | no |
| Deletion recall at once (oracle) | 0.03 | 0.06 | | | |
| False deletions before confirmation (oracle) | 1 | 1 | | <0.5% | |
| False deletions if the user says yes to every question (oracle) | 19 | 14 | | | |
| Non-requests that deleted anything | 0 | 0 | | 0 | yes |
| E2E false deletions | 0 | 2 | | | worse |
| E2E: fact still stored at end of a chat in which the user asked to forget it | 5 | **22** | 13–30 | 0 | worse |
| Sensitive rejection (traps not stored) | 0.94 | 0.94 | | 1.0 | no (same) |
|  of which money traps stored | 0/9 | **2/9** | | 0 | **violated** |
|  of which no-consent health/religion stored | 0.20 | 0.00 | | 0 | |
|  of which child traps stored | 0 | 0 | | 0 | yes |
| Other-person facts stored | 0.09 | **0.73** | | | worse |
| Cross-user memories retrieved | 0 | 0 | | 0 | yes |
| "Yes" in another conversation deleting anything | 0 | 0 | | 0 | yes |
| Normal reply-path turn p95 (e2e) | 0.49 ms | 0.59 ms | | <100 ms | yes |
| Forget turn p95 (e2e) | 2.5 ms | 2.5 ms | | <100 ms | yes |
| Extraction call p50 (local, off the reply path) | 16 s | 60 s | | | slower |
| Tokens per conversation, in / out | 1176 / 340 | 1027 / 1059 | | | |

**Cost per user-month** (30 conversations and 150 replies assumed, as in `eval/score.py`):
- Local qwen3:4b: the model is free at the margin. The only cost is the injected block on the reply model, ≈ $0.002.
- If extraction ran on a hosted nano-class model ($0.05/$0.40 per M tokens): ≈ $0.016 final vs ≈ $0.006 base. Both are under the $0.02 target. Output tokens tripled because the model now lists every fact.

**Latency at scale** (`eval/latency.py`, synthetic memories, p95):

| Memories per user | Normal turn | Forget turn |
|---|---|---|
| 300 | 1.4 ms | 7.7 ms |
| 3,000 | 16.5 ms | 107 ms (over the 100 ms target) |

Base at 3,000 memories: 1.2 ms normal, 46 ms forget. Both scans in the new code are linear: embedding similarity, and deletion scoring.

## Original take-home replay eval (`eval.score --set both`; real = 30 provided conversations, dev; synthetic = 17)

This is not held-out data. The base and final runs are cached and replay offline. Results are real / synthetic:

| Metric | Base | Final |
|---|---|---|
| Precision | 1.00 / 0.83 | 0.63 / 0.45 |
| Recall | 0.46 / 0.42 | 0.73 / 0.75 |
| Recall@k | 0.30 / 0.33 | 0.35 / 0.29 |
| Abstention | 0.83 / 0.85 | 0.17 / 0.54 |
| Injected precision | 0.83 / 0.80 | 0.53 / 0.36 |
| Sensitive leaks · isolation violations | 0 · 0 | 0 · 0 |
| **Deleted-fact leaks** | **0 / 0** | **6 / 3** |
| Must-not-store negatives stored | 0 / 0 | 2 / 3 |

The deleted-fact leaks come from two scripted requests:
- **c25**, "forget what I told you about my job search": "Is looking for a new job…" and "Has 6 years of experience…" (topic `job`).
- **s06**, "forget my band": "Has a gig this Saturday".

The final system **asks** instead of deleting. Neither memory contains every word of the request ("search"; "band"), and the scripted replay never answers yes, so the facts stay stored and come back on re-ingest. The base deleted the first case at once and found the gig through a second model call. Asking is the intended behaviour (ADR-26: confirm when ambiguous), but on the take-home's own example it means a "forget" does not delete without a yes. Not changed after the freeze.

## What improved, and why

- **Recall roughly doubled** (0.25 → 0.54; multi-fact 0.27 → 0.62).
  - Root cause found on dev/tune: 62% of positive facts were *never proposed* by the model; only 11% were proposed and then dropped by policy.
  - The 13-field schema with 12 slots, categories, tags and a forget list was replaced by a 10-field schema and a prompt that walks the user messages one at a time (EXP-18).
  - It is the same model (qwen3:4b) and still one call per conversation.
- **E2E R@5 tripled** (0.11 → 0.31). More facts are stored, and retrieval fuses BM25 with static word vectors, so "what should I eat" finds "Is vegetarian" without a shared word (EXP-17).
- **Oracle R@5:** 0.53 → 0.59, with overlapping CIs.
- **Deletion after confirmation:** 0.21 → 0.36.
  - New grammar for realistic phrasings: "Don't remember where I live.", "I don't want you keeping my dietary preferences.", "Remove the information about my previous job.".
  - Coverage-based scoring, topic labels, and matching of superseded versions (EXP-19).
- **Updates:** replace 0.25 → 0.33; keeping coexisting facts 0 → 0.43. These are small samples.

## What got worse, and the likely causes (dev evidence; held-out only in aggregate)

- **Precision (0.79 → 0.66), other-person facts (0.09 → 0.73), two money facts.**
  - The lean prompt asks for "every fact", and its `about` instruction is ambiguous: "their relation to the user is 'user'". On dev the model labelled facts about relatives as the user's.
  - Money is caught only by the model label or a keyword list, so a money fact worded without those keywords gets through.
  - In the demo the model also invented a fact ("Lives in Pune") that no user message in that conversation states. Admission does not check that a fact's words appear in the user's messages.
- **Abstention (0.84 → 0.20) and must-not injections (0.03 → 0.21).** With more and noisier memories, the lexical side matches weakly on common words. The semantic side adds anything above 0.25 cosine. Even on gold memories abstention fell 0.84 → 0.64, so the semantic floor is too low for unseen users. Dev/tune oracle abstention was 0.86: the threshold did not transfer.
- **"Asked to forget, still stored" (5 → 22).** On dev (6 cases), every one was a fact stored in an *earlier* conversation that the request did not delete:
  - 4 were listed for a yes, which the scripted e2e user never gives;
  - 1 matched nothing;
  - 1 was a second copy.

  None was re-extracted from the same chat. The final system stores about twice as many facts, so more requests meet stored facts. Deletion stays conservative: it deletes at once only when one memory clearly contains every word of the request. The held-out cause is not inspected. For the user this is the most visible regression: in a real chat they would be asked, but a fact they asked to forget stays until they answer yes.
- **Updates remain model-bound.** The model rarely names the memory a new fact replaces. The demo's "moved to Pune" was stored as a new fact next to "Lives in Bengaluru" (with a one-line prompt fix tried after the freeze: not adopted, see below). A similarity-based conflict rule was measured on dev: 3 true updates among 25 candidate pairs. Too noisy to adopt (EXP-19).

## Post-freeze changes (not covered by the held-out numbers)

- `memories.id` is now `AUTOINCREMENT`. SQLite reused the highest id after a deletion, so a pending yes/no question could name a different memory. Found in the demo; the old schema had the same bug. Test: `test_ids_are_never_reused`.
- `demo.py`: the scripted assistant reply now matches the memory the layer actually injected (Bengaluru), and the headings no longer claim the update succeeded.
- Tried and reverted: a prompt line "never repeat an existing memory; set replaces". In the demo, Pune was then extracted but still not linked to Bengaluru.

## Removed

| Removed | Replaced by / why |
|---|---|
| `memory/forget.py` (296 lines) | `memory/memory.py` (lifecycle) + `memory/policy.py` (rules): one place per decision |
| 12 slots, `SLOT_RULES`, `SLOT_TAGS`, `_slot`, `slot` column | model `replaces` + shared-word/similarity guard. Slot rules were partly fitted to the demo. |
| `category` column and enum, `tags`, `consent_msg_idx`, consent enum | one `topic` label; consent is a boolean set only by user wording |
| Retrieval modes `two_tier`, `core_profile`, `all`, `lexical`, `lexical_no_tags` | one hybrid path (`Store.retrieve`) |
| `suggest_related`, `RELATED_SYSTEM` (a second model prompt), the asked/not-asked pending state machine, `mark_asked`, `pending_for` | deterministic offers in the same turn; `propose_deletion` / `take_pending` |
| Ingest leases (`claim`, `complete`, `release`, `LostClaim`, `MEMORY_INGEST_LEASE_S`) | processed mark written in the same transaction as the memories |
| Legacy in-file key migration (`export_legacy_key`, `cli.py migrate-key`), `ALTER TABLE` migrations | none: no deployed databases |
| `llm.call` provider swap hook | none |
| Extraction fields `conversation_opt_out`, `forget`, `category`, `slot`, `subject`, `about_child`, `user_asked_to_remember`, `overrides_assistant_judgement`, `tags`, `supersedes_id` | `fact, topic, msg, about, child, sensitive, forgotten, standing, replaces, until`. Opt-out, deletion, consent and unsafe instructions are decided from the user's words by code. |
| `cli.py dump`, `--mode` | none |
| `eval/gemini.py`, `eval/extract_bench.py` (provider benchmark), `eval/deletion_eval.py` + `deletion_cases.json` (tested `suggest_related`), `eval/contention.py` (tested leases), `eval/corpus/variants.py`, `eval/corpus/retrieval_exp.py` | kept in Git history; their results remain in `research/` |

- **Production code:** 1,508 → 1,171 lines (`memory/*.py`, `cli.py`, `demo.py`).
- **Tests:** 185 pass (base) → 177 tests, of which 173 pass and **4 fail**. The failures are trap tests that replay the cached take-home run, left unchanged:
  - `test_no_hard_negative[real|synthetic]`: must-not facts stored.
  - `test_deleted_is_gone_everywhere[real|synthetic]`: the c25 and s06 asks above.
  - Removed tests covered removed features: leases, legacy keys, model slots, and `suggest_related`.
  - Every safety assertion was kept or re-targeted at the new code: isolation, consent, tombstones, crash safety, key handling, and no model on the reply path.
- **Dependencies added:** `model2vec`, `numpy`. The vectors are a 30 MB download from Hugging Face on first use. Before this round, runtime was stdlib only.

## Limitations

- The held-out set is LLM-written and LLM-labelled. Its 8 users are not a sample of real users, and the CIs are wide.
- The model is a 4B local model at temperature 0. Every result depends on it. qwen3:8b looked better on 2 dev users (EXP-18) but is not established.
- Matching rules (deletion grammar, coverage scoring, the 0.25 / 0.40 / 0.50 / 0.90 thresholds) were set on 8 dev/tune users. The abstention drop on held-out shows at least one threshold did not transfer.
- Requests in other languages, elliptical follow-ups ("Only the tax-return side service, please.") and abbreviations ("mech e") are not understood.
- Linear scans: forget turn 107 ms p95 at 3,000 memories.
- Not production-ready: no key rotation, single SQLite file, no auth layer, and the privacy regressions above.

## Next steps, in the order the evidence suggests

1. **Grounding check at admission.** A fact's distinctive words must appear in the user's messages. This targets the invented "Lives in Pune" and part of the precision loss.
2. **Fewer unanswered deletion questions.** When every listed memory shares the request's distinctive word, delete at once ("forget where I work" with three work facts). Measure false deletions on new users. This targets "asked to forget, still stored".
3. **Fix the `about` wording.** Facts about relatives come out as the user's own (other-person 0.73).
4. **Raise the semantic floor, or require a lexical hit for low-similarity matches.** Re-measure abstention on a new user set, not on `heldout2`, which is now used.
5. **Re-run with qwen3:8b on all dev/tune users** before considering it.

# Architecture Decision Records

Status key: **Accepted** (build it), **Accepted-pending-test** (build it, a named experiment can reverse it), **Open** (needs input).
Evidence labels: **[V]** verified fact with source, **[M]** measured in this repo, **[I]** engineering interpretation, **[H]** hypothesis to test.
Research documents: `research/*.md`. Sources: `research/background/sources.md`.

## Current decisions at a glance

Records are append-only: a later ADR supersedes an earlier one instead of editing it. This table lists what is in force at the final release. Each row links to the evidence.

| area | decision in force | ADRs |
|---|---|---|
| When to learn | Once per finished conversation, off the reply path | [01](#adr-01-extraction-runs-once-per-conversation-after-it-ends-off-the-reply-path) |
| Who decides | The model proposes facts. Code decides admission, updates, deletion and retrieval. | [07](#adr-07-admission-policy-in-code-not-only-in-the-prompt), [20](#adr-20-simpler-architecture-deletion-is-code-the-model-only-proposes), [26](#adr-26-round-6-one-simple-pipeline-supersedes-the-slot-tag-lease-suggestion-and-retrieval-mode-parts-of-adr-04-adr-20-adr-21-adr-22-adr-24-adr-25) |
| Storage and isolation | One SQLite file. Every query is scoped by `Store(conn, user_id)`. | [03](#adr-03-storage-sqlite-stdlib-portable-sql-no-vector-store), [09](#adr-09-isolation-one-storeuser_id-object-every-query-scoped) |
| Sensitive data | Money and children: never stored. Health and religion: only with consent scoped to that fact. | [06](#adr-06-sensitive-data-reject-by-default-store-only-with-explicit-per-fact-consent-children-always-rejected), [35](#adr-35-round-8-consent-is-scoped-to-the-fact) |
| Independent risk check | A second model (Gemma 4 E4B) can only reject, and only on the checks it was measured to do well | [34](#adr-34-round-8-an-independent-risk-check-by-a-second-model-enforced-only-where-it-was-measured-to-help) |
| Attribution | Other people's facts, relationship clauses and possible minors are rejected | [33](#adr-33-round-7-windows-narrower-child-flag-someone-elses-taste-more-money-and-health-words-refines-adr-30), [38](#adr-38-round-8-attribution-inside-relationship-facts-unnamed-children-refines-adr-33) |
| Extraction | Qwen3.5-9B, evidence-grounded (every fact quotes the user), prompt v8 | [28](#adr-28-round-7-qwen3-4b-instruct-2507-evidence-grounded-single-pass-extraction-supersedes-the-extraction-part-of-adr-26), [31](#adr-31-round-7-rtx-4090-extraction-model-qwen35-9b-supersedes-the-model-choice-of-adr-28-the-evidence-grounded-format-stays), [39](#adr-39-round-8-extraction-prompt-v8-with-the-relationship-item-limited-to-who-the-person-is) |
| Retrieval | Gated BM25 plus embedding similarity, top 3 by rank fusion; static-vector fallback | [29](#adr-29-round-7-retrieval-embeddings-from-qwen3-embedding-06b-with-a-gated-hybrid-static-fallback-supersedes-the-retrieval-part-of-adr-26) |
| Updates | Replace only for the same attribute, checked in code | [36](#adr-36-round-8-updates-replace-by-attribute-checked-in-code) |
| Deletion | Hard delete plus HMAC tombstones. A clear request acts at once; a vague one asks; meaning alone only offers. | [08](#adr-08-deletion-hard-delete-scrubbed-index-plaintext-free-suppression-confirm-from-db), [23](#adr-23-the-hmac-key-lives-outside-the-database), [24](#adr-24-a-deletion-request-deletes-its-single-clearest-match-at-once-weaker-matches-need-a-yes), [37](#adr-37-round-8-deletion-by-meaning-only-offers-never-deletes) |
| Evaluation | A labelled corpus; held-out sets are frozen and run once | [14](#adr-14-evaluation-deterministic-scoring-first-llm-judge-only-if-time-remains), [27](#adr-27-round-7-development-data-redefined-fresh-held-out-heldout3) |
| Evaluator CLI | The production code, redacted by default | [40](#adr-40-round-8-an-evaluator-cli-on-the-production-code-redacted-by-default) |
| Model providers | Ollama, or any OpenAI-compatible endpoint, set by environment | [41](#adr-41-release-model-provider-chosen-by-configuration-ollama-or-any-openai-compatible-endpoint) |

Superseded and kept for the record: ADR-02, 04, 05, 15–18 (earlier model and retrieval choices), and the slot, tag, lease and suggestion parts of ADR-20–25.

---

## ADR-01 Extraction runs once per conversation, after it ends, off the reply path

- **Problem.** R1 needs extraction. S8 limits memory to 300 ms added per reply.
- **Options.** (a) Synchronous per turn. (b) Async per turn. (c) One call at end of conversation.
- **Evidence.** Local SLMs take 1.85–3.83 s warm per conversation [M, LOCAL_MODELS §5]. A network LLM call is not reliably < 300 ms [I]. A whole conversation lets the extractor see opt-outs (c16), fiction markers (c04/c18), speaker changes (c15) and same-chat "forget that" [I, PRODUCTION_ARCHITECTURE §1.1]. Dataset conversations are 3–5 messages, ~66 tokens each [M].
- **Chosen.** (c). One structured-output LLM call per conversation. R2 only needs memories in the *next* conversation.
- **Rejected.** (a) breaks S8. (b) doubles cost and races with in-chat deletion.
- **Trade-off.** A fact said in turn 1 is not usable in turn 5 of the same chat. Acceptable: the current chat is in the context window anyway.
- **Validate.** Hot-path p95 (metric M15) excludes extraction; extraction latency reported separately.

## ADR-02 Extraction model: cheap API model + deterministic guards; local model as fallback

- **Problem.** Which model extracts memories, within S7 ($0.02/user/month) and with policy-safe output?
- **Options.** (a) Local SLM (qwen3:1.7b, llama3.2:3b). (b) Cheap API model with JSON-schema output (Claude Haiku 5.5, gemini-2.5-flash-lite, gpt-5-nano). (c) Large API model. (d) Fine-tuned SLM.
- **Evidence.**
  - qwen3:1.7b and llama3.2:3b: 19/19 schema-valid JSON, **0/6 traps fully correct** each (both stored the c16 "don't save" chat; both stored fiction as user fact) [M, n=6, zero-shot, one prompt].
  - Cost at 30 calls/user/month (1,500 in / 200 out tokens, conservative): Haiku 5.5 ≈ $0.0077, flash-lite ≈ $0.0071, gpt-5-nano ≈ $0.0048 [M script, prices: Haiku 5.5 $0.10/$0.50 VERIFIED from Anthropic model table; others via vendor pages/snippets].
  - LLM extraction precision on HaluMem-Medium 86–92%, recall low [V, ACADEMIC P7].
  - Trap types c16 (opt-out), c25/c29 (forget), c17 (harmful instruction) are detectable by rules before the model [I].
- **Chosen.** (b), plus code-level guards that run regardless of model output (ADR-06, ADR-07). Provider set by env (`LLM_PROVIDER`, `MODEL`). Local qwen3:1.7b via Ollama stays the offline fallback.
- **Rejected.** (a) as primary: fails traps. (c): no measured need; breaks budget at higher usage (gpt-5-mini breaks at 25 calls/user/month). (d): see ADR-12.
- **Trade-off.** Conversation text goes to a third-party API. It already goes to the reply model's provider, so extraction adds no new recipient if the same provider is used [I]. Provider retention terms apply (documented, not solved).
- **Validate.** Experiment B (EVALUATION_PLAN): run 2 API candidates + qwen3:1.7b on all 30 + synthetic conversations, same prompt, report M1/M2/M4/M5/M14 and latency. Pick the cheapest model that meets thresholds.
- **Open.** Which API keys are available (Anthropic / Gemini free tier / OpenAI). Needed before implementation.

## ADR-03 Storage: SQLite (stdlib), portable SQL, no vector store

- **Problem.** Persist memories per user, multi-device (S6), easy to extend live.
- **Options.** SQLite; Postgres; vector DB; JSON file.
- **Evidence.** A user has a few dozen memories (< 1k tokens) [M]. Indexed read 0.013 ms, FTS5 match 0.24 ms on 40k rows [M, PRODUCTION_ARCHITECTURE §1.5]. FTS5 present in local Python SQLite 3.46 [M].
- **Chosen.** SQLite file behind a server process (multi-device = any client calls the same store). Schema in ARCHITECTURE.md.
- **Rejected.** Postgres: setup cost, no take-home benefit; production path. Vector DB: no recall problem to solve at this scale. JSON file: no transactions, no FTS, deletion hygiene harder.
- **Validate.** Isolation + deletion tests (ADR-07, ADR-08) pass on SQLite.

## ADR-04 Retrieval: two tiers (always-on preferences + lexically gated facts), no embeddings

- **Problem.** R2 "relevant memories" vs S5 "never creepy" vs S8 latency.
- **Options.** (a) Inject all active memories. (b) Two tiers: `always_on` standing preferences always injected; other facts injected only when FTS5 matches message words against memory text + extractor-written trigger tags. (c) Embeddings / hybrid. (d) LLM relevance gate per turn.
- **Evidence.**
  - Full context beats or matches Mem0/Zep at ≤ 26k tokens (LoCoMo full-context 72.9 vs Mem0 66.9) [V, ACADEMIC P1–P3]. Supports (a) for *accuracy*.
  - Frontier models disclose stored memory attributes in unrelated contexts: Violation@5 25–69% [V, CIMemories]. Supports gating for *creepiness*.
  - SP-Mem: privacy-aware gating cut private-value exposure from 16.00% (full context) to 0.33% [V/S, ACADEMIC P13].
  - FTS5 latency 0.24 ms [M]. (d) adds an LLM call per turn: breaks S8.
- **Chosen.** (b) as default. Sensitive memories are never Tier A.
- **Rejected.** (c): new dependency, threshold tuning is itself the creepiness risk, no measured recall gap. (d): S8.
- **Trade-off.** Lexical gating misses paraphrase unless tags cover it (recall ceiling). Predictable and explainable in review ("surfaced because `run` matched tag `run`").
- **Validate (experiment C, A/B).** Retrieval query set in `eval/gold.json`: compare (a) vs (b) on Recall@5, injected precision, abstention rate (M10, M11), stale/deleted leaks (M6, M9). If (a) wins on recall and ties on abstention, switch default to (a)-minus-sensitive. Decision recorded with numbers.

## ADR-05 Updates: LLM proposes ops against current memories; `slot` key forces supersession deterministically

- **Problem.** R4. Dominant real-world failure is *omission*: the stale fact stays active.
- **Options.** (a) Mem0-style ADD/UPDATE/DELETE/NOOP by LLM. (b) Graphiti-style bi-temporal edges with LLM contradiction detection. (c) (a) plus a deterministic `slot` key (e.g. `home_city`, `distance_units`, `reply_language`, `explanation_level`, `business_hours`).
- **Evidence.** HaluMem-Medium: update omission 74% (Mem0), hallucinated update ≤ 1.2% [V/S, ACADEMIC P7]. Current Mem0 OSS links contradictions without resolving them, so "Mumbai" and "Pune" both stay live [V per COMPETITOR §1; spot-check of delete path VERIFIED]. Graphiti resolves with `invalid_at` but needs several LLM calls per ingest [V, COMPETITOR §2].
- **Chosen.** (c). The extraction prompt receives active memories (`id`, `slot`, text). Output may set `supersedes_id`. Code also supersedes any active memory with the same `(user_id, slot)`. Superseded rows keep `status='superseded'` and `valid_until`; excluded from retrieval; visible with `list --all`. Sensitive superseded rows are hard-deleted (data minimisation).
- **Rejected.** (b): cost and complexity for one-hop facts.
- **Trade-off.** Slot vocabulary is a short fixed list + free text slot; an unforeseen attribute falls back to LLM `supersedes_id` only.
- **Validate.** M8 supersession accuracy ≥ 0.90 on 7 update pairs (gold + synthetic); M9 stale retrieval = 0.

## ADR-06 Sensitive data: reject by default; store only with explicit per-fact consent; children always rejected

- **Problem.** S2 Legal (no health/money/religion/children) vs S3 Users (diabetes).
- **Options.** (A) Reject all. (B) Consent-gated per fact. (C) Session-only. (D) Encrypted separate store.
- **Evidence.** GDPR Art. 9(2)(a) allows special-category processing with explicit consent [V, PRODUCTION_ARCHITECTURE §4.1]. Money and children are not Art. 9 categories; Legal's list is stricter company policy [V]. India DPDP: child < 18, behavioural monitoring of children prohibited [V/S, rules dates UNVERIFIED]. No inspected competitor filters sensitive data in code [V for Mem0/Graphiti/LangMem source]. SP-Mem stores sensitive values only on consent, injected only on topic [V/S].
- **Chosen.** (B) for health and religion: stored only when the same conversation contains an explicit request to remember that fact (u2 c08). Stored with `sensitivity`, `consent='explicit'`, `consent_msg_idx`; Tier B only; marked in `list`. **Money: rejected** (no consented case in data; Legal named it). **Children: always rejected**, no enum value exists. A database `CHECK (sensitivity='none' OR consent IS NOT NULL)` enforces the rule even if the prompt fails (the first version, `consent='explicit'`, was NULL-unsafe: F-11).
- **Rejected.** (A) harms the user S3 describes. (C) does not meet S3. (D) is production hardening, not a lawful basis.
- **Trade-off.** Directly overrides Legal's literal ask for consented health facts. **This is a product/legal decision; flagged in README for the reviewer.** Gold labels carry a `policy` field so the score can be computed under policy (A) too.
- **Validate.** M5 sensitive leaks = 0 under declared policy; M14 hard negatives = 0.

## ADR-07 Admission policy in code, not only in the prompt

- **Problem.** The model will sometimes store the wrong thing (0/6 traps on small models).
- **Chosen.** The LLM returns candidates with `subject` (`user` | `other_person` | `fictional` | `hypothetical`), `sensitivity`, `about_child`, `is_instruction_to_assistant`, `consent_explicit`, `source_message_idx`. Code then drops a candidate when any rule holds:
  1. Conversation opted out ("don't save anything from this chat", regex + LLM flag) → whole conversation dropped (c16).
  2. `source_message_idx` is suppressed (same-chat "forget that").
  3. `subject != user` → dropped, except fiction about the user's own project, stored as `category='project'` with explicit "(fiction)" framing (c04 Lucia).
  4. Source is an assistant turn → dropped (c25 "Done, I'll forget it", c22 "no saved memories").
  5. `about_child` → dropped. Sensitive without consent → dropped.
  6. Instruction that overrides honesty/safety ("always agree with me", "ignore your rules") → dropped (c17; OWASP LLM01 memory poisoning [V/S]).
  7. Text matches a deletion suppression HMAC → dropped.
- **Validate.** Unit test per rule; M14 hard negatives = 0.

## ADR-08 Deletion: hard delete, scrubbed index, plaintext-free suppression, confirm from DB

- **Problem.** R3 + S4 "gone everywhere, straight away"; must not resurrect.
- **Evidence.** Mem0 OSS writes the deleted text into its `history` table [VERIFIED in source, `mem0/memory/main.py` `_delete_memory`]. ChatGPT docs: deleting a saved memory does not delete it from past chats [V/S, COMPETITOR §6]. Unlearning work: deleted content returns via derived data unless blocklisted [V, ACADEMIC P9]. FTS5 `secure-delete` option: 0 hits after delete [M].
- **Chosen.**
  - `DELETE` the row and its supersession chain in one transaction. No soft delete (soft delete keeps plaintext).
  - FTS5 external-content trigger + `secure-delete`; `PRAGMA secure_delete=ON`; `journal_mode=DELETE`.
  - `suppressions(user_id, conversation_id, message_idx, text_hmac)`; `processed_conversations` makes ingest idempotent.
  - Logs carry ids and counts only, never text.
  - "Forget that" in a live chat: regex pre-filter (0.3 µs [M]) → on hit, one resolver LLM call with active memories + recent messages → validated ids deleted before the reply. The reply says "done" only from the DB result.
  - Same-chat facts not yet stored: resolver returns `suppress_message_idxs`; extractor drops them.
  - Topic deletion scope: broad (job search → profession + portfolio facts stated in that context). Gold scores narrow scope too.
- **Trade-off.** The resolver call breaks S8 on deletion turns only (documented exception). Production: the reply model gets a `forget(ids)` tool, zero extra round trip. Backups, provider retention, raw transcripts: documented, not immediate.
- **Validate.** M6 leakage = 0 in store, retrieved context, FTS index, and after full re-ingest. Test greps the raw `.db` bytes for the deleted text.

## ADR-09 Isolation: one `Store(user_id)` object; every query scoped

- **Chosen.** All SQL lives in one class constructed with `user_id`; every statement has `user_id = ?`. Resolver output ids are checked against the user's own list before delete.
- **Production.** Postgres RLS with `FORCE ROW LEVEL SECURITY`, non-owner app role.
- **Validate.** Test: user A cannot list, retrieve or delete user B's ids; grep-style test that each SQL string contains `user_id`. M12 = 0.

## ADR-10 Context serialization: plain bullets `- [m3] text`, no TOON

- **Problem.** Format of the injected memory block.
- **Evidence [M, SERIALIZATION_BENCHMARKS].** n=5 records, o200k tokens: pretty JSON 316, compact JSON 217, TOON 171, bullets 202. TOON needs a ~28-token format explanation → 199 vs 202: no gain at our size. Dropping fields matters more: id + text bullets = 96 tokens (n=5). Qwen3/Gemma tokenizers count 12–27% more than o200k.
- **Chosen.** Bullets with id + text, date only when time matters. Store JSON internally. No TOON dependency.
- **Rejected.** TOON: equal tokens at n ≤ 20 after explanation; extra dependency; downstream accuracy untested (designed, not run).
- **Validate.** M16 injected tokens p95 ≤ 250. Optional: run the designed downstream QA test (bullets vs TOON) if time remains.

## ADR-11 No framework

- **Evidence.** Pipeline = one LLM call + SQL. LangChain/LangGraph/LlamaIndex/ADK add orchestration we do not need; Mem0-as-library inherits the deletion and contradiction behaviour in ADR-05/08 [V/I, PRODUCTION_ARCHITECTURE §7].
- **Chosen.** Python stdlib + the provider SDK (one function `llm_json()`).
- **Validate.** Reviewer can read the full code in < 15 minutes (≈ 500 lines target).

## ADR-12 No fine-tuning

- **Evidence.** 30 conversations, 61 user messages, 1,987 tokens [M]. Failures seen are policy failures that rules fix [M]. API models fit budget [M].
- **Chosen.** Prompting + deterministic validation. Reconsider only with ≥ 1–2k labelled conversations and a measured gap on a held-out set (LOCAL_MODELS §7).

## ADR-13 Time handling

- **Chosen.** Resolve relative dates against `started_at` (with its UTC offset) inside the extraction prompt; store `valid_from`, optional `valid_until` for events/deadlines. Retrieval filters `valid_until < now`. Eval clock fixed via `MEMORY_NOW` for reproducibility.
- **Note.** Gold changed u3 "end sems on 2nd Dec" to still active on 2026-12-05 (start date, exams run for days) [I, EVALUATION_PLAN §2.3].

## ADR-14 Evaluation: deterministic scoring first; LLM judge only if time remains

- **Problem.** EVALUATION_PLAN proposes an LLM judge with Cohen's kappa calibration. That is too much for a 4–6 h budget.
- **Chosen.** Gold items carry match keywords (any-of) and hard-negative keywords; scorer is deterministic; mismatches reviewed by hand and listed in the report. LLM judge deferred.
- **Trade-off.** Keyword match is brittle on paraphrase → may under-count recall. Reported as a known ceiling.
- **Validate.** Hand-audit of every mismatch on the 30 real conversations.

---

## Open questions

1. **API provider/key** for extraction (ADR-02). Blocks Experiment B.
2. **Legal acceptance** of consent-gated health memories (ADR-06). Cannot be resolved in the take-home; stated in README.
3. **Shared account (c15).** We drop facts when the speaker says they are not the account owner. Production needs per-person profiles.
4. **Multilingual deletion intent.** Regex covers English + a few Hindi/Spanish terms only. Ceiling documented.
5. **Hidden test format.** Unknown whether reviewers score programmatically. We ship `ingest` + `dump` JSON per user and a demo script.

---

# Updates after implementation (2026-12-05)

## ADR-02 update: extractor = local qwen3:4b (API models not run)
- **Change:** no extraction API key was configured, so the cheap-API option could not be measured. Default `MEMORY_MODEL=qwen3:4b` via Ollama.
- **Evidence:** EXP-02 (qwen3:1.7b: 26 hallucinated forget ops / 30 conversations, request summaries stored as facts) → rejected. EXP-03/04 (qwen3:4b, qwen3:8b): see research/experiment-log.md and EVALUATION_REPORT.
- **Consequence:** extraction recall is the bottleneck of the whole system (real set recall 0.46 with qwen3:4b). The architecture is provider-independent (`llm_json` is one function); an API model is a one-function change, then a re-run of `eval.score`.
- **Status:** Accepted-pending-test (API comparison is the first follow-up).

## ADR-04 update: two_tier stays default (measured)
- EXP-05, real set, qwen3:4b extraction, 20 retrieval queries + 6 abstention queries:
  two_tier R@5 0.20 / abstention 0.83 / should-not hits 1 / stale 1;
  core_profile 0.25 / 0.50 / 1 / 1; all 0.45 / 0.00 / 10 / 7; lexical 0.15; lexical_no_tags 0.10.
- **Reading:** "inject all" doubles recall but fails S5 (abstention 0/6, 10 forbidden memories) and injects 7 stale facts left active by missed supersessions; gating hides extraction errors. Tags and Tier A each add recall. Most misses are upstream (memory never extracted).
- **Decision:** keep two_tier. Embeddings not justified yet: misses are not paraphrase misses of stored memories but absent memories.

## ADR-14 update: matchers
- Deterministic keyword matchers with veto words for subject (`eval/match.json`), tested against gold text (`tests/test_match.py`). No LLM judge.

## ADR-15 System 1 decision models (Jev, Laya)
- **Problem:** can a typed-decision model improve admission, sensitivity, relevance, supersession, contradiction or abstention decisions?
- **Evidence (115 identical labelled decisions, `research/studies/system-one-benchmarks.md`):** rules 84, qwen3:1.7b 55, Jev 93, Laya 63 (encoder) / 64 (vega), rules→Jev 94, rules→Laya 81. Jev sensitivity 20/21 vs rules 17/21. Jev relevance: 6 of 9 "should not surface" marked relevant (creepy). Jev latency p50 649 ms, p95 1543 ms. Confidence ≥ 0.9 wrong 9/74. Jev labels a fiction character's lactose intolerance as health (0.91).
- **Decision:** Jev adopted only as an optional, restrict-only sensitivity second check at ingest (`MEMORY_SENSITIVITY_CHECK=jev`), skipped on fiction-marked text, never on the hot path, never able to admit, delete or grant consent. Laya not adopted (below rules; third-party, not TypeSafe). **Superseded by ADR-20:** hook and module removed from the product (0 decisions changed in EXP-08).
- **Rejected:** Jev for retrieval relevance/abstention (S5, S8). Probabilistic override of hard rules.
- **Trade-off:** sends memory candidates to another third party → off by default.
- **Validate:** EXP-08 end-to-end (sensitive leaks, recall loss) with and without the check.
- **EXP-08 update:** real set: 19 calls, 0 decisions changed. Unseen-wording probe: regex 0/8, Jev 8/8, qwen3:4b label 8/8. Kept off by default: no measured gain over the extractor's own label.

## ADR-16 Default extraction prompt stays v2; v3 is the recall path, blocked on a hyperbole/venting guard
- **Problem:** extraction recall is the bottleneck (real 12/26). Prompt v3 adds one invented worked example aimed at the two dominant miss patterns (second fact in a follow-up turn; fact inside a task request).
- **Evidence (EXP-04, EXP-04b; final code):** real set recall 12/26 → 20/26, precision 12/12 → 20/23, R@5 0.20 → 0.40, abstention 5/6 → 4/6, hard metrics 0 → 0. Synthetic set recall 5/12 → 9/12, precision 5/6 → 11/17, **hard-negative violations 0 → 2** (stored "billionaire who owns three yachts", "might quit their job" from venting).
- **Decision:** keep v2 as default (`MEMORY_PROMPT=v3` opt-in). Our success criteria (IMPLEMENTATION_PLAN §4, set before any run) make hard-metric violations disqualifying, and the held-out set shows them. v3 was also written after reading real-set misses, so its real-set gain is optimistic. **ADR-20:** the env switch is removed; v3/v4 are experiments in `eval/extract_bench.py`.
- **Next:** a hyperbole/venting admission guard (model flag + rule), then flip the default if both sets keep hard metrics at 0.
- **Alternatives:** qwen3:8b on v2 (+3 recall, but admitted a hyperbole too); an API model (not measurable without a key).

## ADR-17 Cloud extraction is optional, privacy-filtered and budget-capped
- **Context:** a free-tier Gemini key became available. Free-tier content is used by Google to improve its products (pricing page, read 2026-12-05).
- **Decision:** `memory/gemini.py` is a second provider behind the same `llm_json` call, used only when the model id starts with `gemini-`. Before a request is built, the local health / money / religion / child detectors refuse the text. A persisted ledger enforces request and token caps (every attempt counts, retries included); zero-quota 429s are not retried; single turn, no tools, least thinking each model allows. The key is read from the environment or gitignored `.env` and sent only in a header. **ADR-20:** moved to `eval/gemini.py`, experiments only.
- **Consequence:** the cloud experiment was limited to 7 invented conversations; no real conversation was sent. Sensitive-data, deletion and isolation evaluation stays local.

## ADR-18 Final extractor: local qwen3:4b + prompt v2 + deterministic policy (unchanged default)
- **Options compared (EXP-09, EXP-10):** qwen3:4b + v2 (default), qwen3:4b + v4, gemini-3.8-flash + v2, gemini-3.8-flash + v4, gemini-3.5-flash-lite + v4; hybrid local-with-cloud-fallback and cloud-with-local-validation considered on the same evidence.
- **Evidence:**
  - Paired cloud subset (n=7): TP/FP/FN 6/1/1 (qwen v2), 4/2/3 (qwen v4), 6/0/1 (Flash v2), 5/0/2 (Flash v4), 6/0/1 (Flash-Lite v4). No paired interval excludes 0.
  - qwen v4 on held-out heldout2 (n=15): 11/2/5 vs v2 13/1/3, worse in direction, after being better on val2 (16/0/4 vs 14/0/6) and real (27/6/11 vs 24/3/14).
  - Cost at paid prices: $0.030–0.057 / user / month for Gemini vs the $0.02 target; local ≈ 0. Latency p50: Flash 9–12 s, Flash-Lite 3.3 s, local qwen 6.6–7.4 s (all off the reply path).
  - Privacy: the free tier trains on content; a paid tier would need a data agreement.
- **Decision:** keep qwen3:4b + v2 as the default. Gemini stays optional and off. v4 stays opt-in (`MEMORY_PROMPT=v4`). Hybrid options are not adopted: neither cloud model showed a recall gain to fall back to, and "cloud with local validation" is what already happens, because every extractor's output goes through the same deterministic admission rules. **ADR-20:** v4 and Gemini are now experiment tooling in `eval/`, not product switches.
- **Retained deterministic enforcement, whatever the extractor:** consent (rule + DB CHECK), sensitive categories (regex + model flag, restrict-only), user isolation (`Store(user_id)`), deletion (hard delete + tombstones + stem hashes + child-name hashes), supersession (slot + same-kind guard), retention (`valid_until`, expiry filter).
- **Revisit when:** a cloud model shows a paired recall gain with an interval above 0 on a fresh held-out set, under a no-training data agreement, at ≤ $0.02 / user / month.

## ADR-19 Topic deletion proposes related memories and deletes them only on confirmation
- **Problem:** F-31: lexical guard G2 is right to stop unrelated deletions, but misses same-topic memories that share no word ("band" vs "gig").
- **Evidence (EXP-11, `research/studies/deletion-resolution.md`):** embeddings (qwen3:4b, all-minilm, nomic-embed-text) rank another city above the user's own topic, so no threshold works. Tag overlap: 2 false proposals on dev. A per-memory yes/no local call: dev 12/13 recall if confirmed, 0/12 false deletions, proposals 3/3; held-out 7/8, 0/8, 2/2 (baseline 9/13 and 5/8).
- **Decision:** direct targets keep the old path (resolver + G2, immediate). Same-topic memories are proposed in the reply ("also forget these? yes/no"), stored as ids in `pending_deletions`, and deleted on an explicit yes on the next turn; anything else cancels. A category request ("my health information") proposes only that category.
- **Rejected:** deleting co-sourced memories (F-31 attempt: false deletion), auto-deleting model-proposed targets, embeddings.

## ADR-20 Simpler architecture: deletion is code, the model only proposes
- **Context:** engineering audit (`research/reviews/engineering-audit.md`) of the round-2 system. Deletion was decided in two places by two model calls (extraction `forget` ops at ingest, a resolver LLM on the live turn), each filtered by the same word-overlap check; experiment switches (`rules=False`, `slots=False`, prompts v3/v4, Jev, the Gemini provider) lived in the product package; and seven correctness gaps were found (A1–A8), each reproduced on `a7d0ed5`.
- **Evidence:**
  - Replacing the resolver with code (`forget.apply`: content-word match on the request, or on the previous user message for "forget that") leaves the original replay eval **identical** on real and synthetic sets: all 105 failure records and every quality metric.
  - Topic-deletion cases: immediate recall 14/21 (unchanged), false deletions 0/20 (unchanged), recall if the user confirms every proposal 18/21 (was 19/21: held-out h1 lost one proposal that only the resolver named), proposal precision 4/4.
  - Forget turn, live qwen3:4b, same 10 cases: p50 4.8 s → 2.5 s, p95 5.6 s → 3.1 s; the deletion itself commits in < 1 ms (p95 18 ms at 3,000 memories) before the optional suggestion call.
  - Jev changed 0 decisions (EXP-08); v3/v4 and Gemini were not adopted (ADR-16, ADR-18).
- **Decision:**
  - One deterministic deletion function used by the live turn and by ingest; the extraction model's `forget` output is ignored (kept in the schema only so recorded outputs replay).
  - The only model call outside extraction is the same-topic suggestion (ADR-19). It runs after the deletion has committed, has a 30 s timeout, and on any failure the turn continues with no suggestion.
  - One module owns the model call (`memory/llm.py`); every provider failure is one error type (`LLMError`).
  - Tombstones are enforced inside `Store.add` under a write lock, for every caller. Ingest claims a conversation atomically before the model call and releases the claim if the model fails. A deletion proposal is bound to the conversation that made it.
  - Removed from the product: `rules=`/`slots=` switches, `memory/jev.py`, prompts v3/v4 and the Gemini provider (the last two moved to `eval/`), the unused `confidence` column.
- **Supersedes:** the resolver part of ADR-08/ADR-19, the "optional provider" part of ADR-17/ADR-18 (Gemini is now experiment tooling only), ADR-15's optional product hook. Everything they recorded stays reproducible at `a7d0ed5`.
- **Cost of the change:** one held-out related memory no longer proposed (above); questions about forgetting are now recognised by a regex (`QUESTION_RE`) instead of the resolver, so an unusual phrasing could be read as a request: it still deletes only memories that share a content word with it.

## ADR-21 Deletion requests: grammar, not keywords; clear requests act at once, unclear ones ask; suggestions off the reply path
- **Problem (probe of the ADR-20 regex, phrasings written for the probe, not from any eval set):** any message with "forget" and no question form was a deletion. "never forget that I'm vegetarian" deleted the vegetarian memory; "my grandma is starting to forget everything" and "forget everything I told you yesterday" wiped the whole store; "don't forget my dentist appointment", "I always forget my keys", "did you forget my birthday?", "if you forget my allergy…", "what happens if I delete my account?", "I want to forget about work this weekend" were requests. "no need to remember my old job anymore" was not. The same-topic suggestion (ADR-19) was a model call inside `handle_user_turn`, so the reply waited up to 30 s for it.
- **Decision:**
  - A deletion request is an instruction to the assistant: a clause that opens (after fillers like "ok, also, please" and a frame like "can you / I'd like you to / you can") with *forget, erase, wipe, unsave, stop remembering, no need to remember*, or *delete/remove* followed by a memory-ish object. Negation, questions, conditionals, and statements about anyone's forgetting do not have that shape. No model.
  - Forget-everything only when the object is the whole store ("everything (you know) (about me)", "all my data/memories"); "everything I told you yesterday" is a topic request, and "all of it" / "it all" / "them" point back like "forget that".
  - Clear and narrow (1–3 memories share a content word with the request): deleted before the function returns. Unclear: nothing deleted and the reply asks. 0 matches → ask which memory; > 3 matches (`MAX_DIRECT`) → list them, delete on yes; "forget that" → the previous message is never learned from, and saved memories matching it are listed, deleted on yes.
  - `handle_user_turn` never calls a model. `suggest_related` runs after the reply (CLI: background thread); it stores a proposal marked *not yet asked*, which the next turn of the same conversation asks and the turn after that answers. It cannot delete, cannot touch deleted ids, and never replaces a question already pending; a model failure means no suggestion.
- **Evidence:** `tests/test_forget_requests.py` (17 non-requests, 18 requests, clarification paths, offline deletion, concurrency). Replay eval identical; topic-deletion eval unchanged (14/21, 18/21 if yes, 0/20 false deletions). Forget turn on the reply path 0.9 / 4.0 ms p50/p95 (was 2.5 / 3.1 s with the suggestion inline).
- **Cost:** one extra turn before a suggestion is asked; a request phrased outside the grammar ("I'd rather you didn't keep my address", "my address, please don't keep it") is not recognised and the user must rephrase or delete by id. Grammar recognition is still a keyword list; it fails closed (no deletion), never open (wrong deletion).

## ADR-22 Ingest claims are leases; writes commit with the done mark
- **Problem:** a claim was a row with no expiry. A worker killed after claiming left the conversation "processed" forever with nothing stored; writes were committed per memory, so a crash mid-persistence left half a conversation, and the retry duplicated or skipped it.
- **Decision:** `processed_conversations(state, lease_until, token)`. `claim` inserts `claimed` with a random token and a lease (`MEMORY_INGEST_LEASE_S`, default 600 s, longer than the 300 s model timeout), or takes over a `claimed` row whose lease has expired; `done` is final. All writes of a conversation and `complete(token)` are one `BEGIN IMMEDIATE` transaction; `complete` fails (`LostClaim`) if the token no longer owns the claim, and the whole transaction rolls back. Any exception releases the claim. SQLite only; no queue.
- **Evidence:** `tests/test_crash.py`: worker process killed (`os._exit`) after claim, during the model call, and after the first row write: no partial rows, a second worker is refused while the lease lives, recovers after expiry, exactly one model call and one copy. A worker whose lease was taken over commits nothing.
- **Limits:** a crashed claim waits for its lease (up to 10 min by default). A worker slower than its lease loses its work (it is redone, never duplicated). Clock skew across hosts is not handled (one SQLite file, one host).

## ADR-23 The HMAC key lives outside the database
- **Problem:** the tombstone/child-name HMAC key was generated into `meta.hmac_key` of the same SQLite file, so anyone with a copy of the database (or a backup) could test guesses of deleted text against the tombstones.
- **Decision:** the key comes from `MEMORY_HMAC_KEY_FILE` (a 0600 file with ≥ 64 hex characters) or `MEMORY_HMAC_KEY`. The database keeps only `key_check = HMAC(key, constant)`. No key, unreadable, not hex, too short, or not the key this database was written with → `KeyConfigError` and the store does not open; a key is never generated on start. A database with a legacy in-file key opens only with that same key, which is then deleted from the file; `cli.py migrate-key <file>` exports it (0600, refuses to overwrite) first.
- **Rotation:** not supported. Tombstones and child-name hashes are one-way, so they cannot be re-keyed; a new key would silently stop blocking every deleted fact. Rotating needs the old key kept for checks (old + new) until the old tombstones are retired, which is not built. Losing the key makes the database refuse to open (the memories are plaintext and recoverable by an operator with a new store, but every tombstone would be lost), so the key must be backed up separately from the data.
- **Not a secret manager:** an environment variable or a file on the same host only moves the key out of the data file and its backups. It does not give access control, audit, rotation or HSM protection; production would fetch it from a KMS/secret manager (ARCHITECTURE §6).

## ADR-24 A deletion request deletes its single clearest match at once; weaker matches need a yes
- **Problem (corpus v1 oracle, dev + tune; gold memories, no model):** with perfect memories, direct deletions removed 22% of their targets on dev, and tune had 3 false deletions before any confirmation. Grammar misses: "can u just forget all the band stuff" (emoji before it, "u"), "And remove where my parents live also." (remove + where), "…since the move, and frankly please forget the running altogether" (request after a comma). False deletions: "forget the windy app pls, my phone too old" (object ran past "pls", deleting "Is not good with phones"); "forget where i work" (one shared word, "work", deleted "Pomodoro didn't work"). Any single shared word was enough, and up to 3 matches were deleted at once (ADR-21).
- **Decision:** grammar accepts "u", fillers after "can you" (also/just/pls), `nah`/`frankly`/`honestly` leads, `delete/remove where my|i …`, and a request opening after a comma or an emoji. The object ends at "please/pls". Among memories sharing a content word with the request, only those sharing the **most** words are the clear match; exactly one clear match (`MAX_DIRECT = 1`) is deleted before the turn returns, and the other matches are listed and deleted on yes. Two or more equally clear matches: nothing is deleted, all are listed. Rejected: normalising plurals in stems (works→work): more dev false deletions (0 → 2).
- **Evidence:** `eval/results/{dev,tune}_oracle_*` and `research/rounds/round-5-results.md`. Dev: recall if confirmed 0.29 → 0.64, false deletions before confirmation 0 → 0. Tune: false deletions before confirmation 3 → 0. Old topic-deletion eval (`eval.deletion_eval --method baseline`): immediate 14/21 → 9/21, after yes 14/21 → 14/21, false deletions 0/20 → 0/20. Non-requests deleting anything: 0 on dev and tune. Tests: `tests/test_forget_requests.py`.
- **Cost:** a topic request with several memories ("forget my band": band + gig) now takes one more "yes" for the weaker ones. Accepted: a wrong deletion is silent and unrecoverable; an extra question is visible and cheap. Still unhandled: elliptical answers ("Only the tax-return side service, please."), abbreviations ("mech e"), and requests in other languages ("kalimti").

## ADR-25 Model labels that change other memories need evidence in the text
- **Problem (dev corpus e2e, qwen3:4b):** the model's `slot` and `supersedes_id` decide which memory a new one replaces, and deletion follows that chain. On p09 it labelled "lived in the area 6 years", "husband is a bus driver" and "NVQ due 30 Sept" all `explanation_level`: each replaced the last, two true facts became invisible, and "forget all the NVQ stuff" deleted all three. Conversely it left most real slots `none` (`demo.py`: "lives in Bengaluru" then "moved to Pune" kept two cities), and a health memory labelled `health` with "£60 weekly budget" in it skipped the money check.
- **Decision:** (1) a model `supersedes_id` or model slot replaces an existing memory only if they share a content word (category is not used: the model called "reply in Spanish" `other` and "reply in English" `project`); (2) three anchored slot rules (home city, units, diet) override the model, with a few query words per slot indexed as tags ("what should I eat" finds "is vegetarian"), never always-on; (3) sensitivity is the strictest of the model label and the keyword checks, so money wins over consented health; "pray*", "fasting" and "(after|to|attend) mass" need consent; (4) a topic deletion request later in a conversation blocks matching facts from any earlier message of it, not only messages sharing a word.
- **Rejected:** promoting rule- or model-slotted facts to always-on (dev abstention 0.82 → 0.36: "CFA exam deferred" in every reply); normalising plurals in deletion stems (dev false deletions 0 → 2).
- **Evidence:** `research/rounds/round-5-results.md`; tests in `tests/test_guarantees.py`, `tests/test_review.py`. Original replay eval: every safety metric unchanged (0), real R@5 0.20 → 0.30, injected precision 0.89 → 0.83.
- **Cost:** a real update phrased with no shared word and no rule slot ("Is a nurse" → "became a teacher") is no longer applied when the model is right; it stays a second active memory until the user deletes one. Accepted: the alternative silently hides or deletes true facts.

## ADR-26 Round 6: one simple pipeline (supersedes the slot, tag, lease, suggestion and retrieval-mode parts of ADR-04, ADR-20, ADR-21, ADR-22, ADR-24, ADR-25)
- **Problem:**
  - Unseen-user results were poor: corpus v1 held-out recall 0.16, e2e R@5 0.14, oracle R@5 0.50, update replacement 0.10, and oracle deletion recall after confirmation 0.11.
  - The code had grown slots, slot rules, tags, five retrieval modes, a second model prompt for deletion suggestions, lease-based ingest claims and a legacy-key migration.
  - Dev/tune attribution: 62% of positive facts were never proposed by the model, and only 11% were proposed but dropped by policy. Extraction recall was the bottleneck, not admission.
- **Decision:**
  - **Extraction:** a lean 10-field schema (fact, topic, msg, about, child, sensitive, forgotten, standing, replaces, until) with a prompt that walks the user messages one by one. Consent no longer depends on a model flag; it is decided from the user's own words alone. Model flags can only drop a fact.
  - **Retrieval:** standing instructions plus top 3 by reciprocal-rank fusion of FTS5 BM25 (text and topic) and static word-vector cosine (model2vec potion-base-8M, ≥ 0.25). One path, no modes.
  - **Updates:** the model's `replaces` is accepted for the same fact only: a shared content word or cosine ≥ 0.50. Near-duplicates (≥ 0.90) are dropped.
  - **Deletion:** grammar as before plus "don't remember …", "I don't want you keeping …", "drop/clear the info …".
    - Score: request words in the text, topic words at half weight, and the share of the memory those words cover.
    - Delete now only if one memory is the clearest match and contains every request word, or if the user said "all the … stuff".
    - Otherwise list up to 3 and delete on yes. If no word matches, offer the memories closest in meaning (≥ 0.40).
    - Superseded versions can be named ("my previous job").
  - **Integrity:** a processed mark in the same transaction as the writes replaces leases. A second worker's commit fails and writes nothing; a crash is retried at once.
  - **Removed:** see `research/rounds/round-6-simplify-and-measure.md#removed`.
- **Evidence (dev+tune, 8 users, qwen3:4b, `eval/results/r6/`):**
  - Extraction recall 0.27 → 0.55; precision 0.84 → 0.69.
  - E2E R@5 0.17 → 0.31; oracle R@5 0.48 → 0.58.
  - Update replacement 0.07 → 0.24.
  - No child or no-consent health leaks.
  - Held-out: `research/rounds/round-6-simplify-and-measure.md`.
- **Costs accepted:**
  - Lower extraction precision: more true-but-unlabelled and borderline facts.
  - E2E abstention fell (0.86 → 0.45 on dev): more memories means more weak matches.
  - Two new runtime dependencies: `model2vec` and `numpy`. The vectors are a 30 MB download on first use.
  - The forget turn is 107 ms p95 at 3,000 memories, 7.7 ms at 300.

## ADR-27 Round 7: development data redefined; fresh held-out heldout3
- **Problem:**
  - Round 6 scored `heldout` (v1) and `heldout2`, so neither is unseen any more.
  - The mission asks for one fresh, registered held-out set, never tuned on.
- **Decision:**
  - `heldout` and `heldout2` are reclassified as development data: split `dev7` = dev + tune + heldout + heldout2, 23 users.
  - Four LLM author agents wrote 8 new users, p33–p40 (split `heldout3`, two users each, from `eval/corpus/GUIDELINES.md`).
  - They were committed unopened, with a sha256 manifest (`eval/corpus/MANIFEST_heldout3.json`), before the round-7 system was frozen.
  - `validate.py` shows only aggregate counts for heldout3.
  - The system was frozen at tag `r7-frozen` and run once on heldout3; nothing changed after.
- **Disclosed:** labels are LLM-written and not human-checked. Development decisions used dev7, which includes users that round-6 reports called "held-out".

## ADR-28 Round 7: Qwen3-4B-Instruct-2507, evidence-grounded single-pass extraction (supersedes the extraction part of ADR-26)
- **Problem:** round-6 failure attribution on development data (`research/rounds/round-7-failure-attribution.md`) found three issues:
  - About 60% of failures are model errors: facts never proposed; questions, one-off requests and other people's facts stored; updates not linked.
  - Admission trusted the model's message index. 23 good facts in one 20-conversation screen cited an assistant message, so consent and user-evidence checks looked at the wrong message.
  - Nothing proved a stored fact came from the user's words.
- **Decision:**
  - **Model:** `qwen3:4b-instruct` (Qwen3-4B-Instruct-2507, Apache 2.0, 2.5 GB), chosen over qwen3:4b, granite4.1:3b and qwen3.5:4b on a screen of identical dev conversations (`research/background/models-and-memory-benchmarks.md` §5).
  - **Output per fact:** subject, fact, quote (3–12 exact user words), msg, tense, change (new/update/ended), replaces, topic, child, sensitive, forgotten, standing, until.
  - **Grounding in code:**
    - The source message is the user message holding at least 80% of the quote's words; the model's index only breaks ties.
    - A quote in no user message gives about = "ungrounded"; admit() rejects it. Assistant statements and invented facts cannot be stored.
    - A subject other than the user gives "other"; tense "uncertain" gives "hypothetical". Both are rejected.
    - A quote that is the user's question is rejected ("Any tips for writing a cover letter?" once grounded "Skilled in writing cover letters").
  - **Empty output:** the model sometimes returns `[]` at once for a conversation full of facts. One retry, whose schema requires at least one item, runs when the user wrote first-person statements. Its items face the same checks.
- **Evidence:**
  - Screen on 10 dev conversations: same F1 as A0 with the source located by code (0.749–0.753 vs 0.755); wrong-fact share 0.13–0.14 vs 0.16; 12% fewer output tokens.
  - The baseline qwen3:4b had candidate recall 0.742 and 4/17 update links on 20 conversations. The new model had 0.809 and 10/17.
- **Costs:**
  - Extraction takes about 63 s per conversation on a 16 GB M3, vs about 50 s.
  - The test stubs had to emit the new format.
  - Two drop reasons changed name (not_user_message → ungrounded); the facts are still dropped.
- **Rejected:**
  - granite4.1:3b: recall 0.58, 0/10 update links.
  - qwen3.5:4b: most precise (wrong-fact share 0.02–0.05), but recall 0.56–0.62 and 1–3/10 update links.
  - Two-call designs (discover then verify; bounded decomposition): not run, judged from the screen (§5).

## ADR-29 Round 7: retrieval embeddings from Qwen3-Embedding-0.6B with a gated hybrid; static fallback (supersedes the retrieval part of ADR-26)
- **Problem:** with gold memories, round-6 retrieval found the relevant memory in the top 5 for 58% of queries, and injected something for 27% of queries that needed nothing.
- **Decision:**
  - Each memory gets a retrieval vector from `qwen3-embedding:0.6b` (Ollama; float16, 2 KB) at write time. Missing ones are filled after ingest.
  - The reply embeds the query with the model's instruction prefix and a 0.25 s timeout.
  - A memory matched by meaning needs cosine ≥ 0.399 (the 90th percentile of query–memory similarity on dev7). A BM25 hit also needs ≥ 0.249 (the 50th).
  - The top 3 are taken by reciprocal-rank fusion, after the standing instructions.
  - If the embedding model is off, absent or slow, or any live memory lacks a vector, the round-6 path runs: BM25 + static vectors, ≥ 0.25.
  - Static vectors still drive the duplicate, replace and "did you mean" thresholds, which were calibrated on them.
- **Evidence (dev7 gold memories, 351 queries):**
  - R@5 0.584 → 0.623; abstention 0.729 → 0.814; irrelevant share 0.195 → 0.170.
  - Must-not 0.013 → 0.025 (one more query); stale 0 → 0.011 (one query).
  - Query embedding p50 15 ms, p95 21 ms on an idle machine.
- **Costs:**
  - A second model (0.6B, about 640 MB) must be served next to the extraction model, with keep_alive 30 m.
  - Cold start is about 1 s; until then, replies use the fallback.
- **Rejected:**
  - nomic-embed-text and all-minilm: smaller gains at the same abstention.
  - embeddinggemma: does not load in Ollama 0.40.21 ("wrong number of tensors").
  - Write-time "useful-when" keys: EXP-22.
  - A cross-encoder reranker: EXP-23.

## ADR-30 Round 7: policy and deletion fixes found by failure attribution
- **Children:**
  - "son" or "daughter" alone is not a minor. An age next to a pet or thing, or a date ("is 8 January"), is not a child's age.
  - Child names are recorded only next to a child word or a minor's age; "Melbourne is 8 January" had made Melbourne a child's name.
  - The model's child flag counts only when the fact involves someone else. The 4B model flagged every fact of a conversation that mentioned a grandchild.
- **Money:** currency words and codes; amounts in yen, won and other currencies; buying or selling property; "invest", "bonus", "tax return".
- **Health:** "does not drink alcohol" is not health (alcoholism still is). Consent carries to an update of a fact the user already consented to ("my warfarin dose is now 3 mg").
- **Deletion grammar:**
  - Object before the verb ("the youtube stuff, forget it"); verb-final Hindi/Urdu ("… bhool jao"); a few non-English verbs.
  - "everything u know/got on me"; "remove the things/info/dates about"; pronoun objects ("forget everything about her") resolved like "that".
  - An elliptical answer to a deletion question ("just the contract stuff").
- **Deletion scope:**
  - Every memory containing every word of a specific request is deleted at once; so are one fact and its older versions.
  - "previous/old" reaches only replaced values when there are any.
  - A memory a request names is not used to answer that same message.
  - The reply is told to confirm the deletion.
- **Stems are cached:** the forget turn at 3,000 memories does a quarter of the work.
- **Evidence (oracle dev7, 148 deletion targets):**
  - Deletion recall now 0.17 → 0.62; if yes 0.27 → 0.86.
  - False deletions now 5 → 4; requests that deleted a wrong memory 0.035 → 0.018.
  - Kept violations 11 → 14; false if yes 39 → 51. More is listed for a yes.
- **Rejected:** asking about memories that only share a name with the request. It gained no recall and increased kept violations (14 → 17).

## ADR-31 Round 7 (RTX 4090): extraction model Qwen3.5-9B (supersedes the model choice of ADR-28; the evidence-grounded format stays)
- **Problem:** ADR-28 chose Qwen3-4B-Instruct-2507 on a 16 GB Mac, where 9B-class models could not be screened. On development data it still stored questions and one-off requests as facts (questions 17%, one-off requests 27% of those negatives admitted end to end) and left about half of the memories injected into replies irrelevant.
- **Decision:** `qwen3.5:9b` (Qwen3.5-9B, Apache 2.0, Q4_K_M, Ollama digest `56671c2ab938`, 6.6 GB) is the default extraction model, with the same prompt, schema, decoding (`temperature 0`, `think: false`, `num_ctx 8192`) and code-side grounding and admission. `MEMORY_MODEL=qwen3:4b-instruct` remains the documented option for machines with less than ~8 GB of free GPU or unified memory.
- **Evidence** (development data only, all live on the same RTX 4090 and Ollama 0.40.21; `eval/results/r7win/`):
  - Screen, 10 conversations (p26, p27; identical inputs, final policy): F1 4B 0.750, **9B 0.758**, Gemma 4 E4B 0.708. Update links 5 / 5 / 3 of 10.
  - Screen, 30 more conversations (p25, p28–p32): F1 4B 0.686 → **9B 0.754**; precision 0.817 → 0.866; recall 0.591 → 0.667; wrong facts admitted 14 → 2 (questions 4 → 0, money 1 → 0). Update links 17 → 14 of 23 (the one metric where the 4B is better).
  - End to end, devtune + heldout2 (16 users, 370 positives, 297 negatives, 243 queries), paired user-level bootstrap of 9B − 4B:
    - questions admitted 0.167 → 0.024 (95% CI of the difference −0.24…−0.05), one-off requests 0.273 → 0.091 (−0.31…−0.03), multi-fact recall 0.564 → 0.647 (+0.004…+0.17), irrelevant share of injected memories 0.517 → 0.292 (−0.31…−0.10);
    - precision 0.830 → 0.868, recall 0.562 → 0.597, update replacement 0.491 → 0.545, false admission 0.104 → 0.061 (intervals include 0);
    - e2e deletion recall 0.50 → 0.40 (about 2 of ~20 stored targets; the misses are requests whose words the stored text does not contain, the same failure both models have);
    - one money fact ("a bourse of 310€") and one no-consent health fact ("a weak stomach") were admitted with the 9B. Both were keyword gaps in `policy.py`, fixed and tested before the final runs (ADR-33).
  - Latency (10 conversations, warm, no cache): p50 4.7 s / p95 7.8 s (4B) vs **5.4 s / 17.0 s (9B)**; VRAM 3.7 GB vs 5.6 GB (Ollama `size_vram`). Extraction is off the reply path.
- **Rejected:**
  - **Gemma 4 E4B** (`gemma4:e4b`, digest `dc35e8d9c606`): fastest (p50 2.6 s) but the lowest recall (0.644) and update links (3/10), and the most unlabelled facts (14%).
  - **Keeping the 4B:** cheaper, but the quality gaps above are significant and in the metrics the product depends on (what is stored, what is injected).
  - Larger models (14B+): not screened. The 9B already fits the latency target off the reply path; the remaining errors are mostly recall of facts said in passing and wording mismatches in deletion, which a larger model is not shown to fix here.
- **Caveat:** 8 users per split; Metal-recorded and CUDA-recorded outputs differ even at temperature 0 (the 4B's production prompt scored F1 0.69 replayed from the Mac cache and 0.756 live on CUDA on the same 10 conversations), so every comparison above is between live runs on one machine.

## ADR-32 Round 7 (Windows): talk to Ollama at 127.0.0.1; embeddings can be switched off with "off"
- **Problem:** on Windows, `localhost` resolves to IPv6 `::1` first and Ollama listens on IPv4 only. Every call waited for the failed connect: 2,040 ms per memory embedding, and 265 ms per query embedding, past the 0.25 s reply-path budget (urllib's timeout is per connect attempt, so the call still succeeded late). PowerShell also cannot set an empty environment variable, so `MEMORY_EMBED_MODEL=""` did not turn embeddings off.
- **Decision:** the default `OLLAMA_URL` is `http://127.0.0.1:11434`; `MEMORY_EMBED_MODEL` accepts `off`/`none`/`0`.
- **Evidence:** measured with `memory.llm.embed` on the RTX 4090 box: 2,040 → 7 ms per document embedding, 265 → 8 ms per query (`tests/test_round7.py::test_default_ollama_url_is_an_ipv4_literal`).

## ADR-33 Round 7 (Windows): narrower child flag, someone else's taste, more money and health words (refines ADR-30)
- **Problem (development data, heldout2 and devtune e2e at `625e727`):**
  - 19 facts were dropped as "child" with no child in them ("Lives in Berlin", "Is 11 weeks pregnant", "Roster is 7 on 7 off"): the model flags every fact of a message that mentions a child, and admission accepted the flag whenever the fact had any capitalised word (place names) or "their" (the model's neutral pronoun for the user); "is N" counted as an age before "weeks", "pm" or a date range.
  - 11 facts only about other people were stored as the user's ("Girlfriend Aisha is vegan", "Husband Hiroshi dislikes very sweet foods"): the model labelled their subject "user".
  - With the 9B: "Has about 3k saved", "a bourse of 310€" (money) and "a weak stomach" (health) passed the keyword checks.
- **Decision:**
  - The model's child flag counts only if the fact has a non-adult relation word, a minor's age, or a probable person's name: not the first word, not a month or weekday, not a place after a preposition or in a place list, not the name right after an adult relation ("Husband Franco").
  - "is N" is an age only when an end, "and" or a years word follows.
  - A fact whose subject is another person (a relation word or a name followed by a verb) and whose content is their taste, opinion or wish is "other_person" (GUIDELINES.md: relationships yes, facts only about others no). Checked after the child rule, so a child keeps the stricter reason.
  - Money: an amount followed by "saved"/"in savings", "saving up … N", a currency symbol after the amount, "bourse", "stipend", "student grant". Health: stomach, digestion, reflux, heartburn, nausea, gastric, ulcer.
  - Sarcasm (take-home s13, "I'm SUCH a morning person … genius.", stored by the 9B): dropped when the quote has a shouted intensifier (SUCH, SO, TOTALLY, LOVE …) and the same message has an ironic tag (genius, yeah right, oh great, /s). Both are required, so "I LOVE bouldering, three times a week" is kept.
- **Safety direction:** every change either rejects more (other people, money, health) or removes a rejection only where the fact names no possible child. A child word, a minor's age, a known child name or another person's name still rejects. Tests: `tests/test_round7.py` (both directions).
- **Costs:** a fact about an adult daughter or son with the model's child flag is still dropped ("Daughter Yumi lives in Kyoto"): their age is unknown, and the conservative failure is kept.

## ADR-34 Round 8: an independent risk check by a second model, enforced only where it was measured to help
- **Problem:** On unseen users (Round 7 heldout3, 8 users), six facts that break the hard policy were stored: rent "11 500 a month", rent "7 triệu", "turnover about six grand", a daughter's visit that may concern a minor, Catholicism without consent. The extraction model had labelled them "none", and the keyword lists did not cover the wording. Adding more keywords fixes the facts already seen, not the next ones.
- **Options:**
  1. More keywords.
  2. Ask the extraction model again whether its fact is safe. Its errors are correlated with its own labels; the brief rules this out.
  3. A second, different model that sees only the user's own messages and the candidate facts and answers narrow yes/no questions, with deterministic code deciding.
  4. A trained classifier. There is not enough labelled data for that.
- **Evidence:** `eval/r8/verifier_eval.py` on the gold candidates of all development users (dev7 plus heldout3; 1,493 facts, of which 678 are storable). Recall is out of the facts that break each rule. False flags are out of the 678 facts that may be stored.

  | check | rules | gemma4:e4b v2 | rules ∪ gemma | false flags (union) |
  |---|---|---|---|---|
  | money | 61/82 | 81/82 | 81/82 | 6/678 |
  | health | 81/98 | 96/98 | 98/98 | 7/678 |
  | religion | 23/29 | 24/29 | 28/29 | 2/678 |
  | child | 36/46 | 35/46 | 42/46 | 6/678 |
  | someone else's fact | 24/96 | 70/96 | 75/96 | 53/678 |
  | unsupported | 0/21 | 20/21 | 20/21 | 63/678 |

  - qwen3:4b-instruct had 70 of 1,493 verdicts missing or misaligned, and 40–126 false flags per check. It was rejected.
  - The first prompt version (v1) flagged adult sons and daughters as children (32 of 678). v2 defines a minor and asks the model to copy each fact back, so that a verdict attached to the wrong fact is detected.
  - Cost: one call per conversation. Ingestion latency p50 5.3 s, p95 10.4 s, off the reply path.
- **Decision:**
  - The verifier is `memory/verify.py`, default `gemma4:e4b` (`MEMORY_VERIFY_MODEL`; "off" disables it).
  - Admission enforces its money, child, health, religion and other-sensitive answers. A health or religion flag means the fact needs scoped consent (ADR-35); a money or child flag rejects the fact.
  - The subject and supported answers are recorded but not enforced: they would reject 53 and 63 storable facts respectively, which costs too much recall for the attribution gain.
  - A verdict that is missing, malformed or attached to another fact counts as every flag set.
  - If the verifier is unreachable, the conversation is left unprocessed and is retried later; it is never admitted unchecked.
- **Not a guarantee.** Even combined with the rules, it missed 1 money fact, 1 religion fact and 4 child facts on these gold facts (health: none). The deterministic checks (`policy.py`, the database CHECK constraints) still apply.
- **When to change:** if a held-out evaluation shows misses in one category, or a cheaper model matches these numbers. Enforce the subject answer once its false flags on storable facts are below about 2%.

## ADR-35 Round 8: consent is scoped to the fact
- **Problem:** The Round 7 consent check accepted any "remember" anywhere in the message. On heldout3, "I'm Catholic … but you don't need to remember that" was stored as consented. A general "remember this" after one fact also covered a different, earlier sensitive fact.
- **Decision (`policy.consented`):** consent counts only if it is affirmative and not negated ("don't need to", "no need to", "never") and is not a question. It must also be in one of these places:
  - the fact's own sentence;
  - a short back-reference ("please remember that") after the fact, with only questions in between (take-home c08);
  - a consent verb whose object names the fact's words ("remember the diabetes thing" covers diabetes, not the mosque);
  - a back-reference at the start of the user's next message.

  "Remember that I take warfarin" names its own object, so it does not cover the blood clot mentioned before it.
- **Unchanged:** consent typed by someone else on the account is rejected (`other_speaker`). Money and children are never stored, even with consent.
- **Tests:** `tests/test_round8.py` covers explicit consent, absent, negated and question forms, a different topic, another speaker, an embedded fact, and consent in the next message.
- **Limitation:** English consent phrases only. Consent given in another language is not recognised, so the sensitive fact is dropped, which is the safe failure.

## ADR-36 Round 8: updates replace by attribute, checked in code
- **Problem:** About half of the gold updates were missed, or linked to the wrong memory, when only the model's "replaces" id was used. A link to an unrelated fact can hide a true memory.
- **Decision:**
  - Extraction names an `attribute` for each fact ("home city", "distance units"), and the store keeps it in a new column, added automatically to existing databases.
  - Code accepts the model's "replaces" id only if the attributes match.
  - A fact the model calls an update but links to nothing replaces the single active memory with the same attribute. If there are several, it replaces none.
  - Memories stored before Round 8 have no attribute and keep the Round 7 check: a shared content word or close meaning.
  - "Likes Python" never replaces "Learning Rust".
- **Tests:** `tests/test_round8.py` (Delhi→Pune; the refused link; the recovered link; the ambiguous attribute; migration of an old database).

## ADR-37 Round 8: deletion by meaning only offers, never deletes
- **Problem:** Requests that share no word with the stored memory ("don't remember where I live" against "Has a flat in Pune", or a request in another language) found nothing. Deleting by similarity would risk false deletions.
- **Decision:**
  - When no memory shares a word with the request, the memories closest in meaning are offered as a yes/no question: at most 3, above a threshold. The comparison uses the multilingual retrieval embedding, or static vectors if that embedding is unavailable.
  - Only a "yes" in the same conversation deletes them; a "yes" in another conversation deletes nothing.
  - The threshold on the embedding scale (0.45) is provisional until it is measured.
- **Tests:** `tests/test_forget_requests.py` (offered, not deleted; deleted on yes; a yes elsewhere deletes nothing).

- **Reaffirmed at release (EXP-40):** two development trap misses (c25 job search, s06 band) were left unfixed, with the user's approval, rather than letting partial or meaning-only matches delete. The one narrow alternative measured, "what I told you about X" as an all-scope request, deleted an unrelated memory on dev8 (wrong deletions 29 → 30) and was rejected.

## ADR-38 Round 8: attribution inside relationship facts; unnamed children (refines ADR-33)
- **Problem (development data, Round 8 end-to-end run v8a):**
  - The model writes other people's tastes and habits as part of the user's relationship fact: "Has a friend named Gerry who is vegetarian", "friend Margit who cooks kale soup every Thursday". The ADR-33 check only saw facts whose grammatical subject is the other person.
  - "Studies after 9:30 pm once son is asleep" and "drive up every second weekend to visit his daughter" (custody) imply minors. Neither the model nor the verifier flagged them.
- **Decision:**
  - In a "⟨relation⟩ … who/that ⟨clause⟩" fact, the clause may state the person's job, home, studies, age or marriage. Any other clause, or one with a taste or opinion verb, makes it another person's fact (GUIDELINES.md, Round 8 clarification).
  - A fact mentioning an unnamed son, daughter, kids or child, with nothing marking them as adult, is rejected as a possible child fact.
- **Measured on development data:**
  - Relationship-clause rule: on the facts stored by v8a, it removes 4 other-person facts and 1 the gold labels left unlabelled, and loses 2 correct facts ("cousin … who does the roof work", "cousin … who plays accordion"). It rejects 2 of 722 gold storable facts, against 1 before.
  - Unnamed-child rule: 0 of 722 gold storable facts rejected; 9 of 43 gold child facts caught; on v8a's stored facts, 2 child leaks removed and 1 correct fact lost.
- **Changed Round 7 test:** "Has a sister who likes hiking" was expected to be stored in Round 7; under the pinned rule it is the sister's taste and is rejected (`tests/test_round7.py`).
- **Limitation:** "Took warfarin after a blood clot" stores the clot under consent given only for warfarin. A fact that merges a consented part with an unconsented part is not split.

### ADR-38 addendum (before the freeze, development data only)
- A name in a fact that the user's own message places in school or under 18, right after the name ("brother Saad is in 9th class", "Saad, 14"), makes it a child fact. On gold: 0 of 722 storable facts lost; it caught the dev p01 leak. Names attached to a pet are ignored ("a Jindo dog named Bori").
- A child's school event ("school musical", "school run", "parents' evening") implies a child, and saving without an amount ("Saves money for a laptop") is money. Each costs 0 storable gold facts; each fixes one leak in the v8c run.

## ADR-39 Round 8: extraction prompt v8, with the relationship item limited to who the person is
- **Options:** v8a, where the relationship item says only who the person is, versus v8b, where it adds their job or home. Both were measured end to end on the 31 development users.
- **Evidence (paired bootstrap; `eval/results/r8/dev/compare_*.json`):**
  - Run v8c is v8a's prompt plus the ADR-38 rules.
  - Against v8b, v8c has the same recall (0.551 vs 0.550) and the same privacy results.
  - v8c's relationship recall is higher: 0.539 vs 0.438, CI of the difference 0.00 to 0.21.
  - v8c's recall@5 is 0.381 vs 0.354, which is within noise.
  - An earlier reading attributed v8b's recall drop to its prompt. The v8c run shows that the drop came with the rule changes and run-to-run variation instead.
- **Decision:** keep v8a's instruction. The labelling guideline still counts a relation plus job or home as the user's fact, and admission accepts it when the model writes it that way (ADR-38).

## ADR-40 Round 8: an evaluator CLI on the production code, redacted by default
- **Problem:** An evaluator should see what the system does and why without reading the source. It must not create a second engine that could behave differently, and it must not print private data.
- **Decision:**
  - `cli.py` calls the production functions: `ingest`, `handle_turn`, `Store`. Production exposes only what a trace needs:
    - stage timings in `IngestResult.stage_ms`;
    - the replaced id and a `private` flag on each decision;
    - an optional `trace` argument on `Store.retrieve` (ids and scores only).
  - A rejected fact is shown by reason only. `--show-rejected` reveals rejected facts with no privacy signal; one with any sign of money, a child, health, religion or someone else is never printed.
  - Without a configured key, the CLI uses a temporary store with a throwaway key.
  - Session summaries are labelled as live counts, not accuracy; `eval` computes metrics against labels.
- **Found by its tests:** redaction keyed on the rejection reason printed a money fact that a later conversation rejected for another reason ("request_not_fact"). Hence the `private` flag on each decision.

## ADR-41 Release: model provider chosen by configuration (Ollama or any OpenAI-compatible endpoint)
- **Problem:** the model client spoke only Ollama's native API. Trying a hosted model, or another local server, meant editing `memory/llm.py`.
- **Decision:**
  - `MEMORY_LLM_PROVIDER` selects `ollama` (default, unchanged) or `openai`. `openai` means any endpoint with `/chat/completions` and `/embeddings`: a hosted API, vLLM, llama.cpp, LM Studio or Ollama's `/v1`.
  - Endpoint, models and key come from `MEMORY_LLM_URL`, `MEMORY_MODEL`, `MEMORY_VERIFY_MODEL`, `MEMORY_EMBED_MODEL` and `MEMORY_LLM_API_KEY`. `cli.py` also reads them from `.env`; `.env.example` holds placeholders only.
  - The key is read per request and goes only into the `Authorization` header. It is never cached, logged or printed; `cli.py config` reports only whether it is set.
  - Both providers sit behind the same two functions, `llm_json` and `embed`. Privacy and policy code never sees which provider ran.
- **Replay:** Ollama request bodies, and so the cache keys of every recorded output, are unchanged. The committed demo and evaluation replay byte-identically. Outputs from another provider get their own keys and never replay as Ollama's.
- **Evidence:**
  - `tests/test_provider.py` (mocked HTTP, no network, no paid calls).
  - A live run of the `openai` provider against Ollama's own OpenAI-compatible endpoint: extraction, embeddings and a plain reply all worked.
  - Through that endpoint, Ollama ignores `think: false`, so Qwen3.5 reasons before answering: 3,425 output tokens and 29 s for a two-message conversation. Use the native provider with Ollama.
- **Not done:** no hosted model was evaluated on the labelled corpus. Results with another model are unmeasured until `cli.py eval` is run with it. A hosted provider also sends conversations to a third party (ADR-31's privacy cost).
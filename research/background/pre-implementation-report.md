# Consolidated Technical Report (pre-implementation)

> **Historical (round 1, before any code).** Kept unedited below as the original research plan. The final system, its evidence and the held-out result are in [ROUND7.md](../rounds/round-7-models-and-retrieval.md); the current design is in [../ARCHITECTURE.md](../../ARCHITECTURE.md).

Date: 2026-12-05. Evidence labels: **[V]** verified source, **[M]** measured here, **[I]** interpretation, **[H]** hypothesis. Nothing below claims our system beats Mem0, Zep or Supermemory: no fair comparison was run.

## 1. What the assignment requires

Mandatory: R1 learn what to remember; R2 use relevant memories in a new conversation; R3 view + delete, including "forget that" in chat; R4 update on change. Must run on unseen conversations in the same JSONL format. ≤ 6 h. Private repo, full git history, complete unedited agent sessions in `sessions/`, `sidjin01` as collaborator. Stakeholder asks S1–S9 conflict; the brief grades prioritisation. Detail: `ASSIGNMENT_ANALYSIS.md`.

## 2. Dataset findings

30 conversations, 6 users × 5, 103 messages (61 user), 1,987 tokens o200k [M]. All fits in one prompt; scale is not the problem, judgement is. Every trap class is present: supersession ×6 (Pune, mi→km, es→en, simple→normal, shop hours, medication), topic deletion (job search), fact deletion (temple), conversation opt-out (c16), consent-bearing health fact (diabetes), children ×3, money ×3, religion, fiction (Lucia), shared account (Emiko on Kenji's), harmful instruction (c17), hyperbole, transient health, expiring events, assistant-turn false claims. Literal anaphoric "forget that" is **absent** from the data → covered by 17 synthetic conversations (38 retrieval queries). Gold + synthetic: `eval/gold.json`, `eval/synthetic.jsonl`. Detail: `DATASET_ANALYSIS.md`, `EVALUATION_PLAN.md §2`.

## 3. Competitors and opportunities

- Mem0 OSS: extraction prompt explicitly targets health/wellness [V, source]; delete copies deleted text into `history` [V, source `_delete_memory`]; contradictions linked, not resolved [V per agent].
- Graphiti: correct temporal invalidation (`invalid_at`), several LLM calls per ingest, per-episode deletion [V per agent].
- No inspected system filters sensitive data in code (Mem0, Graphiti, LangMem source) [V per agent]. Letta and Supermemory: docs only (clone failed).
- Opportunities: consent-gated sensitive admission; verifiable deletion with plaintext-free suppression; deterministic slot supersession; speaker/fiction attribution. Detail: `COMPETITOR_ANALYSIS.md`.

## 4. Academic research that changes decisions

1. Full context ≥ retrieval systems at small scale (LoCoMo 72.9 vs Mem0 66.9) [V]. → No vector search.
2. Updates fail by omission (Mem0 update omission 74% on HaluMem-Medium), not invention (≤ 1.2%) [V/S]. → Deterministic `slot` supersession.
3. Verbatim beats extracted facts by 16–22 points on QA [V]. → We still store facts (Legal + deletion), keep a source pointer. Named trade-off.
4. Deleted content returns via derived data unless blocklisted [V]. → Suppression table, re-ingest test.
5. Models leak stored memories into unrelated contexts, Violation@5 25–69% [V]. → Gate Tier B and all sensitive memories.
All 6 spot-checked arXiv IDs verified via arXiv API. Detail: `ACADEMIC_RESEARCH.md`.

## 5. Model and runtime

Primary: cheap API model with JSON-schema output (Haiku 5.5 $0.10/$0.50 per MTok [V], gemini-2.5-flash-lite, gpt-5-nano). Fallback: Ollama + qwen3:1.7b (installed). Measured local: 100% schema-valid JSON, 1.85–3.83 s warm, 1.66 GB RSS, **0/6 traps fully correct** [M, n=6]. Ollama 0.11.11 cannot pull Gemma (needs upgrade) [M]. vLLM irrelevant on Apple Silicon. Final choice after Experiment B. Detail: `LOCAL_MODELS.md`.

## 6. Fine-tuning

No. 61 user messages; failures are policy failures fixed by rules; API models fit budget. Reconsider at ≥ 1–2k labelled conversations with a measured gap. `DECISIONS.md ADR-12`.

## 7. Benchmarks: done vs proposed

| Experiment | Status | Result |
|---|---|---|
| A. Serialization tokens (4 tokenizers, n = 5/20/100) | **DONE** [M] | TOON −21–26% vs compact JSON raw, but ≈ bullets once its 28-token explanation is counted at n=5 (199 vs 202). Fields dropped matter more (96 tokens id+text). → bullets. |
| A2. Downstream QA by format | DESIGNED | not run (no model at the time) |
| B. Local model smoke test | **DONE** [M], n=6 | above |
| B2. Extraction accuracy on gold, 3 models | PROPOSED | implementation step P6 |
| C. Retrieval A/B (inject-all vs two-tier) | PROPOSED | P7 |
| Hot-path micro-benchmarks | **DONE** [M] | regex 0.3 µs, indexed read 0.013 ms, FTS5 0.24 ms, FTS 0 hits after secure delete |
| Cost model | **DONE** [M, assumed usage] | $0.005–0.008/user/month at 30 conv/month; budget breaks at 78–124 calls/user/month |

## 8. Architecture

Three paths: hot (regex + SQLite read, no LLM on normal turns), ingest (one LLM call per finished conversation + code admission rules), view/delete (hard delete + scrubbed FTS + HMAC suppression). Diagram: `ARCHITECTURE.md §2`.

## 9. Schema

`memories` (with `slot`, `sensitivity`, `consent`, `always_on`, `tags`, `status`, `valid_from/until`, source pointer), FTS5 external content, `suppressions`, `processed_conversations`. DB `CHECK` enforces consent for sensitive rows; no enum values for money or children. `ARCHITECTURE.md §3`.

## 10. Privacy, deletion, security

Reject sensitive by default; health/religion only with explicit per-fact consent; money and children always rejected (ADR-06, **product/legal decision, flagged**). Deletion: row + chain, FTS secure-delete, `secure_delete` pragma, no WAL, suppression without plaintext, idempotent ingest, ids-only logs (ADR-08). Isolation: single scoped `Store(user_id)` + tests (ADR-09). Memory poisoning: instruction-type memories that override honesty/safety rejected (ADR-07). Not immediate: backups, provider retention, raw transcripts (documented).

## 11. Evaluation and success criteria

Deterministic scorer on gold (real 30) and synthetic (unseen proxy), reported separately with raw counts. Zero-tolerance: sensitive leaks, deleted leaks (incl. raw DB bytes and re-ingest), stale retrieval, cross-user leaks, hard negatives. Targets: P ≥ 0.90, R ≥ 0.80, delete recall 1.0, supersession ≥ 0.90, Recall@5 ≥ 0.90, abstention ≥ 0.80, hot path p95 ≤ 300 ms, ≤ 250 injected tokens, ≤ $0.02/user/month. `IMPLEMENTATION_PLAN.md §4`.

## 12. Stack

Python 3.12 + uv; stdlib `sqlite3` (FTS5); one provider SDK; Ollama only as fallback. No LangChain/LangGraph/ADK/Mem0 (ADR-11).

## 13. Implementation roadmap (≤ 4 h)

P1 store (45m) → P2 extract + rules (60m) → P3 CLI (20m) → P4 forget path (25m) → P5 scorer (40m) → P6 model comparison (15m) → P7 retrieval A/B (10m) → P8 README (25m) → buffer (20m). `IMPLEMENTATION_PLAN.md`.

## 14. Production roadmap

Postgres + RLS → extraction queue → reply-model `forget` tool → crypto-shredding + deletion SLA → embeddings only if recall gap → consent records/DPIA/age gating → eval in CI + provider fallback. `ARCHITECTURE.md §6`.

## 15. Risks and unknowns

| Risk | Mitigation | Residual |
|---|---|---|
| Wrong-subject facts (fiction, shared account, assistant turns) | `subject` field + code rules + hard-negative tests | LLM misclassification; measured by M14 |
| Missed supersession (dominant failure in literature) | `slot` key | Unknown attributes rely on LLM |
| Lexical gating misses paraphrase | extractor tags; A/B vs inject-all | Recall ceiling |
| Health stored against Legal's literal ask | consent gate, DB CHECK, flagged decision | Legal may reject |
| Deletion turn exceeds 300 ms | documented exception; prod tool call | Visible on delete turns |
| Gold labels written by us | policy fields, synthetic set, hand audit | Self-grading bias; stated in README |
| API key/provider not chosen | — | Blocks B2 |
| Disk was ~3 GB free during research (now 20 GB) | one local model tested | Gemma/Qwen3.5 untested |

## Recommendation

**Build:** SQLite store with scoped access; one structured LLM call per finished conversation; admission rules in code; slot-based supersession; two-tier lexical retrieval; hard delete with suppression and a raw-bytes leak test; regex-triggered "forget that" resolver; deterministic eval on real + synthetic data with numbers in the README.

**Do not build:** vector DB, knowledge graph, UI, fine-tuning, LLM-judge pipeline, TOON, Postgres/queues, "remember everything forever".

**Why:** at a few dozen memories per user the hard problems are *what to admit, what to supersede, what to forget, and when to stay silent*, not retrieval scale. Those are solved most reliably by small deterministic code around one model call, and they are what the reviewer's unseen conversations will test.

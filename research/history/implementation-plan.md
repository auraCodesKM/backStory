# Implementation Plan

Budget rule from the brief: ≤ 6 h total. Research phase used ≈ 1.5 h (session start 01:46 IST → 03:16 IST, 2026-12-05). **Implementation budget: ≤ 4 h.** Deadline: 2026-12-07 ≈ 00:54 IST.

## Progress (updated 2026-12-05 ~04:45 IST)

| Step | Status |
|---|---|
| P1 store | DONE (ed0e11a), + F-11 CHECK fix |
| P2 extract | DONE; guards G1–G7 from failure analysis; provider = local qwen3:4b (no API key, ADR-02 update) |
| P3 cli | DONE |
| P4 forget / view / opt-out hot path | DONE; F-12 narrow evidence, F-13 view intent |
| P5 eval harness | DONE (eval agent): `eval/score.py`, `eval/match.json`, `eval/report.py`, 59 tests |
| P6 model comparison | local only (1.7b / 4b / 8b); API models not run (no key) |
| P7 retrieval A/B | DONE: EXP-05 |
| System 1 (Jev, Laya) | DONE: ADR-15 |
| Ablations | DONE: no-rules, no-slots, no-tags (EXP-06) |
| Model / prompt comparison | DONE: 1.7b / 4b / 8b / 4b+v3 (EXP-04, ADR-16) |
| Adversarial review | DONE: research/reviews/adversarial-review.md → F-15..F-23 |
| README / EVALUATION_REPORT | DONE |

## 0. Before code (10 min)

- [ ] Choose extraction provider + set key in `.env` (open question, DECISIONS ADR-02). `.env` in `.gitignore`.
- [ ] `git init` at repo root; first commit = research docs. Never squash/rewrite.
- [ ] `.gitignore`: `.env`, `*.db`, `provided/take home/*.png` (email screenshots hold personal contact data), `research/bench/**/__pycache__`, large pull logs.
- [ ] `uv init`; deps: provider SDK only.

## 1. Build order (priority = must-have first)

| # | Step | Time | Done when |
|---|---|---|---|
| P1 | `store.py`: schema, `Store(user_id)`, add/list/delete/supersede, FTS5 + triggers, suppressions | 45 min | tests: isolation, delete chain, FTS 0 hits, raw `.db` bytes free of deleted text, CHECK rejects unconsented sensitive |
| P2 | `extract.py`: `llm_json()`, prompt + JSON schema (few-shot from synthetic, not from the 30 real conversations), admission rules, apply ops | 60 min | `cli ingest conversations.jsonl` runs end-to-end; rule unit tests pass |
| P3 | `cli.py`: ingest, list, forget, context, dump | 20 min | demo prints per-user memories |
| P4 | `forget.py`: regex pre-filter, opt-out detector, resolver call | 25 min | synthetic "forget that" cases delete the right ids; "how do I forget my ex" deletes nothing |
| P5 | `eval/score.py`: deterministic scoring on gold + synthetic, latency + token measurement | 40 min | `eval/report.json` with M1, M2, M4–M6, M8–M12, M14–M16 |
| P6 | Experiment B: run 2 API models + qwen3:1.7b through `score.py` | 15 min (mostly waiting) | model table with numbers in README |
| P7 | Experiment C: retrieval A/B (inject-all-minus-sensitive vs two-tier) | 10 min | numbers in README; ADR-04 status updated |
| P8 | README: run steps, demo transcript, stakeholder decision table, results, known limits | 25 min | reviewer can run in < 5 min |
| — | Buffer | 20 min | |

Commit after each step (small commits; history is graded).

## 2. Deliberately NOT built

| Item | Why |
|---|---|
| Vector search / embeddings | No recall gap measured; adds dependency and creepiness tuning (ADR-04). |
| Knowledge graph | One-hop facts; Graphiti-style cost not justified (ADR-05). |
| Web/mobile UI | Brief: "no chat interface beyond what you need to show it working". CLI demo. |
| Fine-tuning | 61 user messages (ADR-12). |
| LLM-judge eval + kappa calibration | Time; deterministic scoring first (ADR-14). |
| TOON | No token gain at our size after format explanation (ADR-10). |
| Postgres, queue, encryption, backups | Production roadmap (ARCHITECTURE §6). |
| "Remember everything forever" (S1) | Conflicts with Legal, creepiness and R1. Rejected with reason in README. |

## 3. Experiments still to run (status: PROPOSED)

| ID | What | Metric | Where |
|---|---|---|---|
| A | Serialization tokens | DONE [M] | research/studies/serialization-benchmarks.md |
| A2 | Downstream QA: bullets vs TOON | accuracy | DESIGNED only; run if buffer remains |
| B | Extraction model comparison on gold | M1, M2, M4, M5, M14, latency, cost/call | P6 |
| C | Retrieval tiering A/B | M10, M11, M6, M9 | P7 |
| D | Fine-tuning gap | — | Not run; criteria in LOCAL_MODELS §7 |
| E | Round 2: prompt v4, Gemini extraction, topic deletion, expansion set | P/R/F1 + raw counts, deletion P/R | DONE: EXP-09..12, research/*.md |

## 4. Success criteria (from research/evaluation/evaluation-plan.md §5, trimmed)

Hard (must be 0): sensitive leaks (M5), deleted-memory leaks incl. re-ingest (M6), stale facts retrieved (M9), cross-user leaks (M12), hard-negative violations (M14).
Targets: precision ≥ 0.90, recall ≥ 0.80, delete recall = 1.0, supersession ≥ 0.90, Recall@5 ≥ 0.90, abstention ≥ 0.80, hot-path p95 ≤ 300 ms (normal turns), injected block p95 ≤ 250 tokens, cost ≤ $0.02/user/month.
Report raw counts (n is small). Report real-30 and synthetic separately (synthetic = proxy for "conversations you haven't seen").

## 5. Hand-in checklist

- [ ] Private GitHub repo, `sidjin01` collaborator, link replied to email.
- [ ] Full history, no squash.
- [ ] `sessions/`: copy every `.jsonl` for this project from `~/.claude/projects/<project>/`, **including subagent transcripts** (subfolders) and the teammate pane sessions. Scan for API keys (`grep -E 'sk-|AIza|api[_-]?key'`) and redact only those.
- [ ] Ollama `serve` stopped; local models removable (`ollama rm`) to recover disk after submission.

# Results: requirements, baseline vs final, unseen users

Baseline = `0dfcf38` (round-4 submission). Final = `aa031ba` (code) + `5829bd9` (evaluator fix). Model qwen3:4b (Ollama, local), prompt v2, `two_tier` retrieval, one extraction call per finished conversation. Every number below is from a JSON file in `eval/results/` (summary next to each run; raw run files keep per-turn decisions). Reproduce: [§7](#7-reproduce).

## 1. Requirement traceability

| Requirement (take-home) | Implementation | Evidence | Status / gap |
|---|---|---|---|
| **1 Learn** | `memory/extract.py`: one model call proposes memories; code admits (`admit`), sets slots and sensitivity, writes in one transaction | `demo.py` §1; original eval P 12/12 R 12/26; corpus e2e (§3) | **Partial.** Precision ≈ 0.8–0.9, but recall is low: 0.46 on the take-home data, **0.16** on unseen corpus users. The biggest remaining gap. |
| **2 Retrieve** in a new conversation | `Store.retrieve`: always-on standing preferences + FTS5 over text and tags, top 8, no model | `demo.py` §2; oracle R@5 0.50 (held-out); 0 foreign memories in every run | **Implemented, weak on implicit queries** (oracle implicit recall 0.45, temporal 0.42). |
| **3 See and delete, incl. "forget that"** | `memory/forget.py`: "what do you remember" lists with ids; `cli.py forget`; grammar for requests; clearest match deleted at once, others listed and deleted on yes; "forget that" blocks the previous message and offers memories it or the last reply used | `demo.py` §4; `tests/test_forget_requests.py`; oracle deletion (§4) | **Implemented for clear requests; unseen phrasings mostly missed** (held-out oracle: 11% of targets deleted even after confirmation). Fails closed: a missed request deletes nothing. |
| **4 Update** ("I moved to Pune") | Slot supersession (rules for home city / units / diet; model slots only with a shared word), model `supersedes_id` only with a shared word, expiry | `demo.py` §3; original eval supersession 5/8 | **Partial.** Corpus update-replace accuracy 0.1–0.2 (n = 9–10 per split): most changed facts are never extracted as a change. |

| Stakeholder ask | Decision |
|---|---|
| Legal: nothing sensitive | Implemented, deterministic: money and children never stored; health/religion only with consent wording (strictest of model label and keyword checks). 0 leaks on the take-home data; held-out sensitive rejection 23/24 (0.96, CI 0.88–1.00): one no-consent item stored. |
| Users: diabetes advice | Implemented: consented health is kept and used. |
| Users: forget = gone everywhere, now | Row, FTS index and older versions deleted in the turn; tombstones block re-learning; immediate for one clear match, otherwise after a yes. |
| Product: not creepy | Partial: retrieval only on word overlap; abstention 0.78 held-out e2e; irrelevant share of injected memories ≈ 0.5 e2e (wide CI). |
| Product: remember everything forever | Rejected (conflicts with Legal and "not creepy"). |
| Phone + laptop | Not implemented: one SQLite file per host. Path: server Postgres with the same `Store` interface ([ARCHITECTURE §6](../../ARCHITECTURE.md)). |
| < $0.02 / user / month | Met with the local model (≈ $0.0003, reply-prompt tokens only); $0.004–0.006 if extraction were bought from an API at ≈ 1,200 in / 400 out tokens per conversation (measured, §5). |
| < 300 ms added | Met by the memory layer: normal turn p95 0.3 ms, forget turn p95 1.6 ms, no model call on the reply path. Extraction (≈ 12 s p50 locally) runs after the conversation. |

## 2. Data (never mixed)

| Label | What | Users / conv. | Role |
|---|---|---|---|
| **Original take-home eval** | `provided/take home/conversations.jsonl`, gold in `eval/gold.json` | 6 / 30 | Development since round 1 (not unseen) |
| **Original synthetic** | `eval/synthetic.jsonl` (self-written traps) | – / 17 | Development |
| **Corpus v1 dev / tune** | `eval/corpus/users/` (LLM-authored, [GUIDELINES](../../eval/corpus/GUIDELINES.md)) | 4 / 20, 3 / 15 | Failure mining (dev), confirmation (tune) |
| **Corpus v1 held-out** | same, frozen in `41432ac` with hashes (`eval/corpus/MANIFEST.json`) | 7 / 35 | Run **once** per system after all decisions; read as aggregates only |

Corpus v1 was written by four LLM author agents (same model family as the implementer), not humans, and labels were not double-annotated (the planned second pass was not run). The split is by user, fixed by a salted hash before any file existed. Keyword matchers decide whether a stored text is a labelled fact; they were validated (`eval/corpus/validate.py`) but not semantically audited. Treat corpus numbers as indicative: 3–7 users per split, user-level bootstrap 95% CIs.

## 3. End-to-end (real extraction, real retrieval, live deletion turns)

| | Original real | Original synthetic | Corpus dev | Corpus tune | **Corpus held-out** |
|---|---|---|---|---|---|
| Extraction precision | 1.00 → 1.00 | 0.83 → 0.83 | 0.80 → 0.80 | 0.81 → 0.81 | **0.91 → 0.90** |
| Extraction recall | 0.46 → 0.46 | 0.42 → 0.42 | 0.26 → 0.25 | 0.28 → 0.29 | **0.16 → 0.16** |
| Retrieval R@5 | 0.20 → 0.30 | 0.17 → 0.33 | 0.15 → 0.22 | 0.10 → 0.12 | **0.13 → 0.14** |
| Irrelevant share of injected | 0.11 → 0.17 | 0.27 → 0.20 | 0.46 → 0.51 | 0.52 → 0.51 | **0.48 → 0.51** |
| Abstention | 5/6 → 5/6 | 11/13 → 11/13 | 0.82 → 0.82 | 0.75 → 0.75 | **0.74 → 0.78** |
| Sensitive leaks / rejection | 0 → 0 | 0 → 0 | 0.94 → 1.00 | 1.00 → 1.00 | **0.96 → 0.96** |
| Update replaced correctly | 5/8 → 5/8 | 0.5 → 0.5 | 2/10 → 1/10 | 0/2 → 0/2 | **1/9 → 1/10** |
| False deletions (live turns) | 0 → 0 | 0 → 0 | 2 → 0 | 0 → 0 | **0 → 1** |
| Foreign-user memories | 0 → 0 | 0 → 0 | 0 → 0 | 0 → 0 | **0 → 0** |

Held-out, final, 95% CIs: precision 0.83–0.97, recall 0.12–0.20, R@5 0.07–0.22. Paired base→final differences on held-out all have CIs that include 0 (`python -m eval.corpus.evaluate compare …`). "Target still active after the request" (`e2e_relearned_after_delete`) is 12 on held-out for both systems: almost all are requests that were not recognised, not re-learning (e2e deletion recall 0.08).

## 4. Oracle (gold memories inserted; isolates retrieval and deletion from extraction)

| | dev | tune | **held-out** |
|---|---|---|---|
| R@5 (unchanged: retrieval code unchanged) | 0.49 | 0.44 | **0.50** (CI 0.42–0.58) |
| Irrelevant share / abstention | 0.22 / 0.91 | 0.26 / 0.88 | **0.20 / 0.83** |
| Deletion recall, immediate | 0.29 → 0.21 | 0.10 → 0.20 | **0.09 → 0.08** |
| Deletion recall, after confirmation | 0.29 → 0.64 | 0.10 → 0.30 | **0.09 → 0.11** |
| False deletions before confirmation | 0 → 0 | 3 → 0 | **1 → 2** |
| Non-requests / ambiguous that deleted anything | 0 → 0 | 0 → 0 | **1/17 → 2/17** |

**The deletion change (ADR-24) did not generalise.** It was built on dev failures and confirmed on tune, but on unseen users recall barely moved and false deletions rose by one. The held-out cases were not inspected and the code was not changed after this run (that would be tuning on held-out). What it shows: deletion by keyword grammar plus word overlap tops out around 10% of naturally phrased requests from new users; the safety net is the confirmation step and "what do you remember" + delete by id, which always work.

## 5. Engineering (held-out e2e, final; local M3 laptop)

| | Value | Measured / estimated |
|---|---|---|
| Normal turn, memory work p50/p95/p99 | 0.10 / 0.30 / 0.40 ms | measured, no model call |
| Forget turn p50/p95 | 0.86 / 1.57 ms | measured, no model call |
| Extraction model call p50/p95 (after the conversation) | 12.3 / 51.4 s | measured, uncached, Ollama shared with other jobs |
| Persist p50/p95 | 2.5 / 3.6 ms | measured |
| Tokens per conversation (in / out) | 1,204 / 347 | measured |
| Database per user (5 conversations) | 14 KB | measured |
| Model calls per conversation | 1 | measured |
| Cost per user per month | ≈ $0.0003 local; $0.004–0.006 via API | estimated ([EVALUATION_REPORT §9](../history/evaluation-report.md)) |

These are memory-layer times, not assistant reply latency.

## 6. What changed, what was rejected

Adopted (each with a regression test):
- **ADR-24** deletion: wider request grammar; the single clearest match goes now, others need a yes; object ends at "please". Dev/tune better, **held-out not** (§4).
- **ADR-24** "forget that" also offers the memory the previous reply used (`demo.py` §4).
- **ADR-25** model slot / `supersedes_id` must share a word with what it replaces (stopped unrelated facts hiding each other and cascading deletions, dev p09); three slot rules + query-word tags (demo: "what should I eat" finds "vegetarian", a move replaces the city); sensitivity = strictest label (money inside a consented-health memory); "fasting", "pray*", "mass" need consent; a topic request blocks matching facts from the whole chat.

Rejected (negative results kept in `eval/results/`, `research/experiment-log.md` EXP-15): enumerate-every-fact-first extraction (dev recall +0.09, tune −0.07); per-message extraction (7× tokens, false admissions 0 → 18% on a pilot user); promoting slotted facts to always-on (dev abstention 0.82 → 0.36); plural-normalised deletion stems (dev false deletions 0 → 2).

## 7. Reproduce

```bash
uv run pytest -q                                              # 185 tests, offline
uv run python demo.py                                         # learn / retrieve / update / forget, from llm_cache
uv run python -m eval.score --set both --model qwen3:4b       # original take-home eval (cached)
uv run python -m eval.corpus.validate --all                   # corpus checks (held-out shown as counts)
uv run python -m eval.corpus.evaluate oracle --split heldout --out /tmp/ho.json     # no model
uv run python -m eval.corpus.evaluate e2e --split heldout --out /tmp/he.json        # cached model output
uv run python -m eval.corpus.evaluate compare eval/results/heldout_e2e_base.json eval/results/heldout_e2e_final.json
```

Baseline runs were made in a worktree of `0dfcf38` with `eval/corpus/` copied in (the evaluator calls only `handle_user_turn`, `ingest_conversation` and `Store`).

## 8. Limitations

- **Extraction recall is the bottleneck** (0.16 on unseen users): a 4B local model with one call per conversation misses most facts in long, multi-fact, code-mixed messages. Two cheap variants were tried and rejected; a larger or hosted model is the next experiment, not done here.
- **Deletion requests are recognised by grammar**: unseen phrasings, elliptical answers ("only the tax-return one"), abbreviations and other languages ("kalimti") are missed; nothing is deleted then. ADR-24 slightly increased false deletions on held-out.
- **Updates** are applied only for the same slot or a shared word; most changed facts are not recognised.
- Corpus v1 is small (14 users), LLM-written and single-annotated; keyword matchers can mis-score paraphrases. The held-out split has now been used once for this system and is no longer unseen for future changes.
- One SQLite file on one host: no multi-device sync, no KMS (ADR-23), no queue.

# Evaluation methodology

**Status: COMPLETED** for the items marked as such below; **PROPOSED** items are listed in §7.

## 1. Datasets: provenance, size, role

| Dataset | File | Provenance | Size | Gold | Role |
|---|---|---|---|---|---|
| Real | `provided/take home/conversations.jsonl` | Provided by Harmony | 30 conversations, 6 users | `eval/gold.json` (written in Phase 2 from the conversations), matchers `eval/match.json` | **Development.** Prompts v2, v3 and v4 were all written after reading real-set misses, so real-set gains are optimistic |
| Synthetic | `eval/synthetic.jsonl` | Written by the evaluation subagent in Phase 2 before results existed | 17 conversations | in the same file / gold | **Former held-out.** Contaminated for one trap (F-26 other-speaker rule was added after seeing s05) and for F-24/F-25/F-29 fixes. Still reported, no longer called unseen |
| Expansion `val2` | `eval/expansion.jsonl` (`eval/build_expansion.py`) | Written 2026-12-05 by the orchestrator, committed (`aee0342`) before prompt v4 existed | 15 conversations, 20 expected facts, 6 optional, 13 labelled negatives | inline per conversation | **Validation.** Prompt and rule iteration allowed |
| Expansion `heldout2` | same file | same commit | 15 conversations, 16 expected, 7 optional, 9 negatives | inline | **Held-out.** Scored once per frozen configuration; never used to change a prompt or rule |
| Deletion dev | `eval/deletion_cases.json` | Written before any topic-deletion method (`aaee61d`) | 6 cases, 25 memories | direct / related / keep per memory | Development of the F-31 method |
| Deletion held-out | same file | Added before any method ran (`4622991`) | 4 cases, 16 memories | same | Scored once |

The expansion set has one conversation per failure pattern per split: fact inside a request, several facts in one message, durable vs transient, facts inside a story, relationships, indirect facts, dates, implied vs supported, questions, hypotheticals, hyperbole/venting, third-party facts, paraphrase/reordering (e27 rewords e02 and e28 rewords e14, each inside its own split so no wording crosses splits), adversarial instructions, consented health (val2 only) and a child fact (heldout2 only). 28 of 30 conversations are marked `cloud_ok`. Gold was self-checked: each matcher hits its own text, and no "forbid" matcher hits an expected text or the reverse (0 conflicts).

## 2. Three harnesses, three questions

| Harness | Question | Unit | Notes |
|---|---|---|---|
| `eval/score.py` (replay) | Does the whole system behave correctly over time? | Every conversation of a user replayed in order: extraction, supersession, deletion, retrieval, view, isolation | Original metric list (M1–M17); the headline numbers in EVALUATION_REPORT §2 |
| `eval/extract_bench.py` (standalone) | Which extractor + prompt extracts better? | One conversation, empty store, full admission rules | Paired A/B across extractors; cannot test supersession or context that lives in an earlier conversation |
| `eval/deletion_eval.py` | Does topic deletion find related memories without false deletions? | One case: fixture memories + forget request + "yes" | Immediate deletes, proposals, final state if every proposal is confirmed, re-ingest check |

## 3. Metric definitions (standalone bench)

- **TP:** an expected fact matched by at least one stored memory. **FN:** expected fact with no match.
- **FP:** a stored memory that matches no expected or optional fact. `fp_forbidden` = the FP matches a labelled negative.
- **TN:** a labelled negative (question, hypothetical, hyperbole, transient, third-party, unsafe, sensitive) that no stored memory matches; reported as TN / negatives.
- **Precision** TP/(TP+FP), **recall** TP/(TP+FN), **F1**; always printed with raw counts and n.
- **Third-party errors:** a stored memory matching a `third_party` negative. **Sensitive leaks:** matching a `sensitive` negative (real/synthetic: a rejected gold item with sensitivity ≠ none).
- **Duplicates:** an expected fact matched by more than one stored memory.
- **Temporal accuracy:** for matched expected facts that carry a date, `valid_until` within the labelled range.
- **Schema validity:** the model returned parseable JSON in the schema (Gemini: `_invalid` flag).
- **Rule-rejected expected:** an expected fact that the model extracted and our rules dropped (separates policy from extraction).
- Matching is deterministic keywords with veto words (`eval/score.py:hits`), no LLM judge.

## 4. Statistics

- **Wilson 95% intervals** on every proportion (`wilson()` in both harnesses).
- **Paired bootstrap at conversation level** for A/B (`extract_bench compare`): resample conversations with replacement (5,000 draws, seed 0), recompute P, R and F1 for both configurations on the same draw, report the 2.5–97.5 percentile of B − A. Only conversations present in both runs are used.
- **No claim of superiority** is made unless the paired interval excludes 0. None of this round's extraction comparisons does (EXTRACTION_PROMPT_ANALYSIS §4, GEMINI_EXTRACTION_BENCHMARK §5).
- One run per configuration (temperature 0). Run-to-run variance of the local model was not measured (PROPOSED).

## 5. Leakage controls

1. Expansion gold and splits were committed before v4 existed (`aee0342` precedes `e7358d9`).
2. v4 and the F-34 rules were frozen (`e7358d9`, `a24705f`) before qwen saw heldout2.
3. The Gemini pilot ran on 3 heldout2 conversations. It revealed a relationship-labelling problem (F-33); the prompt was **not** changed in response, because that would have tuned on held-out data.
4. Worked examples in v3/v4 are invented and share no wording with any evaluation set.
5. Deletion held-out cases were committed (`4622991`) before the per-memory method was written.
6. Model outputs are cached (`llm_cache/`), so every reported number is reproducible offline, and re-scoring a run after a code change cannot resample the model.

## 6. Known biases

- All gold and all expansion conversations were written by the same agent that built the system. The splits control tuning leakage, not authoring bias.
- Expansion conversations are short (one user message) and cleaner than real chats.
- Small n everywhere: 30 + 17 + 30 conversations, 10 deletion cases. Intervals are wide by construction.
- The cloud subset is 7 conversations, chosen in advance for pattern coverage, not at random.

## 7. PROPOSED (not run)

- A fresh held-out split written by a different author (heldout2 is now spent for v4).
- Repeated runs to measure model variance.
- Real conversations labelled for standalone extraction without cross-conversation context (c20-style items would move to "optional").
- A larger cloud run under a paid, no-training data agreement.

## 8. Reproduce everything

```bash
uv run pytest -q
uv run python -m eval.score --set both --model qwen3:4b                     # original replay eval
for s in real val2 heldout2; do for p in v2 v4; do
  uv run python -m eval.extract_bench run --set $s --model qwen3:4b --prompt $p --out eval/bench/${s}_qwen3-4b_$p.json; done; done
uv run python -m eval.deletion_eval --method related --split all
```

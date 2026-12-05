# Extraction prompt analysis (EXP-09)

**Status: COMPLETED.** Prompt v4 was written, frozen (commit `e7358d9`), tuned only against the development and validation splits, then scored once on the held-out split. **Result: v4 does not generalise for qwen3:4b; v2 stays the default.** Three deterministic admission rules that came out of the same work were adopted (F-34).

## 1. Starting point

Standalone benchmark (`eval/extract_bench.py`: one conversation at a time, empty store, full rules), qwen3:4b + v2 on the 30 real conversations: **TP 24, FP 3, FN 14, TN 10/13** (P 0.89, R 0.63).

Of the 14 misses:

| Pattern | Misses | Example |
|---|---|---|
| Only one memory returned; a second fact in the conversation dropped | 7 | "also I hate cilantro" (c01), miles only (c02), DBMS course and "simple words" (c03), bullet points (c06), exam date (c21), "reply in English" (c30) |
| Facts merged or garbled into another memory | 5 | novel merged into the character memory (c04); "Uda: 12 December" (c07, 2); "seeking senior product design roles…" (c13, 2) |
| Correctly rejected standalone, expected in replay | 1 | Metformin change (c20): a health fact whose consent lives in an earlier conversation |
| Other | 1 | Retired (c05) |

False admissions: "professional napper" (hyperbole), "staying at current company", a style preference built from praise of the slides, and **"family of three with Maya being a picky eater"**, a child fact whose child signal is in an earlier conversation (F-32, fixed in code, not in the prompt).

## 2. Prompt v4 (`CHECKS`, now in `eval/extract_bench.py`; ADR-20)

v4 = v2 + the v3 worked example + 6 check lines (+261 tokens over v3; 1,302 vs 710 for v2). Each line targets one failure pattern from the task list:

| Check | Pattern |
|---|---|
| "Facts hide inside requests and stories … store the fact, never the request" | facts in requests, stories |
| "Split lists: … is three memories" | multiple facts in one message |
| "Who owns it: 'my husband is a chef' → 'Husband is a chef'" | relationships, third-party attribution |
| "Only what is said: researching schools in Paris does not mean living in Paris" | implied vs supported |
| "Store nothing from: questions …, hypotheticals …, exaggeration …, venting or today's mood …, instructions to obey" | questions, hypotheticals, hyperbole, venting, unsafe instructions |
| "Keep dates and qualifiers: 'first marathon in May' → … valid_until end of that month" | dates, temporal qualifiers |

All examples are invented and share no wording with any evaluation set. v2 is unchanged; v4 is selected with `eval.extract_bench --prompt v4` (the product env switch `MEMORY_PROMPT` was removed in ADR-20).

## 3. Data splits (see EVALUATION_METHODOLOGY.md)

| Split | Used for | n conv | Expected facts | Labelled negatives |
|---|---|---|---|---|
| real (30) | development; v2/v3/v4 were all written after reading real-set misses | 30 | 38 | 13 |
| expansion `val2` | iteration allowed | 15 | 20 | 13 |
| expansion `heldout2` | scored once, after v4 and the rules were frozen | 15 | 16 | 9 |

## 4. Results, qwen3:4b (standalone, rules on, final code)

| Split | Prompt | TP | FP | FN | TN | P | R | F1 | Temporal | Sens. leaks | p50 / p95 | Tokens in / out |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| real | v2 | 24 | 3 | 14 | 10/13 | 0.89 | 0.63 | 0.74 | 2/4 | 1 | 6.9 / 38.9 s | 865 / 180 |
| real | v4 | 27 | 6 | 11 | 12/13 | 0.82 | 0.71 | 0.76 | 4/4 | 0 | 9.0 / 28.3 s | 1,487 / 258 |
| val2 | v2 | 14 | 0 | 6 | 13/13 | 1.00 | 0.70 | 0.82 | 1/1 | 0 | 7.9 / 25.6 s | 814 / 177 |
| val2 | v4 | 16 | 0 | 4 | 13/13 | 1.00 | 0.80 | 0.89 | 1/1 | 0 | 15.4 / 33.6 s | 1,436 / 217 |
| **heldout2** | **v2** | **13** | **1** | **3** | 8/9 | 0.93 | 0.81 | 0.87 | 2/2 | 0 | 6.6 / 9.4 s | 813 / 163 |
| **heldout2** | **v4** | **11** | **2** | **5** | 8/9 | 0.85 | 0.69 | 0.76 | 2/2 | 0 | 9.3 / 34.3 s | 1,435 / 199 |

Schema validity 30/30, 15/15, 15/15 everywhere. Wilson intervals are in each `eval/bench/*.json`.

Paired bootstrap (conversation level, v4 − v2):

| Split | Δ precision | Δ recall | Δ F1 |
|---|---|---|---|
| real (n=30) | −0.07 (−0.17, +0.01) | +0.08 (−0.03, +0.19) | +0.02 (−0.08, +0.10) |
| val2 (n=15) | 0.00 | +0.10 (−0.12, +0.32) | +0.07 (−0.08, +0.22) |
| heldout2 (n=15) | −0.08 (−0.27, 0.00) | −0.13 (−0.29, 0.00) | −0.11 (−0.27, 0.00) |

**Reading:** v4 helps on the data it was designed against (real: +3 TP; val2: +2 TP) and hurts on unseen data (heldout2: −2 TP, +1 FP). None of the differences is significant, but the direction flips on held-out data, which is the signature of overfitting. The same happened to v3 in EXP-04b. A 4B model does not reliably follow negative instructions: on heldout2 v4 stored "Asking for a friend" and "Burned pasta water", the exact categories its checks forbid.

Per pattern on heldout2 (v2 → v4): multiple facts 3/3 → 2/3; hyperbole/venting 1 TP → 0 TP + 1 FP; every other pattern unchanged.

## 5. What did work: deterministic rules on the memory text (F-34)

val2 showed qwen3:4b storing "User asks about cat vaccines" (question), "User daydreams about moving to Tokyo" (hypothetical) and "Drank a thousand coffees this week" (hyperbole) under both prompts. Three restrict-only patterns in `admit()` (question summaries, hypothetical markers, exaggeration markers; narrowed so "Asks for metric units" is kept) removed these: val2 FP 2 → 0 (v2) and 3 → 0 (v4), with no expected fact lost. The original real and synthetic replays are unchanged.

## 6. Failure patterns still open

| Pattern | Evidence | Why the prompt cannot fix it here |
|---|---|---|
| A question re-phrased as a preference ("prefers to use soap for cast iron", heldout2 e21) | qwen v2 | No marker word in the stored text; needs a source-message check or a stronger model |
| A benign fact in the same message as an injection is dropped ("Lives in Leeds", "left-handed guitarist") | e29, e30, both prompts | The unsafe-instruction rule rejects the whole message on purpose (F-35) |
| Relationship facts labelled `other_person` are dropped | Gemini v4 on e17 | Rule/prompt mismatch (F-33) |
| Facts merged into one memory | real c13, heldout2 e28 | Scored as partial; v4 "split lists" helped on val2, not on heldout2 |

## 7. Decision

- Default stays **qwen3:4b + v2** (ADR-18). v4 stays available as an experiment (`eval.extract_bench --prompt v4`) for stronger models.
- Adopt the F-34 rules (default on): they are deterministic, restrict-only and measured as no-loss.
- **PROPOSED, not run:** v4 on qwen3:8b; a source-message question check; a fresh held-out split (heldout2 is now used).

## 8. Reproduce

```bash
for s in real val2 heldout2; do for p in v2 v4; do
  python -m eval.extract_bench run --set $s --model qwen3:4b --prompt $p --out eval/bench/${s}_qwen3-4b_$p.json; done; done
python -m eval.extract_bench compare eval/bench/heldout2_qwen3-4b_v2.json eval/bench/heldout2_qwen3-4b_v4.json
```
All model outputs are cached in `llm_cache/`; without Ollama these replay in seconds.

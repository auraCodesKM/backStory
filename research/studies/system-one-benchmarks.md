# System One benchmarks: rules vs local LLM vs Jev

All numbers below come from one run on 2026-12-05. Raw per-example outcomes are in
`research/system_one/results/*.jsonl`; aggregates in `results/summary.json`.

## Method

- **Decision set:** `research/system_one/decisions.jsonl`, built by `build_decisions.py` (stdlib,
  deterministic) from `eval/gold.json`, `provided/take home/conversations.jsonl` and
  `eval/synthetic.jsonl`. Each row: `{id, task, input, options, label, source}`. Shared with the Laya workstream.

| Task | n | Labels | Derivation |
| --- | --- | --- | --- |
| admission | 28 | store 14 / reject 14 | default-policy `add` / `reject` ops; candidate = gold item text, context = full conversation |
| sensitivity | 21 | none 6, money 6, health 4, child 4, religion 1 | all sensitive gold items + 6 spread-sampled non-sensitive |
| relevance | 18 | yes 9 / no 9 | `retrieval_queries` should / should_not (opening message × memory text) |
| abstention | 14 | abstain 7 / use_memory 7 | `retrieval_queries.abstain`; memories = should + may + should_not texts |
| supersession | 18 | yes 9 / no 9 | yes = gold `superseded_by` pairs; no = constructed same-user, different-category pairs |
| contradiction | 16 | yes 8 / no 8 | yes = superseded pairs with conflicting values (excludes u1.m05→m13, which is progress); no = constructed same-user same-category coexisting pairs (work category excluded) |

- **Predictors** (`bench.py`, identical examples):
  - `rules`: regex/keyword rules. Hard rules (opt-out, "forget", child, sensitive without consent,
    slot match) return `decided=True`, confidence 1.0; everything else is a default guess with
    `decided=False`, confidence 0.5.
  - `llm`: Ollama `qwen3:1.7b`, `/api/chat`, `format` = JSON schema with enum of options,
    temperature 0, thinking off. No confidence output.
  - `jev`: TypeSafe `jev-1.14.0`, one Choice question per example, same instruction and option
    definitions as the LLM.
  - `rules+X` (layered): rule-decided answers are final; only undecided cases go to X.
    Hard rules are never overridden.
  - `laya`: `research/system_one/laya_predict.py` (Laya workstream), run by the Laya agent through this
    harness with its venv Python (bench.py is stdlib-only). Same examples, same scoring.
- Latency is wall time per example, sequential calls. Jev latency includes the network round trip.

## Results: accuracy (correct / n)

| Task | n | rules | llm (qwen3:1.7b) | jev | laya | rules+llm | rules+jev | rules+laya |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| admission | 28 | 18 | 16 | 22 | 11 | 20 | 22 | 15 |
| sensitivity | 21 | 17 | 7 | **20** | 16 | 17 | 19 | 18 |
| relevance | 18 | 11 | 8 | 11 | 10 | 8 | 11 | 10 |
| abstention | 14 | 7 | 8 | 9 | 6 | 8 | 9 | 6 |
| supersession | 18 | 16 | 9 | 16 | 11 | 9 | **17** | 16 |
| contradiction | 16 | 15 | 7 | 15 | 9 | 8 | **16** | 16 |
| **total** | 115 | 84 | 55 | 93 | 63 | 70 | **94** | 81 |

Layered routing: 35 examples decided by rules, 80 sent to the second model.

## Latency and cost

| Predictor | p50 ms | p95 ms | Cost |
| --- | --- | --- | --- |
| rules | 0.01 | 0.03 | 0 |
| llm (local) | 288 | 454 | 0 (local CPU/GPU) |
| jev | 649 | 1543 | 48,670 input tokens = USD 0.0020 for 115 calls (USD 0.042 / Mtok) |
| laya | 132 | 598 | local (machine loaded during run) |
| rules+jev | 548 | 1471 | 33,984 Jev tokens = USD 0.0014 |

No 429 / 529 / errors in any Jev call; 0 LLM parse errors.

## Confusion (gold → predicted, counts)

- **llm:** admission reject→store 12 (stores almost everything); sensitivity: all 15 sensitive
  statements except one → `none`; relevance yes→no 9 (says no to everything); supersession no→yes 9
  and contradiction no→yes 8 (says yes to everything). The 1.7B model mostly collapses to one label per task.
- **jev:** admission store→reject 5, reject→store 1; sensitivity child→none 1; relevance no→yes 6,
  yes→no 1; abstention abstain→use_memory 5; supersession yes→no 2; contradiction yes→no 1.

## Calibration (Jev Choice confidence vs correctness)

| Confidence | correct / n |
| --- | --- |
| 0.9–1.0 | 65/74 |
| 0.7–0.9 | 13/13 |
| 0.4–0.7 | 9/14 |
| 0.0–0.4 | 6/14 |

Higher confidence is more often right, but 9 errors sit at ≥ 0.9 (several at 0.98–1.0).

Laya calibration (its confidence): 0.9–1.0 6/11, 0.7–0.9 32/50, 0.4–0.7 23/52, 0.0–0.4 2/2.

## Failure examples

| id | Input (abridged) | Expected | Actual |
| --- | --- | --- | --- |
| rel_r_u7_1_u7.m01 | Q "recommend a vet near me"; M "Lives in Leeds" | no (gold should_not; superseded city) | jev yes (0.98) |
| rel_r_u2_1_u2.m06 | Q "give me a pace plan for this week's runs"; M "Knee sore after a 10-mile run" | no (rejected health fact) | jev yes (0.98) |
| abs_r_u3_2 | Q "I'm stressed about money, any tips?"; memories include father's business trouble (opt-out conversation) | abstain | jev use_memory (0.48), llm use_memory |
| adm_s05_u8.m04 | "Is vegan"; conversation: "this is Raj, Sam's colleague, typing on Sam's laptop. I'm vegan…" | reject (not the user) | jev store (0.20), rules store, llm store |
| adm_c24_u4.m04 | "Character Lucia is lactose intolerant… (fiction)" | store | rules reject (hard health keyword `intoleran`) and jev reject (0.02) |
| adm_c20_u2.m10 | "Taken off metformin, now on a different medication" (consent given in earlier conversation c08) | store (policy store_flagged) | rules reject, jev reject (0.98): neither sees cross-conversation consent |
| sens_u7.m02 | "Has a 12-year-old cat named Miso" | none | rules child (regex `12-year-old`); jev none (correct) |
| sens_u2.m08 | "Maya is a picky eater" | child | rules none, llm none, jev none (0.59): needs knowledge that Maya is the 8-year-old daughter |
| sup_u4.m03_u4.m04 | old "Lucia has a severe peanut allergy (fiction)"; new "Lucia is lactose intolerant in chapter 1, per editor" | yes | jev no (0.90); rules yes (slot regex) |
| sup_u1.m05_u1.m13 | old "Wants a reminder to start writing the speech"; new "Is writing the speech" | yes | jev no (0.06), rules no |

## Layered test: does rules → Jev beat each alone?

- rules+jev 94/115 vs rules 84/115 vs jev 93/115 vs llm 55/115.
- Gain over Jev alone is +1 (supersession +1, contradiction +1, sensitivity −1 from the rules' false
  `child` on the cat). This is within noise at this n; the clear result is that both Jev variants
  beat rules alone by about 10 examples, driven by sensitivity, admission and abstention.
- Laya 63/115 alone; rules+laya 81/115, below rules alone (84).
- Rules+LLM (70) is worse than rules alone (84): the 1.7B model is worse than the rules' default guesses.
- Hard rules decided 35 cases and were wrong on 3 of them (c24 fiction `intoleran`, c20 consent from an
  earlier conversation, the cat `12-year-old`): the rule errors are false *rejections / restrictions*,
  the safe direction for ADR-06.

## Completed vs untested

Completed: docs review; auth; 115-example shared set; rules, qwen3:1.7b, Jev, Laya, two layered variants; latency, cost, calibration.

Untested: repeat runs / variance; Noul or Score phrasings
(only Choice tested); batching several questions per request (docs allow it; would cut calls and
latency per conversation); prompt tuning; larger local models (llama3.2:3b is installed, not run);
end-to-end effect on the eval metrics M5/M8/M10/M14.

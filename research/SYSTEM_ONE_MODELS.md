# System One models for Harmony decision points

Question: does a "System One" typed-decision model improve any decision point in the memory layer
(admission, sensitivity classification, retrieval relevance, supersession, contradiction, abstention)?
Measurements are in `SYSTEM_ONE_BENCHMARKS.md`. Hard rules (consent, children, opt-out, deletion
suppression) stay in code under every option discussed here (ADR-06, ADR-07, ADR-08).

## Jev (TypeSafe)

### What the official docs say (read 2026-12-05 from docs.typesafe.ai)

| Topic | Fact | Source |
| --- | --- | --- |
| Endpoint | `POST https://api.typesafe.ai/v1/systemone`, `Authorization: Bearer <key>` | `/api.md` (OpenAPI 0.2.0) |
| Request | `{model, state, questions: {name: Question}}`; `state` is a string, object or array; any number of questions per request, all answered in parallel against the same state | `/api.md`, `/models.md` |
| Operations (question types) | **Noul** (probability of yes, `noul: 0.98`, no separate confidence), **Choice** (`choice`, `confidence`, `probabilities` over named criteria), **Score** (ordered levels; `score` = probability-weighted level, `confidence`, `legend`, `probabilities`), **Box** (image localisation, Jev 1.14 only, needs `TypeSafe-Danger-Zone-Images` header) | `/api.md`, `/primitives/*.md` |
| Confidence | Choice: rescaled top probability, 0 = even split, 1 = certain. Score: based on mean distance from the modal level. Noul: use the probability itself; suggested starting thresholds 0.7 yes / 0.3 no, middle band to review | `/confidence.md`, `/primitives/noul.md` |
| Models | `jev-1.14.0` (from 2026-10-14) and `jev-1.13.0`; aliases such as `jev-latest` | `/models.md` |
| Price | USD 0.042 per million input tokens (USD 42 per billion); output tokens free | `/models.md` |
| Context | 64k tokens per request, 32k per question; 262k with `TypeSafe-Danger-Zone-Long-Context: true`. Docs warn of "context rot": unrelated state lowers accuracy | `/models.md`, `/model-jaggedness.md` |
| Rate limits | Per organisation, tokens/s and requests/s, shown in the developer console; `429` / `529` → exponential backoff | `/models.md`, `/api/errors.md` |
| Request limits | Body ≤ 32 MiB, UTF-8 JSON, nesting ≤ 64 | `/api/errors.md` |
| Latency claims | The docs describe the models as "fast"; no numeric latency figure was found | UNVERIFIED (no number in docs) |
| Our org's actual rate limit | Not read (console not accessed) | UNVERIFIED |

### What we measured

Auth: one minimal Noul call succeeded (`jev-1.14.0`, HTTP 200). No 429 or 5xx in 116 calls.

Integration used: one Choice question per example, `state` = the example's text fields as a JSON
object, criteria = the option labels with one-line definitions (`research/system_one/bench.py`, `Q`).
The same instruction text was given to the local LLM baseline.

Headline (n = 115, single run, see the benchmarks file for per-task tables):

- Jev alone: 93/115 correct. Rules alone: 84/115. Local qwen3:1.7b: 55/115.
- Rules first, Jev only on rule-undecided cases: 94/115; 35 cases decided by rules, 80 sent to Jev.
- Jev is strongest where the decision is semantic classification of one short statement:
  sensitivity 20/21, supersession 16/18, contradiction 15/16.
- Jev is weak where the decision is about appropriateness rather than topic: relevance 11/18
  (6 of 9 "should not surface" memories marked relevant, e.g. "Lives in Leeds" for "recommend a vet
  near me" at confidence 0.98) and abstention 9/14 (5 of 7 "should abstain" cases used memory).
  This is the creepiness risk ADR-04 is built to avoid, so Jev should not be the retrieval gate as
  prompted here.
- Calibration: answers with confidence ≥ 0.9 were right 65/74; 0.7–0.9 right 13/13; below 0.4 right
  6/14. High confidence still contained 9 errors, including several at ≥ 0.98, so confidence alone
  cannot authorise a hard action.
- Latency (network, sequential, from this machine): p50 649 ms, p95 1543 ms per call. Local qwen3:1.7b:
  p50 288 ms, p95 454 ms. Neither fits inside a per-turn S8 budget as an extra blocking call.
- Cost: 48,670 input tokens for 115 calls (about 423 tokens per call) = USD 0.0020 at list price.

### Where it could fit (recommendation)

1. **Sensitivity classification as a second check after extraction.** Jev 20/21 against the
   extractor's own `sensitivity` field. Use it only to *add* restriction (if Jev says health/money/
   religion/child with probability ≥ threshold, apply the hard rule); never to relax one. This keeps
   ADR-06/07 deterministic: Jev can only route a candidate *into* a hard rule, not out of it.
2. **Supersession / contradiction check for free-text slots** (ADR-05 trade-off: unforeseen attributes
   fall back to LLM `supersedes_id` only). Jev could flag a missed supersession for review. n = 18
   and 16 is small; validate on more pairs first.
3. **Not for retrieval relevance or abstention** in the form tested. Keep lexical gating + tiers.
4. **Not as the admission decider.** Admission 22/28 with 5 false rejects (fiction, shared account,
   event) and 1 false store (a colleague's diet typed on the user's laptop). The extraction call
   already reads the whole conversation; a second model on the same input adds latency without a
   clear win.

All of this is ingest-time (offline), so latency is acceptable there; nothing here goes on the reply path.

### Limits of this evidence

Single run, n = 115 with 14–28 per task; no repeat runs, so run-to-run variance of Jev and the LLM is
untested. Prompts were written once and not tuned per model. The rules baseline was written by
someone who had read the gold data, so it is optimistic. Labels for "contradiction: no" and
"supersession: no" are constructed pairs, not gold annotations.

## Laya

Full record: `system_one/laya.md`. Summary (verified by the Laya agent; reviewed by the orchestrator):

- **What it is:** `github.com/NandhaKishorM/laya`, PyPI `laya` 0.5.12, by a third party ("Embedding Space"). It is **not** a TypeSafe product; TypeSafe documentation lists only Jev. It describes itself as Jev-compatible (same choice/score/noul question format).
- **Licence:** Apache-2.0 (GitHub and Hugging Face weights).
- **Weights:** encoder `convaiinnovations/laya`, 421M parameters, 843 MB safetensors. Default "vega" engine uses a Qwen3.5-0.8B reader, ~1.6 GB.
- **Runs on the M3 16 GB:** yes. uv venv, about 5 minutes, no CUDA, RSS 0.7–1.6 GB.
- **Measured (115 identical examples):** encoder 63/115, vega 64/115, rules→Laya 81/115. Rules alone 84/115, Jev 93/115. Latency (machine shared with other jobs): p50 50–132 ms, p95 122–598 ms (encoder). Confidence ≥ 0.9 correct 6/11.
- **Failure pattern:** vega picks one option almost always (admission → store 26/28; relevance → yes 18/18).
- **Untested hypothesis:** fine-tuning on our labels (`agent.fit`) may close the gap. Our labelled set (115) is too small to test it without leakage.
- **Decision:** not adopted.

## Orchestrator review and decision (ADR-15)

- Jev is the only System 1 candidate that beats the deterministic rules on the shared set (93 vs 84 of 115). The gain is concentrated in sensitivity (20 vs 17 of 21) and admission (22 vs 18 of 28).
- Caveats accepted from the benchmark: one run; rules were written after reading the gold data (flatters rules); the sensitivity set has only 6 non-sensitive examples, so false positives on hard negatives are under-tested. Orchestrator probe: Jev labels "Novel character Lucia is lactose intolerant" as `health` (0.91) — the fiction trap. Integration therefore skips Jev on fiction-marked text.
- Relevance/abstention: Jev marked 6 of 9 "should not surface" memories relevant (e.g. "Lives in Leeds" for "recommend a vet near me", 0.98). Rejected for retrieval: it would make the assistant creepier, and it adds ~650 ms p50 to the hot path (S8).
- Confidence ≥ 0.9 was wrong 9 times out of 74, so confidence cannot authorise hard actions (delete, consent, admission).
- **Adopted narrowly:** optional restrict-only sensitivity second check at ingest (`memory/jev.py`, `MEMORY_SENSITIVITY_CHECK=jev`). Off the hot path. It can only raise a memory to a sensitive class. End-to-end effect measured in EXP-08.
- **Privacy cost:** the check sends candidate memory text to a further third party (TypeSafe). Production use needs a DPA and retention terms; that is why it is off by default.


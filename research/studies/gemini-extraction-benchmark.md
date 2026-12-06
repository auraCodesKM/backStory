# Gemini extraction benchmark (EXP-10)

**Status: COMPLETED** for the five configurations below, on a restricted cloud subset (n = 7 conversations).
Larger cloud runs are **PROPOSED** only; they were not run, to protect the free-tier quota.

## 1. Question

Does a stronger cloud extractor (Gemini Flash / Flash-Lite) improve memory extraction enough to justify sending conversation text to a third party, with the same deterministic admission rules behind it?

## 2. Models actually available (not assumed)

`models.list` on the project's key (request 1 of 40, 2026-12-05) returned these text Flash models among others: `gemini-2.5-flash`, `gemini-2.5-flash-lite`, `gemini-3-flash-preview`, `gemini-3.1-flash-lite`, `gemini-3.5-flash`, `gemini-3.5-flash-lite`, `gemini-3.6-flash`, `gemini-3.7-flash`, `gemini-3.8-flash`, `gemini-flash-latest`, `gemini-flash-lite-latest`.

| Role | Model ID | Why | Thinking |
|---|---|---|---|
| Flash | `gemini-3.8-flash` | Newest Flash text model listed; the pricing page lists a free tier for it | `thinkingLevel: low` (the thinking docs: `minimal` is not supported on 3.8 Flash) |
| Flash-Lite | `gemini-3.5-flash-lite` | Newest Flash-Lite text model listed (3.8 Flash-Lite exists only as TTS); free tier listed | `thinkingLevel: minimal` |

Docs read 2026-12-05 (ai.google.dev redirects to aistudio.google.com/docs): rate-limits, thinking, pricing, structured-output. The rate-limit page does not list per-model free-tier quotas (it points to AI Studio), so **remaining Google-side quota is not observable through the API**. All 22 generate calls succeeded without billing enabled; no 429 was returned.

## 3. Budget (hard caps in `eval/gemini.py`, formerly `memory/gemini.py`; persisted ledger `research/gemini/ledger.json`)

| | Cap | Used | Remaining |
|---|---|---|---|
| Requests (every attempt, incl. retries and the model list) | 40 | **23** | 17 |
| Input tokens (from `usageMetadata.promptTokenCount`) | 30,000 | **26,757** | 3,243 |
| Output tokens (candidates + thoughts) | 8,000 | **4,678** | 3,322 |

- 23 requests = 1 `models.list` + 21 successful `generateContent` + 1 HTTP 503 (`UNAVAILABLE`, "high demand"), retried once after 4 s backoff.
- Before each request the code checks `used + estimate ≤ cap` (estimate = o200k count × 1.25 + 10; the sum of estimates was 32,854, actual 26,757, so estimates ran ~23% high, as intended).
- `maxOutputTokens` 700 per call; single turn; no tools, no search grounding; temperature 0; JSON schema output (`responseSchema`).
- Pilot: 3 conversations (Flash, v4), checked for schema validity (3/3) and token use before expanding. Pilot responses were cached and reused, never re-sent.
- Every response is cached in `llm_cache/gemini-*`; re-scoring is free. The final re-score ran with `GEMINI_MAX_REQUESTS=23`, so any cache miss would have raised instead of calling the API.

## 4. Privacy restriction (ADR-17)

Google's pricing page marks free-tier content as "used to improve our products". So:

- **Only invented, non-sensitive conversations were sent:** 7 conversations from the frozen `heldout2` split of `eval/expansion.jsonl` (invented people; `cloud_ok: true`; no health, money, religion or children): `e13, e14, e17, e21, e22, e23, e24`. The subset was chosen before any call to cover 4 positive patterns (fact in request, multiple facts, relationships, plus a date) and 4 negative ones (question, hypothetical, hyperbole, third party).
- **No real conversation was sent.** A 3-conversation real subset (`REAL_CLOUD` in `eval/extract_bench.py`) is defined but was not run (budget).
- A local guard refuses any text that trips the health / money / religion / child detectors before a request is built (`PrivacyRefused`; never counted, never sent). Sensitive-data detection, deletion and cross-user tests stay local.
- The key is read from `.env` (gitignored) or the environment, sent only in the `x-goog-api-key` header, never logged; error bodies are truncated to Google's status and message.

## 5. Results (paired: identical 7 conversations, standalone extraction, full admission rules)

TP = expected fact stored; FP = stored memory matching no expected/optional fact; FN = expected fact missing; TN = labelled negative (question, hypothetical, hyperbole, third-party fact) not stored, out of 5 negatives.

| # | Extractor + prompt | TP | FP | FN | TN | P (Wilson 95%) | R (Wilson 95%) | F1 | Schema valid | p50 / p95 latency | Tokens in / out per conv |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | qwen3:4b + v2 (production default) | 6 | 1 | 1 | 4/5 | 0.86 (0.49–0.97) | 0.86 (0.49–0.97) | 0.86 | 7/7 | 7.4 s / 9.4 s | 815 / 168 |
| 2 | qwen3:4b + v4 | 4 | 2 | 3 | 4/5 | 0.67 (0.30–0.90) | 0.57 (0.25–0.84) | 0.62 | 7/7 | 9.6 s / 34.3 s | 1,437 / 214 |
| 3 | gemini-3.8-flash + v2 | 6 | 0 | 1 | 5/5 | 1.00 (0.61–1.00) | 0.86 (0.49–0.97) | 0.92 | 7/7 | 9.1 s / 18.1 s | 842 / 235 |
| 4 | gemini-3.8-flash + v4 | 5 | 0 | 2 | 5/5 | 1.00 (0.57–1.00) | 0.71 (0.36–0.92) | 0.83 | 7/7 | 12.5 s / 40.6 s | 1,490 / 209 |
| 5 | gemini-3.5-flash-lite + v4 | 6 | 0 | 1 | 5/5 | 1.00 (0.61–1.00) | 0.86 (0.49–0.97) | 0.92 | 7/7 | 3.3 s / 4.7 s | 1,490 / 224 |

All five: 0 sensitive leaks, 0 third-party attribution errors, 0 duplicates, temporal accuracy 1/1. qwen latency is a laptop (Apple silicon, Ollama); Gemini latency includes the network.

Paired bootstrap over conversations (5,000 resamples, B − A):

| A → B | Δ precision (95% CI) | Δ recall (95% CI) | Δ F1 (95% CI) |
|---|---|---|---|
| qwen v2 → Flash v2 | +0.14 (0.00, +0.50) | 0.00 (−0.30, +0.43) | +0.07 (−0.14, +0.43) |
| qwen v4 → Flash v4 | +0.33 (0.00, +0.83) | +0.14 (0.00, +0.75) | +0.22 (0.00, +0.78) |
| qwen v2 → Flash-Lite v4 | +0.14 (0.00, +0.50) | 0.00 (0.00, 0.00) | +0.07 (0.00, +0.33) |
| Flash v2 → Flash v4 | 0.00 | −0.14 (−0.43, 0.00) | −0.09 (−0.27, 0.00) |

Every interval touches 0. **No difference is statistically supported at n = 7.**

### What each error was

| Config | Error | Cause |
|---|---|---|
| qwen v2 | FP "User prefers to use soap for cleaning cast iron pans" (e21, a question "asking for a friend") | Question turned into a preference; no text rule can see it |
| qwen v4 | FP "Asking for a friend"; FP "Burned pasta water"; missed "cooks for two" and the chess club | v4's extra checks did not transfer to the 4B model on unseen wording |
| All Gemini | Missed one of e14's three facts or e17's partner | Not extraction misses: the facts were extracted and **rejected by our rules** (below) |
| Flash v4, Flash-Lite v4 | "Business partner is Raj, who handles accounting" labelled `subject: other_person` → dropped by the subject rule | Prompt/rule mismatch on relationship facts (F-33) |
| Flash v2, Flash v4 | "Coaches a school chess club on Thursdays" labelled `about_child: true` → dropped by the child rule | Conservative flag; the rule is restrict-only by design (F-33) |

So Gemini's misses are policy-conservative, and its precision was perfect on this subset. qwen's errors are false admissions.

## 6. Cost (paid tier, prices from the pricing page read 2026-12-05; free tier is $0 but content is used by Google)

Same formula as EVALUATION_REPORT §9: 30 conversations / user / month, measured tokens per conversation.

| Extractor | Price in / out (USD / 1M) | $/user/month |
|---|---|---|
| gemini-3.8-flash + v2 | 0.75 / 3.75 (until 2026-12-31) | 0.045 |
| gemini-3.8-flash + v2 | 1.50 / 7.50 (from 2027-01-01) | 0.091 |
| gemini-3.8-flash + v4 | 0.75 / 3.75 | 0.057 |
| gemini-3.5-flash-lite + v4 | 0.30 / 2.50 | 0.030 |
| local qwen3:4b | hardware only | ≈ 0 |

Both paid Gemini options exceed the S7 target of $0.02 / user / month on their own. Thought tokens are billed as output and are included.

## 7. Conclusion

- **Did Gemini improve extraction? Not measurably.** Same recall as the production default on the paired subset (6/7 vs 6/7); fewer false admissions (0 vs 1 and 0 vs 2) but the intervals overlap.
- Gemini's errors were the safe kind (facts rejected by our rules), qwen's the unsafe kind (questions stored). That is a direction worth a larger, paid, privacy-reviewed test, not a basis for switching.
- Gemini is slower than local qwen at Flash (thinking cannot be fully disabled on 3.8 Flash), faster at Flash-Lite, and costs 1.5–4.5× the per-user budget at paid prices.
- **Decision (ADR-18): qwen3:4b + v2 + deterministic policy stays the default. Gemini stays an optional, off-by-default provider** (`--model gemini-…` / `MEMORY_MODEL`), behind the privacy filter and budget ledger. **Update (ADR-20):** moved out of the product into `eval/gemini.py`; reachable only through `eval.extract_bench --model gemini-…`.

## 8. Limitations

- n = 7 conversations, 7 expected facts, 5 labelled negatives per configuration; one run each (temperature 0).
- Gold labels written by us before any run (commit `aee0342`); matcher is keyword-based (`eval/score.py:hits`).
- Standalone extraction (empty store) cannot test supersession or cross-conversation context.
- Free-tier quotas and model behaviour can change without notice; `gemini-3.8-flash` prices change on 2027-01-01.

## 9. Reproduce

```bash
# replay from cache (no API calls; GEMINI_MAX_REQUESTS pins the ledger)
GEMINI_MAX_REQUESTS=23 python -m eval.extract_bench run --set heldout2 --cloud --ids e13,e14,e17,e21,e22,e23,e24 \
    --model gemini-3.8-flash --prompt v2 --out /tmp/flash_v2.json
python -m eval.extract_bench compare eval/bench/heldout2c_qwen3-4b_v2.json eval/bench/heldout2c_gemini-3.8-flash_v2.json
# live (spends quota): needs GEMINI_API_KEY in .env; the ledger stops at 40 requests / 30k in / 8k out
```

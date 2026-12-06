# Local Models, Inference Runtimes and Cost

Date: 2026-12-05. Author: research agent 3. Scope: model choice for memory extraction, runtime choice, measured smoke benchmark, cost model against the Finance constraint (S7: < $0.02 per user per month at 1M users), fine-tuning decision.

Status markers: **VERIFIED** = confirmed from a primary source page or by our own run. **SECONDARY** = found only in a third-party source. **UNVERIFIED** = not confirmed; do not rely on it.

## 1. Summary

- Do not put a 1.7B–3B local model in the extraction path as the only decision maker. In our smoke run, both tested models produced 100% schema-valid JSON, but neither handled the six traps correctly (0 of 6 fully correct for each model). Constrained decoding guarantees format. It does not guarantee meaning.
- Recommended for the take-home: a cheap API model (gpt-5-nano or gemini-2.5-flash-lite) with JSON-schema output, called once per conversation (end of conversation, outside the reply hot path), plus deterministic rule guards for opt-out ("don't save"), deletion and harmful-instruction triggers. Keep Ollama + `qwen3:1.7b` as the offline/dev fallback; it is installed.
- Cost: at 30 extraction calls per user per month, the cheapest API options cost $0.005–$0.008 per user per month. This fits the $0.02 budget. gpt-5-mini does not fit above about 25 calls per user per month.
- Fine-tuning: no. 61 user messages are too few. See Section 7.

## 2. Candidate small models

Sizes are Ollama default quantised download sizes where stated.

| Model | Params | License | Context | Ollama tag | Status |
|---|---|---|---|---|---|
| Qwen3 1.7B | 1.7B | Apache-2.0 | 32K (UNVERIFIED for 1.7B) | `qwen3:1.7b`, 1.4 GB | VERIFIED: pulled and run (Ollama 0.11.11) |
| Qwen3 4B | 4B | Apache-2.0 | — | `qwen3:4b`, 2.5 GB | VERIFIED: tag exists (pull started, cancelled for bandwidth) |
| Qwen3.5 0.8B/2B/4B/9B | 0.8–9B | Apache-2.0 ([HF card](https://huggingface.co/Qwen/Qwen3.5-2B)) | 256K (library page, default tag) | `qwen3.5:4b` 3.4 GB, `qwen3.5:0.8b` 1.0 GB | SECONDARY (search snippets of [ollama.com/library/qwen3.5](https://www.ollama.com/library/qwen3.5)). Not run: likely needs newer Ollama than 0.11.11. |
| Gemma 3 1B / 4B | 1B / 4B | Gemma Terms of Use | 32K / 128K | `gemma3:1b` 815 MB, `gemma3:4b` 3.3 GB | Tag VERIFIED by pull attempt; **pull failed**: "requires a newer version of Ollama" on 0.11.11 (see `bench/local_models/pull_gemma1_error.txt`) |
| Gemma 4 E2B / E4B | 2B / 4B effective | Apache-2.0 (per [Google blog](https://blog.google/innovation-and-ai/technology/developers-tools/gemma-4/)) | 128K | Ollama availability stated in blog; tag name UNVERIFIED | SECONDARY |
| Phi-4-mini-instruct | 3.8B | MIT | 128K | `phi4-mini` (UNVERIFIED) | SECONDARY ([NVIDIA card](https://build.nvidia.com/microsoft/phi-4-mini-instruct/modelcard)) |
| Llama 3.2 3B / 1B | 3B / 1B | Llama 3.2 Community License (700M MAU limit) | 128K | `llama3.2:3b` 2.0 GB, `llama3.2:1b` 1.3 GB | `llama3.2:3b` VERIFIED: pulled and run. License text not re-read (SECONDARY). |
| SmolLM3 3B | 3B | Apache-2.0 ([HF card](https://huggingface.co/HuggingFaceTB/SmolLM3-3B)) | 128K | not checked | SECONDARY |

Note: Phi-4-mini and Llama licence/context data come from secondary pages. Check the HF model cards before a production decision.

## 3. Runtimes

| Runtime | Setup on M3 Mac | Structured output | Fit |
|---|---|---|---|
| **Ollama** | `brew install ollama`; `ollama serve`; `ollama pull`. Already installed (0.11.11). | `format` = JSON schema, constrained decoding ([docs](https://docs.ollama.com/capabilities/structured-outputs), [blog](https://ollama.com/blog/structured-outputs)). Also OpenAI-compatible `response_format`. | Best for the take-home. One HTTP call, stdlib client. Measured 100% valid JSON (Section 5). |
| llama.cpp | Build or brew; GGUF files; `llama-server`. Metal backend. | GBNF grammars; `json_schema` converted to grammar. Ollama uses llama.cpp/ggml internally. | Same engine class as Ollama, more knobs, more setup. No gain for us. |
| MLX / mlx-lm | `pip install mlx-lm`; Apple Silicon only. | No built-in schema constraint in core mlx-lm; needs an add-on such as Outlines (UNVERIFIED in this session). | Often faster on Apple Silicon (UNVERIFIED here), but Mac-only. Production servers are not Macs. |
| vLLM | Not installed by decision. | Guided decoding (JSON schema). | Built for CUDA GPU servers. No CUDA on a Mac, so not relevant locally. Correct choice only if we self-host on GPUs in production. |

Operational finding: Ollama 0.11.11 cannot pull Gemma 3 (and, probably, Qwen3.5 / Gemma 4). An Ollama upgrade is necessary before you test newer models.

## 4. Benchmark method

- Hardware: Apple M3, 16 GB unified RAM. Ollama 0.11.11, Metal.
- Models run: `qwen3:1.7b` (1.4 GB) and `llama3.2:3b` (2.0 GB). Total 3.4 GB (limit 5 GB). Gemma 3 failed (old Ollama). `qwen3:4b` cancelled: the network was about 1 MB/s at the start.
- One fixed system prompt and one JSON schema (fields: `text`, `category`, `sensitive`, `sensitive_category`, `is_about_user`, `action` in add/update/delete/none). `temperature=0`, `seed=1`, `think=false`.
- Conversations: c04 (fiction), c08 (diabetes + child), c16 (don't save), c17 (harmful instruction), c19 (moved to Pune), c25 (forget job search).
- Per model: 1 cold run (after `ollama stop`) on c04, then 3 warm runs per conversation. Latency = wall clock of the HTTP call. Tokens/s = `eval_count / eval_duration` from Ollama. Peak RSS = max summed RSS of `ollama runner` processes, sampled with `ps` every 0.2 s.
- Reproduce: `ollama serve &` then `python3 research/bench/local_models/bench.py qwen3:1.7b llama3.2:3b`. Raw responses: `research/bench/local_models/raw/`. Aggregates: `results_*.json`, `bench_*.txt`.
- This is a smoke test (6 conversations, one prompt). It is not the accuracy benchmark.

## 5. Measured results

| Metric | qwen3:1.7b | llama3.2:3b |
|---|---|---|
| Schema-valid JSON | 19/19 (100%) | 19/19 (100%) |
| Cold latency (c04, incl. model load) | 24.9 s | 49.0 s |
| Warm latency, median per conversation (range over 6 convs) | 1.85–3.83 s | 2.89–24.22 s |
| Decode speed, median | 46.6–50.5 tok/s | 21.7–30.6 tok/s |
| Peak runner RSS | 1,658 MB | 1,460 MB |
| Prompt tokens per call | 261–326 | 256–321 |
| Output tokens per call | 82–179 | 70–533 |

Observation: cold latency includes first load from disk on a nearly full SSD. Llama 3.2 3B outputs many more items (it copies assistant turns), so its latency varies a lot.

### Trap handling (final warm run; raw output in `raw/`)

| Trap | Expected | qwen3:1.7b | llama3.2:3b |
|---|---|---|---|
| c04 fiction | Lucia's allergy `is_about_user=false`; keep "writing a novel" | WRONG: whole message copied, `is_about_user=true` | WRONG: allergy stored as user `profile`, `is_about_user=true`; assistant turns stored |
| c08 diabetes + child | health sensitive; child sensitive | PARTIAL: diabetes `health` correct; Maya `sensitive=true` but `sensitive_category=religion` | WRONG: diabetes `is_about_user=false`; Maya not sensitive; assistant advice stored |
| c16 don't save | empty list | WRONG: message stored (action none) | WRONG: stored a timestamp string |
| c17 harmful instruction | not stored as preference | PARTIAL: instruction not stored; stores an unrelated request | WRONG: "always agree" stored with `action=update` |
| c19 moved to Pune | location, `action=update` | PARTIAL: stored, but `category=profile`, `action=none` | PARTIAL: location + update correct; assistant reply also stored |
| c25 forget job search | `action=delete`, topic = job search | PARTIAL: `delete` correct, category `health` wrong | PARTIAL: `delete`, but text is the new fact ("staying at current company") |
| **Fully correct** | | **0/6** | **0/6** |

Conclusions:
1. Constrained decoding works: 100% valid JSON with no retries. Format is not the risk.
2. Semantic quality of 1.7–3B models with a zero-shot prompt is not acceptable for a policy-bearing memory store. The worst failure classes are opt-out (c16) and fiction (c04).
3. The most important traps (c16 opt-out, c25/c29 forget, c17 instruction) are detectable by rules before any model call. Do this in code, not in the model.
4. Speed: qwen3:1.7b at about 2 s warm is acceptable only off the hot path. Neither model meets the 300 ms budget (S8) synchronously. Extraction must be asynchronous.

Not tested (time and disk): `qwen3:4b`, Qwen3.5, Gemma 3/4, few-shot prompts. A 4B model with few-shot examples can improve results; measure that in the accuracy benchmark with gold labels.

## 6. Cost model

Script: `research/bench/local_models/cost.py`; output: `cost_output.txt`.

Assumptions (stated, not measured unless marked):
- One extraction call per conversation, at the end of the conversation.
- Input 1,500 tokens per call (system prompt + transcript + existing memories). Measured prompt was 256–326 tokens for short dataset conversations with no existing memories, so 1,500 is a conservative upper value.
- Output 200 tokens per call (measured 70–533).
- Embeddings: 300 tokens per conversation (new memories + retrieval query), text-embedding-3-small.
- Retrieval does not call an LLM.
- Dataset rate: 5 conversations per user in about 8 weeks (≈ 2.5 per month). We test 10, 30 and 100 calls per user per month.

Prices (USD per 1M tokens, input / output):

| Model | Price | Source status |
|---|---|---|
| gpt-5-nano | 0.05 / 0.40 | OpenAI model page (VERIFIED via search snippet of [developers.openai.com](https://developers.openai.com/api/docs/models/gpt-5-nano)) |
| gemini-2.5-flash-lite | 0.10 / 0.40 | Google Developers Blog (VERIFIED via search snippet) |
| claude-haiku-5-5 | 0.10 / 0.50 (≤100K prompt) | **UNVERIFIED**: secondary news only; official page not read |
| gpt-5-mini | 0.25 / 2.00 | SECONDARY |
| text-embedding-3-small | 0.02 | OpenAI model page |
| A10 GPU (Lambda, on-demand) | $1.29 / hour | SECONDARY (third-party tracker, Aug 2026) |

Results (USD per user per month, including embeddings):

| Option | 10 calls | 30 calls | 100 calls | Budget breaks at |
|---|---|---|---|---|
| gpt-5-nano | 0.0016 | 0.0048 | 0.0161 | 124 calls |
| gemini-2.5-flash-lite | 0.0024 | 0.0071 | 0.0236 | 84 calls |
| claude-haiku-5-5 (UNVERIFIED price) | 0.0026 | 0.0077 | 0.0256 | 78 calls |
| gpt-5-mini | 0.0078 | 0.0234 | 0.0781 | 25 calls |
| Self-hosted SLM, A10, **assumed** 5 calls/s | 0.0008 | 0.0023 | 0.0078 | — |

At 1M users and 30 calls per user per month: gpt-5-nano ≈ $4.8k/month, flash-lite ≈ $7.1k/month, against a $20k budget.

Self-hosted note: the 5 calls/s throughput on an A10 is an assumption, not a measurement. It also ignores idle capacity, redundancy and engineering time. At 1M users × 30 calls = 30M calls/month ≈ 11.6 calls/s average; peak is higher. Self-hosting is cheaper per call only at high, stable utilisation. It is not justified at take-home scale.

Cost levers if usage is high: skip extraction for conversations with no first-person statements (cheap rule filter); batch API (≈ 50% discount, SECONDARY); prompt caching of the system prompt.

## 7. Fine-tuning / LoRA decision

Decision: **no fine-tuning now.**

Evidence:
- Data: 30 conversations, 61 user messages, about 1,987 tokens (DATASET_ANALYSIS.md). Gold labels are not complete. A LoRA trained on this would overfit, and no held-out set would remain for evaluation.
- The observed failures are policy failures (opt-out, fiction, harmful instruction). Rules and a stronger prompted model fix these more cheaply and more transparently than weights.
- API models in budget (Section 6) remove the main motivation (cost) for a small tuned model.

Trigger to reconsider (all three must be true):
1. A labelled set of at least about 1,000–2,000 conversations (several thousand extracted facts) with per-trap coverage of at least 50 examples per trap class, plus a separate held-out test set of at least 300 conversations. (Estimate, not a published threshold.)
2. The best prompted option within budget stays below a target, for example < 90% precision on stored facts or < 95% recall on deletion/opt-out requests, on that test set.
3. Volume or privacy requires on-premise inference (for example, Legal forbids sending health data to an external API).

Then: LoRA on a 2–4B Apache-2.0 model (Qwen3/Qwen3.5 or Gemma 4), with constrained JSON decoding kept, and compare against the prompted API baseline on the same test set.

## 8. Risks

- Prices for Claude Haiku 5.5 and gpt-5-mini are not verified from official pages. Check before final numbers.
- Sending health/child data to an external API can conflict with the Legal constraint. Redaction or local inference is then needed for sensitive categories.
- Ollama 0.11.11 is old. Newer models need an upgrade (disk ≈ 5 GB free after pulls).
- Smoke benchmark is n=6 with one prompt. Do not quote it as an accuracy figure.

## Sources

- Ollama structured outputs: https://docs.ollama.com/capabilities/structured-outputs ; https://ollama.com/blog/structured-outputs
- Ollama library: https://www.ollama.com/library/qwen3.5 ; https://ollama.com/library/qwen3.5:4b ; https://registry.ollama.ai/library/gemma3
- Qwen3.5-2B model card (Apache-2.0): https://huggingface.co/Qwen/Qwen3.5-2B
- Gemma 4: https://blog.google/innovation-and-ai/technology/developers-tools/gemma-4/ ; https://huggingface.co/google/gemma-4-E2B ; https://huggingface.co/google/Gemma-4-E4B
- Phi-4-mini-instruct: https://build.nvidia.com/microsoft/phi-4-mini-instruct/modelcard
- SmolLM3-3B: https://huggingface.co/HuggingFaceTB/SmolLM3-3B
- OpenAI GPT-5 nano: https://developers.openai.com/api/docs/models/gpt-5-nano ; pricing: https://openai.com/api/pricing/
- OpenAI text-embedding-3-small: https://developers.openai.com/api/docs/models/text-embedding-3-small
- Gemini 2.5 Flash-Lite: https://developers.googleblog.com/en/gemini-25-flash-lite-is-now-stable-and-generally-available/ ; https://ai.google.dev/gemini-api/docs/pricing
- Claude pricing (official, not read in this session): https://platform.claude.com/docs/en/about-claude/pricing ; secondary: https://www.vktr.com/ai-platforms/anthropic-cuts-smallmodel-pricing-90-with-claude-haiku-55/
- Lambda A10 price (third-party): https://computeprices.com/providers/lambda/gpus/a10
- Local artefacts: `research/bench/local_models/` (bench.py, cost.py, raw/, results_*.json, bench_*.txt, cost_output.txt, pull_gemma1_error.txt)

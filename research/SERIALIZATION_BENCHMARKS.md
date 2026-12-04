# Serialization Benchmarks: format of the injected memory block

Status: token counts and timings are RUN (2026-12-05, Apple Silicon arm64, Python 3.12.2, Node v22.22.3). Downstream answer-quality test is DESIGNED, NOT RUN.

Scripts and raw outputs: `research/bench/serialization/`
- `bench.py`: token counts, serialize/parse time, round-trip checks. Output `results.json`, `results.md`.
- `qa_eval.py`: downstream quality test (DESIGNED). Needs a model already pulled in Ollama.

## 1. Question

Which text format must we use for the memory block that we inject into the reply prompt? Candidates: pretty JSON, compact JSON, TOON, and plain bullet lines (the format most memory systems inject). The hypothesis to test: the TOON advantage on uniform arrays can vanish for small record counts.

## 2. Method

- Records: built from `eval/gold.json` items (89 items, padded to 100 by reuse of texts with new ids). Fields: `id`, `text`, `category`, `valid_from`, `confidence` (deterministic value 0.60-0.95 from an id hash). All formats get IDENTICAL records. Sizes: 5, 20, 100.
- Root object for JSON and TOON: `{"memories": [...]}`. Bullets: one line per record, `- [id] text (category: c; since: d; confidence: x)`.
- Round-trip check: every format parses back to the identical records (assert in `bench.py`).
- TOON implementation: canonical TypeScript package `@toon-format/toon` 4.4.0 (npm, repository `github.com/toon-format/toon`) and the official Python port `toon-format` 1.2.0 (PyPI, repository `github.com/toon-format/toon-python`). Spec: `github.com/toon-format/spec`, version 4.4 (Working Draft). The script asserts that the Python and JS encoders give byte-identical output for every size. They do.
- Tokenizers (tokenizer files only, no weights):
  - `tiktoken` `o200k_base` (GPT-4o family) and `cl100k_base` (GPT-4 / GPT-3.5 family).
  - Qwen3: `Qwen/Qwen3-0.6B` `tokenizer.json` (Hugging Face `tokenizers`).
  - Gemma 3: the official `google/gemma-3-*` repos are gated (HTTP 403 without licence acceptance). We used the `unsloth/gemma-3-1b-it` mirror of `tokenizer.json`. We did not verify byte equality against the gated original. Treat the Gemma column as "Gemma 3 tokenizer via a community mirror".
  - All counts are without special tokens.
- Timing: median of 5 repeats x 300 calls (`timeit`), microseconds per call. Node timing: mean over 300 calls in-process (`process.hrtime`).

## 3. Results (RUN)

### 3.1 Identical information (5 fields per record)

| n | format | chars | o200k | cl100k | Qwen3 | Gemma3 | vs compact JSON (o200k) | py dump us | py load us | js dump us | js load us |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 5 | json_pretty | 939 | 316 | 319 | 353 | 389 | +45.6% | 15.4 | 3.8 | - | - |
| 5 | json_compact | 681 | 217 | 219 | 253 | 255 | 0 | 4.8 | 3.6 | 0.9 | 1.7 |
| 5 | toon | 434 | 171 | 174 | 208 | 213 | -21.2% | 35.5 | 26.1 | 21.0 | 50.5 |
| 5 | bullets | 556 | 202 | 205 | 239 | 243 | -6.9% | 1.7 | 4.5 | - | - |
| 20 | json_pretty | 3726 | 1227 | 1234 | 1374 | 1522 | +45.0% | 52.9 | 13.1 | - | - |
| 20 | json_compact | 2718 | 846 | 849 | 989 | 1016 | 0 | 14.8 | 12.0 | 3.6 | 4.8 |
| 20 | toon | 1623 | 644 | 651 | 792 | 807 | -23.9% | 126.3 | 97.1 | 44.5 | 128.2 |
| 20 | bullets | 2263 | 810 | 816 | 956 | 986 | -4.3% | 6.0 | 17.5 | - | - |
| 100 | json_pretty | 18168 | 5878 | 5905 | 6575 | 7332 | +47.2% | 250.2 | 61.9 | - | - |
| 100 | json_compact | 13160 | 3994 | 4001 | 4671 | 4843 | 0 | 66.7 | 57.7 | 17.9 | 26.7 |
| 100 | toon | 7530 | 2953 | 2971 | 3643 | 3738 | -26.1% | 616.5 | 434.1 | 140.1 | 461.8 |
| 100 | bullets | 10945 | 3852 | 3868 | 4538 | 4718 | -3.6% | 29.4 | 88.7 | - | - |

Values are copied from `bench/serialization/results.md` (last run). Token counts are deterministic. Timings varied by up to about 40% between two runs for the smallest cases (n=5) and less for larger ones.

Marginal cost per extra record (o200k, from n=20 to n=100): pretty JSON 58.1, compact JSON 39.4, bullets 38.0, TOON 28.9 tokens.

### 3.2 Ablation: fields `{id, text}` only (NOT identical information)

| n | format | o200k | cl100k | Qwen3 | Gemma3 |
|---|---|---|---|---|---|
| 5 | json_compact | 116 | 118 | 127 | 126 |
| 5 | toon | 99 | 102 | 111 | 115 |
| 5 | bullets `- [id] text` | 96 | 99 | 108 | 108 |
| 5 | bullets_no_id `- text` | 66 | 69 | 73 | 68 |
| 20 | json_compact | 444 | 450 | 491 | 498 |
| 20 | toon | 376 | 383 | 425 | 446 |
| 20 | bullets | 386 | 392 | 433 | 447 |
| 20 | bullets_no_id | 266 | 272 | 293 | 287 |
| 100 | json_compact | 1989 | 2015 | 2197 | 2260 |
| 100 | toon | 1650 | 1668 | 1852 | 1978 |
| 100 | bullets | 1735 | 1751 | 1933 | 2034 |
| 100 | bullets_no_id | 1146 | 1162 | 1226 | 1227 |

Marginal cost per record (o200k): compact JSON 19.3, bullets 16.9, TOON 15.9, bullets without id 11.0.

### 3.3 TOON "prompt tax" (RUN, one sentence)

A one-sentence TOON explanation ("Memories are in TOON format: a header name[N]{fields}: then one comma-separated row per memory, fields in header order.") costs 28 tokens (o200k). With this sentence, TOON at n=5 is 171 + 28 = 199 tokens. Bullets are 202. Compact JSON is 217. So at n=5 the effective difference between TOON and bullets is about 1.5%.

## 4. Findings

1. The hypothesis "TOON advantage vanishes at small n" is NOT supported for raw token count. With a uniform 5-field schema, TOON saves 21.2% at n=5 and 26.1% at n=100 against compact JSON (o200k). The saving grows with n, but it is already present at n=5.
2. The hypothesis IS supported when the prompt tax is included. At n=5 TOON plus a one-line explanation is within 2% of plain bullets.
3. Field selection is the bigger lever. Dropping `category`, `valid_from` and `confidence` cuts tokens by 47% (compact JSON 217 -> 116 at n=5) to 56% (compact JSON 217 -> bullets 96). Dropping ids as well cuts 70% (217 -> 66). Format choice changes tokens by about 20% at most.
4. Pretty JSON costs about 45-47% more than compact JSON at every size. Never inject pretty JSON.
5. Tokenizers differ. For the same text, Qwen3 counts 12-23% more and Gemma 3 counts 18-27% more tokens than `o200k_base` (for example compact JSON n=20: 846 / 989 / 1016). A token budget must be measured with the tokenizer of the model that reads the prompt.
6. Speed is irrelevant at this scale. The slowest case (TOON Python encode, n=100) takes about 0.6 ms. The hot-path budget is 300 ms. The injected block is write-only (the model reads it; nothing parses it back), so parse speed does not matter for injection. TOON is 7-9x slower than `json` in Python because `json` is C-accelerated.
7. In our use case the block is small. Retrieval injects about 3-10 memories per reply (see EVALUATION_PLAN.md, metric M11). At n=5 the absolute TOON saving against bullets is 31 tokens before the prompt tax and about 3 tokens after it.

## 5. Recommendation

- Inject: plain bullet lines with a short id and the text only, `- [m3] Lives in Pune (since 2026-10)`. Add a date only for facts where time matters (location, events, superseded history). Reasons: (a) field selection saves more than format choice (finding 3); (b) at our block size TOON gives no meaningful saving after the prompt tax (finding 2); (c) bullets need no format explanation and are robust for small local models; (d) published independent results report an accuracy cost for TOON on some models (Kutschka and Geiger 2026: up to 18% fewer tokens with about 9 percentage points lower accuracy; Matveev 2026: advantage shrinks in short contexts because of instruction overhead). Keep short ids (`m3`, not `u1.m03`), because the model must cite ids for "forget that" resolution and for provenance.
- Store and API: compact JSON (stdlib, fastest, universal). No TOON dependency.
- Revisit TOON only if a feature injects large uniform tables (for example 50+ records in a "show everything you remember" view rendered by the model). At n=100 TOON saves 26% against compact JSON with all fields.

## 6. Downstream quality test (DESIGNED, NOT RUN)

Reason not run: no Ollama model was pulled at the time of the run (`ollama list` and `GET /api/tags` returned an empty list). Another agent manages model pulls. We did not pull a model.

Design (`qa_eval.py`):
- Same 20 records in each of the 4 formats, injected as the system prompt.
- 27 questions generated from the records, so the expected answers are exact: 12 field lookups ("What is the category of memory u2.m02?"), 12 reverse lookups ("Which memory id says: ...?"), 3 counts ("How many memories have category preference?").
- Temperature 0, `num_predict` 32, exact-match scoring after trimming quotes and punctuation (no judge).
- Report accuracy per format per model. With 27 questions, one error is 3.7 points. A difference smaller than about 3 questions is not significant. For a decision, run 3 seeds of question sampling and at least 2 models (for example the Qwen3 and Gemma 3 models that the local-model agent pulls).
- Command: `VENV/bin/python research/bench/serialization/qa_eval.py <model> 20`.
- Limits: the test measures field retrieval from the block, not whether the model uses the memory well in a natural reply. Natural-reply quality belongs to the retrieval metrics in EVALUATION_PLAN.md.

## 7. Limits of this benchmark

- One record schema (5 short fields, uniform). Non-uniform records (nested provenance, lists) would reduce TOON's advantage; not measured.
- Memory texts are short (median about 7 words). Longer texts reduce the relative effect of any format, because field names become a smaller share.
- Gemma 3 counts come from a community mirror of the tokenizer (see section 2).
- Timings are single-machine and microbenchmark-level.

## Sources

- TOON spec, version 4.4 Working Draft: https://github.com/toon-format/spec
- TOON reference implementation (TypeScript, npm `@toon-format/toon` 4.4.0): https://github.com/toon-format/toon , https://toonformat.dev
- TOON official Python port (`toon-format` 1.2.0): https://github.com/toon-format/toon-python
- Matveev, I. (2026). Token-Oriented Object Notation vs JSON: A Benchmark of Plain and Constrained Decoding Generation. arXiv:2603.03306. https://arxiv.org/abs/2603.03306
- Kutschka, L., Geiger, B. (2026). Notation Matters: A Benchmark Study of Token-Optimized Formats in Agentic AI Systems. arXiv:2605.29676. https://arxiv.org/abs/2605.29676
- tiktoken: https://github.com/openai/tiktoken
- Qwen3 tokenizer: https://huggingface.co/Qwen/Qwen3-0.6B
- Gemma 3 tokenizer mirror: https://huggingface.co/unsloth/gemma-3-1b-it (original, gated: https://huggingface.co/google/gemma-3-1b-it)

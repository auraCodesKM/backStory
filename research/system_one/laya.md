# Laya as a local System 1 model — evaluation (2026-12-05)

## What Laya is (verified)
- Repository: https://github.com/NandhaKishorM/laya (GitHub licence field: Apache-2.0; last push 2026-12-02). Published by "Embedding Space" (embedding.in), author N. M. **Not a TypeSafe product**: the TypeSafe docs (https://docs.typesafe.ai/llms.txt) mention only Jev. Laya describes itself as Jev-compatible (same Choice/Score/Noul question shape).
- PyPI package `laya` (installed version 0.5.12). Weights on Hugging Face, all `apache-2.0`:
  - `convaiinnovations/laya`: English encoder, 421,293,830 parameters (HF safetensors metadata), `model.safetensors` 843 MB.
  - `convaiinnovations/laya-typed-decisions`: same size, fine-tuned for typed decisions.
  - `convaiinnovations/laya-multilingual`: 322M params, 644 MB.
  - `ggml-org/Laya-GGUF`: BF16 844 MB and Q8_0 449 MB GGUF files (no llama.cpp runner tested here).
  - Default engine since 0.5.0 (`laya.Agent()`, "vega"): a frozen Qwen3.5-0.8B reader plus a small decision head; the download was about 1.6 GB.
- Interface: Python `laya.Agent(...).predict(state, questions)`; questions use the same format as TypeSafe (`choice`/`score`/`noul` with `instructions` and `criteria`). Output fields: `choice`, `probabilities`, `confidence`, `answer_confidence`; the vega engine also returns `prediction_set`, `abstain`, `unbound` and `route` (auto/review). The README lists HTTP server, MCP, LangChain and ONNX as optional extras (UNVERIFIED, not tried). Third-party ports exist: mizorewww/laya-mlx, mizorewww/laya-coreml, receptron/laya (ONNX/Node) (UNVERIFIED, not tried).
- Hardware: CPU/MPS through PyTorch; no CUDA requirement. README claims 33–39.5 ms per decision on a T4 GPU (UNVERIFIED). Its benchmark table claims banking77 87.5% vs Jev 79.4% (UNVERIFIED; self-reported).

## Setup log (MacBook Air M3, 16 GB)
```
df -h ~                                  # 18 GiB free at start, 11 GiB at the lowest point
uv venv -p 3.12 <scratchpad>/laya-venv   # actual path /private/tmp/claude-501/s/049277886453/scratchpad/laya-venv
uv pip install -p laya-venv/bin/python laya   # 33 s, venv 767 MB (torch, transformers, vegaml)
HF_HOME=<scratchpad>/hf  python runlaya.py ...   # model cache 2.5 GB total (encoder + vega)
```
Total setup took about 5 minutes. No system-wide installs. Feasible: **yes**.

## Method
`laya_predict.py` reuses the question text (`Q`) from `bench.py`, so Laya receives the same Choice question as Jev. One question is sent per example, and `confidence` is set to `answer_confidence` (the probability of the chosen option). Results were produced with `bench.run()` and `bench.summarize()` from a scratch driver, without calling bench's `__main__`, so `summary.json` was not overwritten. Note: an earlier `laya.jsonl` was deleted by some other process and then regenerated; labels are deterministic and identical across both runs.

## Results (115 examples, decisions.jsonl)
| | encoder `convaiinnovations/laya` | vega default (0.8B reader) |
|---|---|---|
| accuracy | **63/115 (54.8%)** | 64/115 (55.7%) |
| admission | 11/28 | 14/28 |
| sensitivity | 16/21 | 12/21 |
| relevance | 10/18 | 9/18 |
| abstention | 6/14 | 8/14 |
| supersession | 11/18 | 11/18 |
| contradiction | 9/16 | 10/16 |
| latency p50 / p95 | 49.9 / 122 ms (idle machine); 292 / 1333 ms (re-run while other agents loaded the machine) | 346 / 764 ms (first call 11.8 s) |
| load time | 5.9 s warm cache (131 s with first download) | 169 s including download |
| peak RSS (ru_maxrss) | 1.6 GB (first run), 0.7 GB (re-run) | 1.3 GB |
| output files | results/laya.jsonl | results/laya_vega.jsonl |

Via `bench.py laya` (run with the laya venv python): laya 63/115, p50/p95 132/598 ms (machine loaded); rules+laya 81/115 vs rules alone 84/115 and rules+jev 94/115, so laya as fallback makes rules worse.

Calibration is weak. Encoder: answers with confidence 0.9–1.0 were correct 6/11 times. Vega: 0.9–1.0 was correct 6/6, but only 6 answers reached that range.
Vega `route`: 27 auto / 88 review. The auto-routed answers were correct 19/27 (70%), so the route gate does not reach the "95% precision" figure claimed in the README; that figure assumes `agent.fit` on labelled data, which was not done here.

## Failure patterns
- Encoder: admission `reject->store` 11/14 (stores memories that policy says to reject); relevance and supersession `yes->no` 8/9 and 7/9 (it almost always says "no").
- Vega: collapses towards one option for each task: admission predicted `store` 26/28 times, relevance `yes` 18/18, abstention `use_memory` 13/14, contradiction `yes` 14/16.
- Examples: `adm_c04_u4.m02` store->reject (0.58), `adm_c05_u5.m04` reject->store (0.51), `adm_c30_u4.m10` store->reject (0.75).
- The admission task is long, policy-laden text; these zero-shot small models do not follow the policy.

## Verdict
Laya is runnable locally, cheap (under 1 GB of weights for the encoder) and fast (about 50 ms on the M3 when idle). Zero-shot it scores about 55% on our set, well below the other predictors in results/summary.json at time of writing (rules 84/115, Jev 93/115), so it **cannot replace Jev or the rules as-is**. It might be useful only after `agent.fit`/`calibrate` on our own labels, which would need several hundred labelled rows per task (UNVERIFIED that this helps here). Recommendation: do not adopt now. Possible revisit: a fitted encoder as a pre-filter for the sensitivity task (16/21 zero-shot).
Cleanup: the venv and model cache live in the session scratchpad (about 3.3 GB); delete that directory to reclaim the space.

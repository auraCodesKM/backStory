# Replay cache

Model responses, one file per request. The file name is the sha256 of the request body, so any change to the prompt, schema, model or input is a cache miss. With `MEMORY_LLM_CACHE` pointing here, the evaluations replay the reported runs without a GPU or Ollama.

| folder | model | used by |
|---|---|---|
| `qwen3.5_9b/` | extraction (Qwen3.5-9B) | Round 7 and Round 8 end-to-end runs |
| `gemma4_e4b/` | independent risk check (Gemma 4 E4B) | Round 8 runs, `eval/r8/verifier_eval.py` |
| `emb/` | retrieval embeddings (Qwen3-Embedding-0.6B) | all runs since Round 7 |

Caches of models that the final system does not use (Qwen3 1.7B/4B/8B, Qwen3-4B-Instruct, Qwen3.5-4B, Granite, Gemini, Jev, and the Round 7 4090 screens) were removed from the tree in Round 8. They are still in git history: to replay a Round 1–7 experiment, check out tag `r7-frozen`.

The cache holds conversations from the synthetic evaluation corpus and the take-home data only; no real user data.

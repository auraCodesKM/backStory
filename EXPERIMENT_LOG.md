# Experiment Log

Each entry: ID, hypothesis, baseline, changed variable, data + n, result, interpretation, decision.
Numbers are from runs in this repo unless marked. LLM outputs are cached in `llm_cache/<model>/` (keyed by request hash), so every extraction run can be replayed exactly without the model.

Hardware: MacBook Air M3, 16 GB. Ollama 0.11.11. No API-model key was available during implementation (see EXP-03 note).

---

## EXP-00 Serialization format (research phase, DONE)
- **Hypothesis:** TOON reduces injected-context tokens enough to matter.
- **Data:** identical records, n = 5 / 20 / 100; tokenizers o200k, cl100k, Qwen3, Gemma3.
- **Result:** TOON −21–26% vs compact JSON. At n=5 with its format explanation: TOON 199 vs bullets 202 (o200k). id+text bullets: 96.
- **Decision:** bullets (ADR-10). Detail: `research/SERIALIZATION_BENCHMARKS.md`.

## EXP-01 Local SLM smoke test (research phase, DONE)
- n = 6 trap conversations, zero-shot. qwen3:1.7b and llama3.2:3b: 19/19 schema-valid, 0/6 traps fully correct.
- Detail: `research/LOCAL_MODELS.md §5`.

## EXP-02 Full pipeline, qwen3:1.7b, real set (DONE, qualitative; scored in EXP-04)
- **Hypothesis:** with the production prompt + admission rules, qwen3:1.7b is usable as the extractor.
- **Data:** 30 real conversations, one call each. Rules on.
- **Result (decision counts):** 10 add, 4 supersede, 1 sensitive-consented supersede, 1 delete; drops: 26 `forget_without_evidence`, 7 duplicate, 2 subject_other_person, 1 each of opt-out, child, religion, health-no-consent, other-sensitive, assistant-source, suppressed.
  - Model emitted a forget op in 26 of 30 conversations where no deletion was requested. The evidence rule blocked all 26 (see F-01).
  - Stored memories are request summaries ("User asked for 3 names for a sourdough loaf"), not facts (F-02).
  - Wrong field binding: a running fact was written with the diabetes consent flag (F-03).
  - Latency 3.4–32 s per conversation (other agents shared the Ollama server).
- **Interpretation:** rules contained the damage, but 1.7B is not an acceptable extractor.
- **Decision:** reject qwen3:1.7b as primary. Keep as lower bound in EXP-04.

## EXP-03 qwen3:4b full pipeline, real set (RUNNING)

## EXP-04 Extraction model comparison on gold (PENDING scorer)
- Candidates available: qwen3:1.7b, qwen3:4b, llama3.2:3b (local). API models (Claude Haiku 5.5, gemini-2.5-flash-lite, gpt-5-nano) **not run: no key configured.**

## EXP-05 Retrieval A/B: all vs two_tier vs lexical vs lexical_no_tags (PENDING)

## EXP-06 Ablations: rules off, slots off, expiry off (PENDING)

## EXP-07 System 1 models (Jev, Laya) on decision set (RUNNING, separate agents)

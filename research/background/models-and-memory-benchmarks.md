# Round 7 research: models, memory benchmarks, and what applies here

Date: 2026-12-06. Hardware for every measurement: Apple M3, 8 cores, 16 GB unified memory, Ollama 0.40.21 (upgraded from 0.11.11 because Gemma 4 and Qwen 3.5 need it). Sources are primary model cards, papers and repositories; where only a secondary source was found that is stated.

## 1. Extraction model candidates

| Model | Params (active) | License | Ollama tag (size on disk) | Published instruction-following | Notes |
|---|---|---|---|---|---|
| Qwen3-4B (incumbent) | 4.0B dense | Apache 2.0 | `qwen3:4b` (2.5 GB) | IFEval 81.2 (non-thinking, from the 2507 card's comparison column) | hybrid thinking; we run `think: false` |
| Qwen3-4B-Instruct-2507 | 4.0B dense | Apache 2.0 | `qwen3:4b-instruct` (2.5 GB) | IFEval 83.4 [1] | non-thinking successor of the incumbent; same size |
| Qwen3.5-4B | 4B dense | Apache 2.0 | `qwen3.5:4b` (3.3–4.0 GB) | IFEval 89.8, IFBench 59.2 (model card, via search snippets) [2] | released 2026-03; thinks by default (we disable) |
| Qwen3.5-9B | 9B dense | Apache 2.0 | `qwen3.5:9b` (6.6 GB) | IFEval 91.5 [2] | not screened: 2× the 4B's compute on a 16 GB machine; see §5 |
| Gemma 4 E4B | 4.5B effective, 8B with per-layer embeddings | Apache 2.0 [3] | `gemma4:e4b` (≈9.5 GB default tag) | no IFEval in the card snippets found | multimodal; 128K context. **Could not be screened: the download filled the disk (14 GB free at start), see §5.** |
| Gemma 4 E2B | ≈2B effective | Apache 2.0 | `gemma4:e2b` (4.6–7.5 GB) | — | weaker sibling; not screened |
| Granite 4.1 3B | 3B dense | Apache 2.0 [4] | `granite4.1:3b` (2.1 GB) | an IFEval row appears on mirrors but the column/model mapping is unclear [4] | smallest and fastest candidate |
| Phi-4-mini-instruct | 3.8B | MIT | `phi4-mini` | — | Feb 2025; superseded by the above on the vendors' own tables; not screened |
| Nemotron 3.5 Bolt E4B | Gemma 4 E4B base + NVIDIA post-training | OpenMDW-1.1 (+ Gemma terms) [5] | `nemotron-3.5-bolt:e4b` (7.2 GB) | NVIDIA reports small gains over Gemma 4 E4B on its own conversational benchmarks [5] | same size class as Gemma 4 E4B; same disk constraint |

What the published numbers do and do not say:
- **What they cover.** IFEval and IFBench measure verifiable format constraints. That is the closest public proxy for "return this JSON schema and follow these rules".
- **What they miss.** They do not measure:
  - attribution: who a fact is about;
  - grounding: whether a stated fact is actually in the text;
  - recall of facts mentioned in passing.

  Those three are our bottlenecks (§4).
- **One relevant extraction study.** A 2026 study of small-model extraction found Qwen 3.5 4B the strongest sub-8B model on one financial extraction task, close to an 8B baseline [6]. It is a single narrow domain.

**Conclusion:** no public benchmark ranks these models for memory extraction. They have to be screened on our own labelled conversations (§5).

## 2. Memory benchmarks and systems

| Work | What it evaluates | Techniques that helped | Judge / answer model | Applicable here |
|---|---|---|---|---|
| LongMemEval (ICLR 2025) [7] | 5 abilities over long chat histories: extraction, multi-session reasoning, temporal reasoning, knowledge updates, abstention | **Fact-augmented key expansion:** index each value with extracted user facts; +9.4% recall@k and +5.4% QA on average. Session-to-round decomposition. Time-aware query expansion: +11.3% recall on temporal questions, but weak models hallucinate time ranges. | GPT-4o judge for QA; retrieval metrics need no judge | **Yes:** index on extracted atomic facts, which is what we do, and expand the index keys. Abstention is scored, as we do. Time-range extraction with a 4B model: the paper itself warns weak models get it wrong. |
| LongMemEval-V2 (ICML 2026) [8] | Agent memory for web-agent "experience": workflows, environment gotchas; 25M–115M-token histories | — | — | No: agent trajectories, not personal facts |
| LoCoMo (ACL 2024) [9] | Very long multi-session dialogues; QA, event summarisation | — | LLM judge or F1 | Partly: same task family, but QA over raw dialogue, not a privacy-filtered fact store |
| MemoryAgentBench (ICLR 2026) [10] | Accurate retrieval, test-time learning, long-range understanding, conflict resolution (later renamed selective forgetting) | Larger top-k helps retrieval (BM25 49.5% → 61% at k = 2 → 10). Conflict resolution is hard: GPT-4o-based agents reach about 60% on single-hop. | LLM judge | **Warning that updates/conflicts are the hard part** even for frontier models. A larger k trades against our must-not and irrelevant-injection constraints. |
| Mem0 paper [11] and repository [12] | LoCoMo, LongMemEval, BEAM | **2025 paper:** LLM extraction, then an LLM update step choosing ADD/UPDATE/DELETE/NOOP against similar memories. **2026 OSS:** single-pass ADD-only extraction (one call). | GPT-5 answerer and judge; Qwen 600M embedder; Qdrant | Their own move from a two-call update step to one-pass extraction matches our design. Scores are self-reported, judge-based and, by Mem0's own docs, sensitive to retrieval budget. |
| A-Mem (NeurIPS 2025) [13] | LoCoMo | Zettelkasten notes: LLM-written keywords, tags and context per memory; links between notes | LLM | **The keywords/context idea is write-time key expansion** (§6). Graph links and memory "evolution" add model calls per write. No independent reproduction found. |
| BEAM (via Mem0's harness) | 100K–10M-token conversations | — | LLM judge | No: scale far beyond one user's chat memory here |

**Common finding.** Retrieval improves by indexing memories with extra keys written at ingest time, not by adding model calls when replying. Conflict and update handling remains weak across systems.

**Not adopted:**
- graph databases (Mem0g's gain was about 2%, self-reported);
- agentic "memory evolution";
- LLM judges for our own metrics.

Our evaluator stays deterministic, so results are reproducible without an API.

## 3. Embeddings and rerankers

| Model | Size | Notes |
|---|---|---|
| potion-base-8M (model2vec, current) | 8M, static | ~0.01 ms per query, no context |
| all-MiniLM-L6-v2 (`all-minilm`) | 23M | contextual; Apache 2.0 |
| nomic-embed-text v1 | 137M | contextual; needs `search_query:`/`search_document:` prefixes |
| bge-small-en-v1.5 | 33M, 384-d, 512 tokens | MTEB-en retrieval 53.9 (aggregator) [14] |
| EmbeddingGemma | 308M | top sub-500M model on MMTEB at release (self-reported) [15] |
| Qwen3-Embedding-0.6B | 0.6B | MTEB-en v2 ≈ 71.7 (aggregator) [14] |
| Qwen3-Reranker-0.6B | 0.6B causal LM | ≈ 71 ms per query on an RTX 4090 vs 3.7 ms for MiniLM-L6 cross-encoder [16]; no CPU/M-series figures found |

Measured on our task: §6.

## 4. Diagnosis on development data (round-6 system; details in `research/rounds/round-7-failure-attribution.md`)

About 60% of end-to-end failures were the model's:
- facts never proposed;
- questions, one-off requests or other people's facts proposed as the user's;
- updates not linked.

About 20% were deterministic policy:
- the child rule dropped adults, pets and dates;
- money words were missing;
- the deletion grammar was narrow.

The architecture lost good facts by trusting the model's message index: 23 good facts in one 20-conversation screen cited an assistant message.

## 5. Extraction screening (this machine)

**Protocol** (`eval/r7/screen.py`):
- Each conversation is scored with the gold memories from earlier conversations as "existing memories". Errors therefore don't cascade, and every model sees identical inputs.
- Deterministic decoding (temperature 0, `think: false`); one call per conversation; cache keyed by model, prompt and conversation.
- Wall-clock time is the original call's, also on a cache replay.
- Data: 10 conversations of dev users p26 and p27 (45 gold-yes facts, 10 updates), the same for every model. The baseline and Qwen3-4B-Instruct-2507 were also run on 20 (p26, p27, p30, p32).
- All runs were re-scored from cache with the final admission policy (`eval/results/r7/screen10_*.json`).

**Metrics:**
- *cand R:* gold facts proposed;
- *final R:* gold facts admitted, or already stored;
- *P:* admitted items matching any gold-yes or ambiguous fact;
- *neg:* admitted items matching a gold "no";
- *upd link:* the update points at the replaced memory.

| Model | Variant | cand R | final R | P | neg | upd link | s/conv | out tok |
|---|---|---|---|---|---|---|---|---|
| qwen3:4b (round 6) | A0 | 0.733 | 0.711 | 0.771 | 0.108 | 2/10 | 50 | 914 |
| **Qwen3-4B-Instruct-2507** | A0 | 0.778 | 0.689 | 0.785 | 0.138 | **6/10** | 82* | 1241 |
| Qwen3-4B-Instruct-2507 | A1 (A0 + source located by code) | 0.778 | 0.733 | 0.779 | 0.156 | 6/10 | 82* | 1241 |
| **Qwen3-4B-Instruct-2507** | **E (evidence-grounded)** | 0.778 | 0.711 | **0.800** | 0.133 | 5/10 | **63** | 1095 |
| Granite 4.1 3B | A0 | 0.600 | 0.533 | 0.717 | 0.094 | 0/10 | 50 | 758 |
| Qwen3.5-4B | A0 | 0.667 | 0.622 | **0.898** | 0.051 | 3/10 | 56 | 1008 |
| Qwen3.5-4B | E | 0.578 | 0.556 | 0.894 | **0.021** | 1/10 | 48 | 956 |

\* Measured while another model call shared the machine (16 GB M3, swapping); the token count is the comparable cost figure.

**On 20 conversations (A0):**
- qwen3:4b: candidate recall 0.742, update links 4/17.
- Qwen3-4B-Instruct-2507: candidate recall 0.809, update links 10/17.

**Decision: Qwen3-4B-Instruct-2507 with variant E.**
- **Instruct over qwen3:4b:** more candidate recall, and the most update links. Same size, licence and download as the incumbent.
- **E over A0/A1:** same F1 (0.753 vs 0.755) with fewer wrong facts admitted and fewer output tokens. Above all, admission no longer depends on the model's message index: a fact is admitted only if its quote is in a user message, checked by code.
- **Qwen3.5-4B:** the most conservative model; it stores the fewest wrong facts. It loses on recall and updates, and thinks by default (`think: false` required). It is the fallback if precision must dominate.

**Not screened:**
- **Gemma 4 E4B and Nemotron 3.5 Bolt E4B:** the 9.5 GB download filled the disk (14 GB free at start) and was removed. They are a 4.5B-effective / 8B-total family, roughly 2× the memory of the 4B models on a 16 GB machine.
- **Qwen3.5-9B:** 6.6 GB; with the measured ~15 tokens/s at 4B, about 2× slower per conversation. Out of the 90-minute budget.
- **phi4-mini:** older than every screened model, and no instruction-following advantage on the vendors' own tables.

**Architectures B (discover then verify) and C (bounded decomposition) were not run.** Each adds at least one model call per conversation, roughly 60 s more on this machine.
- E's code-side grounding removes the failure B targets: wrong source and unsupported facts.
- Candidate recall (0.78) is already well above final recall, so a second recall-oriented call (C) would mostly add more items for admission to reject.
- This is a judgement from the screen numbers, not a measured negative result.

D (changes as events) is folded into E: `change` = new / update / ended, plus `replaces`.

**Compute used:** about 77 minutes of model time within the 90-minute budget:
- qwen3:4b, 20 conversations: about 18 minutes;
- Qwen3-4B-Instruct-2507, 20 conversations: 28 minutes;
- Granite 4.1 3B: 8 minutes;
- Qwen3.5-4B: 9 minutes;
- variant E on both advanced models: 19 minutes.

### 5b. RTX 4090 screen (Windows, round 7 continuation): the models the Mac could not run

Same harness (`eval/r7/screen.py --variant prod`, gold earlier memories, final policy re-score), all three live on one RTX 4090 with Ollama 0.40.21, so no Metal/CUDA mix. Development users only.

| Model | Params / quant / VRAM | 10 conv. F1 (P / R) | 30 more conv. F1 (P / R) | update links | p50 / p95 per conversation |
|---|---|---|---|---|---|
| Qwen3-4B-Instruct-2507 | 4.0B Q4_K_M, 3.7 GB | 0.750 (0.857 / 0.667) | 0.686 (0.817 / 0.591) | 5/10, 17/23 | 4.7 s / 7.8 s |
| **Qwen3.5-9B** | 9.0B Q4_K_M, 5.6 GB | **0.758** (0.842 / 0.689) | **0.754** (0.866 / 0.667) | 5/10, 14/23 | 5.4 s / 17.0 s |
| Gemma 4 E4B | 7.5B (4B effective) Q4_K_M | 0.708 (0.786 / 0.644) | — | 3/10 | 2.6 s / 7.2 s |

All three returned schema-valid JSON on every call. Gemma was dropped after the first 10 conversations (lowest recall and linking). The 9B was then compared end to end against the 4B on 16 development users (EXP-29, ADR-31) and adopted.

## 6. Retrieval experiments (gold memories)

**Setup** (`eval/r7/retrieval.py`):
- dev7: 23 users, 351 queries (70 of them should inject nothing).
- Gold memories at each query's point in time, with deletions and supersession applied, and every other user's memories in the same database.
- Injected = standing instructions + the method's top k.
- Scored by the corpus evaluator (`score_query`). R@1 is low for every method because standing instructions are placed first.

**Best R@5 per method at matched abstention:**

| Method | k | Threshold | R@5 | R@3 | MRR | Abstention | Irrelevant share | Must-not |
|---|---|---|---|---|---|---|---|---|
| BM25 | 3 | — | 0.499 | 0.430 | 0.321 | **0.857** | 0.151 | 0.013 |
| Round 6: BM25 ⊕ static, ≥ 0.25 | 3 | — | 0.584 | 0.488 | 0.357 | 0.729 | 0.195 | 0.013 |
| BM25 ⊕ all-minilm (gated) | 5 | ≥ 0.372 | 0.549 | 0.474 | 0.342 | 0.871 | 0.168 | 0.013 |
| BM25 ⊕ nomic-embed-text | 5 | ≥ 0.582 | 0.551 | 0.476 | 0.347 | 0.857 | 0.185 | 0.013 |
| BM25 ⊕ qwen3-embedding:0.6b (gated) | 5 | ≥ 0.363 | **0.686** | 0.564 | 0.406 | 0.786 | 0.252 | 0.025 |
| **BM25 ⊕ qwen3-embedding:0.6b (gated), adopted** | 3 | ≥ 0.399 | 0.623 | 0.523 | 0.375 | 0.814 | **0.168** | 0.025 |
| Same, with write-time keys | 5 | ≥ 0.487 | 0.607 | 0.504 | 0.371 | 0.800 | 0.204 | 0.000 |

- **Calibration across users:** thresholds are global percentiles of query–memory similarity over all dev7 users, not per user. The standard deviation of per-user R@5 for the adopted method is 0.13, vs 0.127 for round 6.
- **Latency:**
  - Static vectors: about 0.01 ms per query.
  - qwen3-embedding:0.6b: 15 ms p50, 21 ms p95 idle; 59 / 80 ms while an extraction call runs on the same machine.
  - Cold load: about 1 s.
- **Storage:** 2 KB per memory as float16 (1,024 dimensions), plus the 1 KB static vector. 6 MB at 3,000 memories in the end-to-end benchmark.
- **Negative results:**
  - EmbeddingGemma fails to load in Ollama 0.40.21.
  - Write-time keys trade abstention for recall (EXP-22).
  - No reranker was tested: Ollama serves none. The main loss here is abstention, which reordering does not fix.

## References
1. Qwen3-4B-Instruct-2507 model card. https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507
2. Qwen3.5-4B model card. https://huggingface.co/Qwen/Qwen3.5-4B ; summary of the small-model release: https://rits.shanghai.nyu.edu/ai/qwen-3-5-small-models-9b-parameters-that-beat-120b/
3. Gemma 4 model card. https://ai.google.dev/gemma/docs/core/model_card_4 ; https://huggingface.co/google/gemma-4-E4B-it
4. Granite 4.1 3B. https://huggingface.co/ibm-granite/granite-4.1-3b ; https://www.ibm.com/granite/docs/models/granite4-1
5. NVIDIA Nemotron 3.5 Bolt E4B. https://research.nvidia.com/labs/nemotron/NVIDIA-Nemotron-3.5-Bolt-E4B-4GB/
6. How Small Can You Go? LoRA fine-tuning 270M–8B models for merchant information extraction. https://arxiv.org/html/2606.08051v1
7. Wu et al., LongMemEval, ICLR 2025. https://arxiv.org/abs/2410.10813 ; https://github.com/xiaowu0162/LongMemEval
8. LongMemEval-V2. https://xiaowu0162.github.io/longmemeval-v2/ ; https://arxiv.org/pdf/2605.12493
9. Maharana et al., LoCoMo, ACL 2024. https://aclanthology.org/2024.acl-long.747/
10. Hu, Wang, McAuley, MemoryAgentBench. https://arxiv.org/abs/2507.05257
11. Chhikara et al., Mem0. https://arxiv.org/abs/2504.19413
12. Mem0 memory benchmarks. https://github.com/mem0ai/memory-benchmarks ; https://mem0.ai/research
13. Xu et al., A-Mem, NeurIPS 2025. https://arxiv.org/abs/2502.12110
14. Embedding comparisons (aggregators; not same-hardware). https://supermemory.ai/blog/best-open-source-embedding-models-benchmarked-and-ranked/ ; https://research.aimultiple.com/open-source-embedding-models
15. EmbeddingGemma. https://arxiv.org/abs/2509.20354
16. DualView (reranker latency table). https://arxiv.org/pdf/2605.18767

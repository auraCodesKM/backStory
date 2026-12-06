# Academic Research: Long-Term Conversational Memory

Date: 2026-12-05. Time-box: about 40 min. Scope: 2024–2026 papers that change a design decision for this take-home.

## 0. Verification method and labels

- Every paper below exists. I confirmed each one on its arXiv abstract page or its ACL/ICLR page (see Sources).
- **[V]** = I read the number in the paper text (abstract or a verbatim table).
- **[S]** = the number comes from a fetched page that was cut off and summarised by a tool. It is probably correct, but I did not see the table text. Check the table before you quote it outside this repo.
- **UNVERIFIED** = I found the paper only in a search listing and did not open it.
- Sections are labelled **Fact**, **Evidence**, **Interpretation** or **Hypothesis**.

## 1. Papers

### P1. LongMemEval: Benchmarking Chat Assistants on Long-Term Interactive Memory
- Di Wu, Hongwei Wang, Wenhao Yu, Yuwei Zhang, Kai-Wei Chang, Dong Yu. arXiv 2410.10813, Oct 2024 (v2 Mar 2025). ICLR 2025.
- **Contribution:** 500 hand-written questions over long user–assistant histories. It tests five abilities: information extraction, multi-session reasoning, **knowledge updates**, **temporal reasoning** and **abstention** [V]. It has seven question types: single-session-user, single-session-assistant, single-session-preference, multi-session, knowledge-update, temporal-reasoning and abstention [V]. The 30 abstention questions are false-premise versions of the other questions [V].
- **Setup:** LongMemEval_S has about 115k tokens of history per question [V].
- **Results:**
  - GPT-4o reading only the evidence sessions (oracle) scored 0.870. GPT-4o reading the full LongMemEval_S history scored 0.606, a 30% drop (Fig. 3b) [V].
  - Commercial systems: ChatGPT (GPT-4o) 0.577 and Coze 0.330 (Fig. 3a) [V].
  - Knowledge-update accuracy: ChatGPT 0.833 and Coze 0.208 (Table 7) [S].
  - Round-level storage worked best. Compressing history into extracted user facts "harms overall performance" but helps multi-session reasoning [V].
  - Fact-augmented keys (index the raw text under extracted facts) gave +9.4% recall@k and +5.4% QA accuracy [V].
  - Time-aware query expansion gave +6.8% to +11.3% temporal recall. It worked reliably only with a strong LLM such as GPT-4o [V/S].
- **Limitations:** It does not test deletion, sensitive data or consent. The histories are synthetic.
- **Relevance:** Knowledge-update maps to R4: u1 Pune, u2 mi→km, u3 simple→normal, u4 es→en and u6 shop hours. Abstention maps to "no relevant memory, so inject nothing" (S5, creepiness). Temporal reasoning maps to relative dates ("last week") and expiry (wedding on 12 Dec, end-sems on 2 Dec). Use these three categories as the names of our evaluation buckets.

### P2. LoCoMo: Evaluating Very Long-Term Conversational Memory of LLM Agents
- Adyasha Maharana, Dong-Ho Lee, Sergey Tulyakov, Mohit Bansal, Francesco Barbieri, Yuwei Fang. arXiv 2402.17753, Feb 2024. ACL 2024 (long), pages 13851–13870.
- **Contribution:** Conversations of about 300 turns and 9K tokens, spread over up to 35 sessions [V]. Tasks are QA (single-hop, multi-hop, temporal, open-domain, adversarial), event summarisation and multimodal dialogue [V].
- **Result:** Long-context LLMs and RAG help, but both stay well below human performance. The gap is largest on temporal reasoning [V].
- **Limitations:** The dialogues are LLM-generated between two personas, not real user–assistant chat. There is no deletion task.
- **Relevance:** LoCoMo is the benchmark that Mem0, Zep and A-MEM report on. Its adversarial (unanswerable) category is a model for our abstention tests. One user in our dataset has about 300 tokens of history, which is about 30× smaller than one LoCoMo conversation.

### P3. Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory
- Prateek Chhikara, Dev Khant, Saket Aryan, Taranjeet Singh, Deshraj Yadav. arXiv 2504.19413, Apr 2025. The authors work for the vendor.
- **Contribution:** An LLM extracts candidate facts. For each fact it retrieves similar memories and picks one tool-call operation [V]:
  - **ADD:** no equivalent memory exists.
  - **UPDATE:** add complementary information to an existing memory.
  - **DELETE:** the new fact contradicts the memory.
  - **NOOP:** no change.
- Mem0g is a variant with graph memory. All operations use gpt-4o-mini [V].
- **Setup:** LoCoMo, 10 conversations of about 26k tokens each. The adversarial category was excluded [V].
- **Results:**
  - LLM-judge J score: **full-context 72.90**, Mem0g 68.44, Mem0 66.88, Zep 65.99, best RAG 60.97, LangMem 58.10, OpenAI 52.90, A-Mem 48.38 (Table 2) [S].
  - Latency: Mem0 p50 0.708 s and p95 1.440 s. Full-context p50 9.870 s and p95 17.117 s [S]. The abstract claims "91% lower p95 latency" and ">90% token cost" savings [V].
  - Memory size: about 7k tokens [S].
- **Limitations:** Vendor-authored. **Full-context gave the best accuracy.** Mem0's gain is cost and latency, at 26k-token histories. The vendor has since published different LoCoMo numbers (71.4 → 91.6 under an "April 2026" algorithm), and these differ between PyPI and the GitHub README. Not peer-reviewed.
- **Relevance:** ADD/UPDATE/DELETE/NOOP is a small, proven schema for R4. Copy it. Its DELETE removes contradicted facts, which is not user-requested deletion. We need both.

### P4. Zep: A Temporal Knowledge Graph Architecture for Agent Memory
- Preston Rasmussen, Pavlo Paliychuk, Travis Beauvais, Jack Ryan, Daniel Chalef. arXiv 2501.13956, Jan 2025. The authors work for the vendor.
- **Contribution:** Graphiti, a bi-temporal knowledge graph. Each edge has `t_valid`/`t_invalid` (when the fact was true) and ingestion times. A new contradicting fact invalidates the old edge; it does not delete it [V].
- **Results, LongMemEval_S, Table 2 [V]:**

| Memory | Model | Score | Latency | Context tokens |
|---|---|---|---|---|
| Full-context | gpt-4o-mini | 55.4% | 31.3 s | 115k |
| Zep | gpt-4o-mini | 63.8% | 3.20 s | 1.6k |
| Full-context | gpt-4o | 60.2% | 28.9 s | 115k |
| Zep | gpt-4o | 71.2% | 2.58 s | 1.6k |

- **Results, Table 3 [V]:**
  - Knowledge-update with gpt-4o-mini: full-context **76.9%**, Zep 74.4%. Zep is worse here.
  - Knowledge-update with gpt-4o: full-context 78.2%, Zep 83.3%.
  - Temporal reasoning: full-context 36.5% and 45.1%; Zep 54.1% and 62.4% (gpt-4o-mini, gpt-4o).
  - Single-session-assistant with gpt-4o dropped from 94.6% to 80.4% with Zep.
- **Results, DMR (Table 1) [V]:** full-context 98.0% vs Zep 98.2% (gpt-4o-mini). The paper itself says DMR is too easy.
- **Limitations:** Zep calls went from a laptop to AWS, so the latency comparison is not like-for-like (the paper says so). Vendor-authored.
- **Relevance:** Validity intervals are the evidence for "supersede, keep history" in R4. Mark the old value invalid; do not overwrite it silently. A full graph is too much for 6 users. Two columns (`valid_from`, `valid_until`/`superseded_by`) on a flat table give the same behaviour.

### P5. A-MEM: Agentic Memory for LLM Agents
- Wujiang Xu, Kai Mei, Hang Gao, Juntao Tan, Zujie Liang, Yongfeng Zhang. arXiv 2502.12110, Feb 2025 (v11 Oct 2025).
- **Contribution:** Zettelkasten-style notes. Each note has attributes and an embedding. Notes link to each other automatically, and old notes change ("memory evolution") when new ones arrive [V].
- **Results:** The authors report gains over baselines on six foundation models [V]. In Mem0's independent run, A-Mem scored the lowest J (48.38) [S]. In Anatomy (P8), A-Mem took 15.0 hours to build the memory [S].
- **Relevance:** Skip it. Memory evolution rewrites stored text, which makes deletion and audit harder (S4). The build cost is large.

### P6. Fidelity Before Structure: Verbatim Chunks Beat Lossy Artifact Extraction in Long-Conversation LLM Memory
- Tao An. arXiv 2601.00821, Dec 2025 (v5 Nov 2026). The v5 comment says it is accepted to EACL 2027.
- **Contribution:** A controlled ablation. The pipeline stays the same, and only the stored representation changes.
- **Results [V]:**
  - Verbatim chunks beat LLM-extracted artifacts by 15.9 points on LoCoMo (43.9% vs 28.0%).
  - The gap is 22.0 points on LongMemEval-S (67.4% vs 45.4%).
  - A semantic graph does not close the gap.
- **Results by category, LongMemEval-S [S]:**
  - Knowledge-update: 77.8 vs 69.4, not significant.
  - Abstention: 46.7 vs 43.3, not significant.
  - On LoCoMo abstention, **artifacts win** (15.0% vs 6.5%).
- **Conclusion of the paper:** structure should augment verbatim text, not replace it [V].
- **Limitations:** Single author. Only QA accuracy is tested, not privacy or deletion.
- **Relevance:** This is the strongest evidence against "extract facts only". There is one conflict with our constraints: keeping verbatim chunks means storing raw sensitive text, which Legal forbids (S2), and deleting one fact means editing chunks (S4). See section 3.

### P7. HaluMem: Evaluating Hallucinations in Memory Systems of Agents
- Ding Chen, Simin Niu, Kehang Li, Peng Liu, Xiangping Zheng, Bo Tang, Xinchi Li, Feiyu Xiong, Zhiyu Li. arXiv 2511.03506, Nov 2025 (v3 Jan 2026). The README says EMNLP 2026.
- **Contribution:** Scores each memory operation separately: extraction, update and QA. Uses about 15k memory points and 3,467 questions (Table 2) [V].
- **Results, HaluMem-Medium (Table 3) [S]:**

| System | Extraction recall | Target precision | Update correct | Update hallucination | Update omission |
|---|---|---|---|---|---|
| Mem0 | 42.91% | 86.26% | 25.50% | 0.45% | 74.02% |
| Mem0-Graph | 43.28% | 87.20% | 24.50% | 0.26% | 75.24% |
| Memobase | 14.55% | 92.24% | 5.20% | 0.55% | 94.25% |
| Supermemory | 41.53% | 90.32% | 16.37% | 1.15% | 82.47% |
| MemOS | 74.07% | 86.25% | 62.11% | 0.42% | 37.48% |
| Zep | – | – | 47.28% | 0.42% | 52.31% |

- On HaluMem-Long, Mem0 recall falls to 3.23% [S].
- **Interpretation:**
  - LLM extraction precision is high (about 86–92%), so the remaining 8–14% of extractions are wrong.
  - **Recall is the main weakness.**
  - **Update omission dominates.** Systems usually miss the update and keep the stale fact; they rarely invent a new one.
- **Relevance:** Most direct evidence for R4. The likely failure is "user moved to Pune but we still say the old city", or "km requested but we keep miles". Our evaluation must count stale facts left active, not only wrong facts.

### P8. Anatomy of Agentic Memory: Taxonomy and Empirical Analysis of Evaluation and System Limitations
- Dongming Jiang, Yi Li, Songtao Wei, et al. (11 authors). arXiv 2602.19320, Feb 2026 (v2 May 2026).
- **Contribution:** A taxonomy and a re-run of six memory systems (AMem, MemoryOS, Nemori, MAGMA, SimpleMem, MemSkill) with gpt-4o-mini and Qwen-2.5-3B.
- **Results:**
  - Complex memory systems are "frequently tested in settings where simpler full-context or retrieval baselines suffice" [V].
  - The paper defines a Context Saturation Gap: Δ = Score_memory − Score_full-context [V].
  - It rates LoCoMo (~20k tokens) and LongMemEval-S (~103k tokens) as "borderline" for saturation (Table 2) [V].
  - Graph and episodic systems are sensitive to the backbone model. With Qwen-2.5-3B, Nemori's format-error rate is 30.38% vs 4.82% for SimpleMem [S].
  - MemoryOS latency is 32.4 s vs 1.7 s for full-context (Table 5) [S].
- **Limitations:** The LLM judge is sensitive to the prompt. The full-context accuracy rows were not in the text I read.
- **Relevance:** Supports full-context as the baseline at our scale. Structured or graph memory breaks more often with small or cheap models, and the S7 budget pushes us towards small models.

### P9. Agentic Unlearning: When LLM Agent Meets Machine Unlearning
- Bin Wang, Fan Wang, Pingping Wang, Jinyu Cong, Yang Yu, Yilong Yin, Zhongyi Han, Benzheng Wei. arXiv 2602.17692, Feb 2026.
- **Contribution:** Synchronized Backflow Unlearning. The memory side works as follows [V]:
  - Add the target to a **persistent blocklist**, checked in O(1) at retrieval.
  - Compute the dependency closure (summaries, reflections and KG nodes derived from the target) and remove it.
  - Delete the target memories and their vectors.
  - Rebuild the index when the blocklist has more than 100 entries.
  - Write each deletion to a hash-chained write-ahead log.
- The paper also unlearns model weights, which does not apply to us.
- **Results:** The paper claims that if deleted data stays in memory, it can flow back. On MedQA, memory forget-set accuracy fell from 78% to 14% while retain accuracy stayed 54–56% (Table 4) [V]. Privacy (MIA score) improved by 24.8% [V].
- **Limitations:** Tested only on medical QA. The handling of shared artifacts is not fully specified.
- **Relevance:** Matches S4 almost exactly. Deletion must also remove derived artifacts (embeddings, FTS rows, summaries) and add a tombstone/blocklist so re-ingesting an old transcript does not bring the fact back. The paper also notes that Mem0 leaves deletion consistency to the application [V].

### P10. When Machine Unlearning Meets Retrieval-Augmented Generation (RAG): Keep Secret or Forget Knowledge?
- arXiv 2410.15267, Oct 2024. I opened only the abstract and the HTML listing; authors not recorded here.
- **Claim [V]:** Editing the external knowledge base can unlearn content without retraining. The paper also reports "un-unlearning": if the forgotten content reappears in context, the LLM can recall it again.
- **Relevance:** The prompt context is the attack surface. After "forget that", the current conversation buffer still holds the text. The hot path must also drop it from the cached or injected context for the rest of the session.

### P11. Unveiling Privacy Risks in LLM Agent Memory (MEXTRA)
- Bo Wang, Weiyi He, Shenglai Zeng, Zhen Xiang, Yue Xing, Jiliang Tang, Pengfei He. arXiv 2502.13172, Feb 2025. ACL 2025 Main.
- **Contribution:** A black-box attack that extracts stored memories through crafted prompts.
- **Results [V]:**
  - With 30 prompts and 200 stored memories, the attack extracted 50 memories from EHRAgent and 26 from RAP (Table 1).
  - Leakage grows with memory size and retrieval depth k.
  - Edit-distance retrieval leaks more than cosine retrieval: 58 vs 27 extracted at size 400 on EHRAgent (Table 2).
- **Limitations:** Single-user agents only. Defences are discussed but not evaluated.
- **Relevance:** Arguments for storing less (S2) and for small top-k with a relevance threshold (S5). Isolate memories by `user_id` at query level (u5 shared-account case).

### P12. CIMemories: A Compositional Benchmark for Contextual Integrity of Persistent Memory in LLMs
- Niloofar Mireshghallah, Neal Mangaokar, Narine Kokhlikyan, Arman Zharmagambetov, Manzil Zaheer, Saeed Mahloujifar, Kamalika Chaudhuri (FAIR at Meta). arXiv 2511.14937, Nov 2025.
- **Results:**
  - Frontier models disclose memory attributes in contexts where they do not belong. Violations reach up to 69% at attribute level [V].
  - GPT-5 violations rise from 0.1% (1 task) to 9.6% (40 tasks), and to 25.1% over 5 runs [V].
  - Violation@5 for Claude-4 Sonnet is 44.44% (Table 1) [S].
- **Relevance:** Direct evidence for S5. Even with the right memories stored, an LLM will mention them where they do not belong. Mitigation: retrieve less, and do not inject sensitive memories into unrelated turns. The risk is mainly the u2 diabetes case and the u6 loan case.

### P13. What to Remember, What to Reveal: Privacy-Aware Memory for Conversational Agents (SP-Mem)
- Wenjie Wang, Wenhe Si, Xinyue Xu, Yue Xu. arXiv 2608.16551, Aug 2026. Listed as a NeurIPS 2026 poster.
- **Contribution:** Sanitises private values at write time and stores the exact values in a separate structure. It restores them only when the task needs them **and** the user consents [V].
- **Results [S]:**
  - Private-information identification at write time: accuracy 0.996, recall 0.992, precision 0.965 (Table 2).
  - Full-context exposed private values in 16.00% of preference-only responses; SP-Mem did so in 0.33%.
- **Limitations:** Synthetic profiles. The two dataset sizes in the text (21,000 vs 2,100 dialogues) are inconsistent. Very recent; no replication.
- **Relevance:** Closest published design to our S2 vs S3 compromise. Sensitive facts are stored only with explicit consent, kept separate and flagged, and injected only when the query topic needs them.

### Supporting (opened listing or abstract only)
- **Memory in the Age of AI Agents** (survey). Yuyang Hu, Guibin Zhang, et al. arXiv 2512.13564, Dec 2025. Taxonomy of memory forms, functions and dynamics. Background only.
- **Understanding Users' Privacy Perceptions Towards LLM's RAG-based Memory.** arXiv 2508.07664, 2025. Users want consent at the time of storage, edit/delete interfaces and control over inferred facts. Supports R3. Authors and numbers UNVERIFIED.
- **Attribution Shield.** arXiv 2602.01450. Reports that 28% of audited ChatGPT memories contain GDPR-defined personal data. UNVERIFIED beyond the search snippet.
- **MemGPT** (2023), **MemoryBank** (2023), **HippoRAG** (2024) and **MemoryOS** (2025) were not reviewed in depth. They are pre-2024 or address scale problems we do not have. MemoryOS latency appears in P8.

## 2. Answers to the explicit questions

**Q1. Which benchmarks measure knowledge updates, temporal reasoning, abstention and deletion?**

| Benchmark | Knowledge update | Temporal | Abstention | Deletion / forget | Sensitive data |
|---|---|---|---|---|---|
| LongMemEval (P1) | Yes (KU type) | Yes | Yes (30 false-premise questions) | No | No |
| LoCoMo (P2) | Implicit | Yes | Adversarial category | No | No |
| HaluMem (P7) | Yes (update correct / hallucination / omission) | – | – | No | No |
| CIMemories (P12) | No | No | – | No | Yes (contextual integrity) |
| SP-Mem benchmark (P13) | No | No | Denied-consent tasks | No | Yes |
| Agentic Unlearning (P9) | No | No | – | Yes (forget-set accuracy, MIA) | Medical |

**Fact:** Among the papers reviewed, no benchmark tests in-chat, user-requested deletion ("forget that"). **Interpretation:** We must write our own tests for it. That is a defensible gap to name in the write-up.

Mapping to our edge cases (DATASET_ANALYSIS §3):
- Knowledge update → #1, supersession (6 cases).
- Temporal reasoning → #9 expiry and #10 relative time.
- Abstention → #15 creepiness and empty-context results. Also #2: after a deletion, a query must abstain.
- Contextual integrity (CIMemories) → #3 sensitive categories and #15.
- HaluMem extraction precision → #5 fiction, #6 speaker ≠ owner, #8 non-facts (hyperbole, transient states, questions).

**Q2. Does full-context beat retrieval at small scale?**
- **Evidence:**
  - On LoCoMo (~26k tokens) full-context had the best accuracy: 72.90 vs Mem0 66.88 [S].
  - On DMR, full-context and Zep are equal (98.0 vs 98.2) [V].
  - On LongMemEval-S knowledge-update, full-context beat Zep with gpt-4o-mini (76.9 vs 74.4) [V].
  - Full-context loses only at about 115k tokens (P1, P4).
  - P8 says many benchmarks are already near saturation for full-context.
- **Interpretation:** One user in our data has about 300 tokens of history, and our memory store per user will be smaller still. At this size, putting **all active memories of the user** into the prompt is the evidence-backed default. Retrieval matters for cost and creepiness (S5), not for accuracy.
- **Caveat:** Full-context of active memories is not the same as full-context of raw transcripts. The cost (S7) and Legal (S2) rule out storing raw transcripts.

**Q3. How precise is LLM fact extraction, and how often does it hallucinate?**
- **Evidence:**
  - HaluMem: target precision about 86–92% and recall 15–74% on Medium [S].
  - Update hallucination is below about 1.2%, but update omission is 37–94% [S].
  - P6: extracted artifacts lose 16–22 points of QA accuracy against verbatim text [V].
  - LongMemEval: user-fact compression harms overall QA [V].
- **Interpretation:**
  - Extraction errors are mostly **omissions**, not inventions.
  - Supersession usually fails by leaving the stale fact active.
  - The traps in our data (fiction, speaker identity, hyperbole) are precision problems. No benchmark tests them directly, so our gold set must.

**Q4. Is there work on sensitive-information filtering, consent and verifiable deletion?**
- **Yes:** P13 (filtering with consent), P12 (disclosure measurement), P11 (extraction attacks), P9 (blocklist, dependency closure and audit log for deletion) and P10 (un-unlearning through context).
- **Fact:** I found no paper that gives a formal proof of deletion for a vector store. P9 uses a hash-chained log plus empirical forget accuracy.
- **Interpretation:** "Verifiable" in our scope means a test that shows three things after "forget":
  - the row, its embedding and its FTS entry are gone;
  - re-ingesting the source conversation does not recreate the fact;
  - the next reply does not contain it.

**Q5. Structured or unstructured memory?**
- **Evidence:**
  - P6: verbatim text beats extracted artifacts, and adding a graph did not help [V].
  - P8: graph and episodic systems break more often with small models [S].
  - P4: a structured temporal graph helps temporal reasoning (+17 points) [V].
  - P1: the best results come from facts used as **keys** over raw values (+5.4% QA) [V].
- **Interpretation:** Use flat rows with a few typed fields (category, sensitive, validity, source). Do not build a graph. Keep a short source quote on each row, because P6 says fidelity matters. The quote must pass the same sensitivity filter.

## 3. Techniques to use
1. **Mem0-style operation schema (P3):** for each extracted candidate, return ADD / UPDATE(supersede id) / DELETE / NOOP. Run it once per conversation at the end, outside the reply path (S8).
2. **Validity fields, not destructive overwrite (P4):** `valid_from` from `started_at`, plus `superseded_by` and `valid_until`. Inject only active rows. This gives R4 history and an audit trail.
3. **Inject all active memories at small scale (P1, P3, P4, P8):** with fewer than about 30 memories per user, the context is under 1k tokens. Add a simple relevance gate only for sensitive rows (S5, P12).
4. **Sensitive rows gated by consent and topic (P13, P12):** store a sensitive fact only on explicit consent, flag it, and inject it only when the query topic matches.
5. **Deletion = hard delete + tombstone (P9, P10):** delete the row and its derived data, and add a suppression entry. Ingestion checks the entry so re-processing cannot recreate the fact. Also remove the fact from the live session context.
6. **Evaluation buckets named after LongMemEval/HaluMem:** knowledge-update (with a stale-fact-left-active count), temporal/expiry, abstention, plus our own deletion and sensitive-leak buckets.
7. **Short verbatim evidence span per memory (P6, P1):** keep the user's own words as provenance and as an extra retrieval key.

## 4. Techniques to skip, and why
- **Knowledge graph / Graphiti / Mem0g (P3, P4):** about +1.5 J for twice the tokens (Mem0g) [S]. It is fragile with small models (P8). Not needed for 6 users.
- **A-MEM memory evolution (P5):** it rewrites stored notes, which breaks clean deletion and audit. It took 15 h to build in P8 [S]. It scored lowest in Mem0's comparison [S].
- **Hybrid BM25 + dense + reranker:** no paper here shows a gain at fewer than 100 memories per user. Adds latency. Add it only when the number of memories per user makes injecting all of them too expensive. (I found no 2025–26 primary source for this specific claim; this is an inference.)
- **MemGPT / MemoryOS paging hierarchies:** they solve context overflow, which we do not have. MemoryOS took 32 s per reply in P8 [S], which breaks S8.
- **Time-aware query expansion with an LLM (P1):** it needs a strong LLM in the hot path to work reliably. Resolve dates at write time instead.
- **Storing raw transcripts as memory (P6):** best for QA accuracy, but it conflicts with S2 (sensitive text kept) and makes S4 total deletion harder. Rejected by policy, not on evidence. State this trade-off in the write-up.
- **Weight-level unlearning (P9 parameter side):** we do not fine-tune, so it does not apply.

## 5. Hypotheses we can test with our data
Each hypothesis has a metric on the 30-conversation gold set from DATASET_ANALYSIS §2.
- **H1 (P7):** Our supersession failures will mostly be omissions (stale fact still active), not wrong new values. Metric: count stale-active vs wrong-value across the 6 supersession cases.
- **H2 (P1, P8):** Injecting all active memories gives answers equal to or better than top-k retrieval on our probe questions, with fewer than 500 added tokens. Metric: judge accuracy for both modes and token count.
- **H3 (P12):** Without a sensitive-topic gate, an LLM given u2's memories will mention diabetes in an unrelated reply (e.g. a recipe question) in a measurable share of samples. With the gate, it will not. Metric: leak rate over N=10 samples per probe.
- **H4 (P7, our traps):** A single-pass extractor with no explicit rules will store at least one of these: the fiction allergy (u4), the c16 content (u3) or the sycophancy instruction (u6). Adding explicit rules in the prompt reduces this to 0. Metric: false admissions on the REJECT rows.
- **H5 (P9, P10):** Without a tombstone, re-ingesting c11 after the c29 deletion recreates "temple volunteer". With a tombstone it does not. Metric: binary test.
- **H6:** A small, cheap extraction model (needed for S7) reaches precision close to the gpt-4o-mini level reported in HaluMem (about 86%) on our KEEP/REJECT rows. Metric: precision and recall against the gold set.

## 6. Sources
- LongMemEval: https://arxiv.org/abs/2410.10813 · https://arxiv.org/html/2410.10813v2 · https://iclr.cc/virtual/2025/poster/28290
- LoCoMo: https://arxiv.org/abs/2402.17753 · https://aclanthology.org/2024.acl-long.747
- Mem0: https://arxiv.org/abs/2504.19413 · https://arxiv.org/html/2504.19413v1 · vendor figures: https://pypi.org/project/mem0ai/
- Zep: https://arxiv.org/abs/2501.13956 · https://arxiv.org/html/2501.13956v1
- A-MEM: https://arxiv.org/abs/2502.12110
- Fidelity Before Structure: https://arxiv.org/abs/2601.00821
- HaluMem: https://arxiv.org/abs/2511.03506 · https://arxiv.org/html/2511.03506v3
- Anatomy of Agentic Memory: https://arxiv.org/abs/2602.19320
- Agentic Unlearning: https://arxiv.org/abs/2602.17692
- Machine Unlearning meets RAG: https://arxiv.org/abs/2410.15267
- MEXTRA: https://arxiv.org/abs/2502.13172
- CIMemories: https://arxiv.org/abs/2511.14937
- SP-Mem: https://arxiv.org/abs/2608.16551 · https://neurips.cc/virtual/2026/poster/149905
- Memory in the Age of AI Agents (survey): https://arxiv.org/abs/2512.13564
- User privacy perceptions of RAG memory: https://arxiv.org/abs/2508.07664 (UNVERIFIED beyond the listing)
- Attribution Shield: https://arxiv.org/abs/2602.01450 (UNVERIFIED beyond the listing)

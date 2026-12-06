# Sources

Consolidated from the Sources section of each research document. Each document keeps its own list; this file is the index. Date of access: 2026-12-05 unless stated.

## Orchestrator spot-checks (main session)

| Claim | Check | Result |
|---|---|---|
| arXiv 2511.03506 HaluMem | arXiv API `id_list` | VERIFIED: title matches, v3 2026-01-05 |
| arXiv 2601.00821 Fidelity Before Structure | arXiv API | VERIFIED: published 2025-12-23 |
| arXiv 2602.17692 Agentic Unlearning | arXiv API | VERIFIED: published 2026-02-06 |
| arXiv 2511.14937 CIMemories | arXiv API | VERIFIED: published 2025-11-18 |
| arXiv 2608.16551 SP-Mem | arXiv API title search | VERIFIED: published 2026-08-17 (`id_list` lookup returned empty once; title search confirms) |
| arXiv 2512.13564 Memory in the Age of AI Agents | arXiv API | VERIFIED: published 2025-12-15 |
| Mem0 delete writes deleted text to `history` | `mem0ai/mem0` @ `cae3d8c` (2026-11-27), `mem0/memory/main.py` `_delete_memory` (~L2116-2138): `prev_value` passed to `db.add_history(..., "DELETE", is_deleted=1)` | VERIFIED in source |
| Mem0 extraction prompt includes health/wellness | `mem0/configs/prompts.py` L23: "Monitor Health and Wellness Preferences" | VERIFIED in source |
| Claude Haiku 5.5 price $0.10 / $0.50 per MTok; structured outputs via `output_config.format` | Anthropic `claude-api` skill model table (cached 2026-11-03) | VERIFIED (first-party table; recheck live pricing page before final cost claim) |

## From COMPETITOR_ANALYSIS.md


| Title | URL | Supports |
|---|---|---|
| Mem0 prompts.py (main) | https://github.com/mem0ai/mem0/blob/main/mem0/configs/prompts.py | Extraction prompts, ADD-only, "when in doubt", "publicly available sources" line |
| Mem0 main.py (main) | https://github.com/mem0ai/mem0/blob/main/mem0/memory/main.py | V3 pipeline, hash dedup, delete path, threshold 0.1, expiration_date, BM25 |
| Mem0 storage.py (main) | https://github.com/mem0ai/mem0/blob/main/mem0/memory/storage.py | history + messages tables |
| Mem0 paper | https://arxiv.org/abs/2504.19413 | Vendor latency/token claims (not re-fetched) |
| Graphiti repo @736cc2a | https://github.com/getzep/graphiti | edge_operations.py contradiction, remove_episode, search_config, group_id |
| Zep paper | https://arxiv.org/abs/2501.13956 | Vendor DMR/LongMemEval claims (not re-fetched) |
| Zep blog: Is Mem0 really SOTA | https://blog.getzep.com/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/ | Zep side of dispute (via search summary) |
| Mem0 blog: AI memory benchmarks | https://mem0.ai/blog/ai-memory-benchmarks | Mem0 side (listed in search; not read) |
| LangMem repo | https://github.com/langchain-ai/langmem | `_MEMORY_INSTRUCTIONS`, `enable_deletes=False`, namespace |
| Letta base tools | https://docs.letta.com/guides/agents/base-tools | Memory tool names |
| Letta archival memory | https://docs.letta.com/guides/agents/archival-memory | Archival insert/search |
| Supermemory graph memory | https://supermemory.ai/docs/concepts/graph-memory | updates/extends/derives, expiry |
| Supermemory review (third party) | https://zby.github.io/commonplace/agent-memory-systems/reviews/supermemory/ | Engine logic closed (secondary) |
| OpenAI Memory FAQ | https://help.openai.com/en/articles/8590148-memory-faq | Delete scope, Temporary Chat, BAA, 30-day log (variant) |
| OpenAI: Memory and new controls for ChatGPT | https://openai.com/index/memory-and-new-controls-for-chatgpt/ | Sensitive-info steering (UNVERIFIED this session) |

## From ACADEMIC_RESEARCH.md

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

## From LOCAL_MODELS.md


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

## From EVALUATION_PLAN.md


- Maharana, A., et al. (2024). Evaluating Very Long-Term Conversational Memory of LLM Agents (LoCoMo). arXiv:2402.17753. https://arxiv.org/abs/2402.17753
- Wu, D., et al. (2025). LongMemEval: Benchmarking Chat Assistants on Long-Term Interactive Memory. ICLR 2025. arXiv:2410.10813. https://arxiv.org/abs/2410.10813 , code https://github.com/xiaowu0162/LongMemEval
- Xu, J., Szlam, A., Weston, J. (2021). Beyond Goldfish Memory: Long-Term Open-Domain Conversation (MSC). arXiv:2107.07567. https://arxiv.org/abs/2107.07567
- Packer, C., et al. (2023). MemGPT: Towards LLMs as Operating Systems (DMR task). arXiv:2310.08560. https://arxiv.org/abs/2310.08560
- ConvoMem Benchmark: Why Your First 150 Conversations Don't Need RAG (2025). arXiv:2511.10523. https://arxiv.org/abs/2511.10523
- Penfield Labs (vendor audit, unverified; title abbreviated). LoCoMo answer-key audit. https://dev.to/penfieldlabs/we-audited-locomo-64-of-the-answer-key-is-wrong-and-the-judge-accepts-up-to-63-of-intentionally-33lg
- Mnemosyne (2025), notes on LoCoMo gold-answer errors. arXiv:2510.08601. https://arxiv.org/abs/2510.08601
- Zheng, L., et al. (2023). Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena (judge biases). arXiv:2306.05685. https://arxiv.org/abs/2306.05685
- Serialization results: research/studies/serialization-benchmarks.md

## From SERIALIZATION_BENCHMARKS.md


- TOON spec, version 4.4 Working Draft: https://github.com/toon-format/spec
- TOON reference implementation (TypeScript, npm `@toon-format/toon` 4.4.0): https://github.com/toon-format/toon , https://toonformat.dev
- TOON official Python port (`toon-format` 1.2.0): https://github.com/toon-format/toon-python
- Matveev, I. (2026). Token-Oriented Object Notation vs JSON: A Benchmark of Plain and Constrained Decoding Generation. arXiv:2603.03306. https://arxiv.org/abs/2603.03306
- Kutschka, L., Geiger, B. (2026). Notation Matters: A Benchmark Study of Token-Optimized Formats in Agentic AI Systems. arXiv:2605.29676. https://arxiv.org/abs/2605.29676
- tiktoken: https://github.com/openai/tiktoken
- Qwen3 tokenizer: https://huggingface.co/Qwen/Qwen3-0.6B
- Gemma 3 tokenizer mirror: https://huggingface.co/unsloth/gemma-3-1b-it (original, gated: https://huggingface.co/google/gemma-3-1b-it)

## From PRODUCTION_ARCHITECTURE.md


Checked in this session (search results or official pages):
- SQLite FTS5 (external content tables, `delete` command, `secure-delete` option): https://sqlite.org/fts5.html
- SQLite 3.42 release adding FTS5 secure-delete: https://www.phoronix.com/news/SQLite-3.42
- `secure_delete` pragma does not scrub FTS shadow tables; FTS5 option does: https://antonz.org/sqlite-secure-delete/
- sqlite-vec (pre-v1, brute-force KNN only): https://github.com/asg017/sqlite-vec
- pgvector: exact search by default without an index; HNSW `ef_search` default 40: https://github.com/pgvector/pgvector ; https://neon.tech/docs/extensions/pgvector
- PostgreSQL Row Security Policies (BYPASSRLS, owner bypass, FORCE, default deny): https://www.postgresql.org/docs/current/ddl-rowsecurity.html
- RLS footguns (owner bypass): https://www.bytebase.com/blog/postgres-row-level-security-footguns/
- OWASP Top 10 for LLM Applications 2025: https://genai.owasp.org/resource/owasp-top-10-for-llm-applications-2025/ ; announcement https://genai.owasp.org/2024/11/17/owasp-reveals-2025-top-10-risks-for-llms-new-sponsorship-program/
- GDPR Art. 9 (UK retained text): https://www.legislation.gov.uk/eur/2016/679/article/9 ; Art. 17: https://www.legislation.gov.uk/eur/2016/679/article/17
- ICO, special category data, explicit consent conditions: https://ico.org.uk/for-organisations/uk-gdpr-guidance-and-resources/lawful-basis/special-category-data/what-are-the-conditions-for-processing/
- EDPB CEF 2025 report on the right to erasure (backups finding, via secondary summary): https://www.edpb.europa.eu/system/files/2026-02/edpb_cef-report_2025_right-to-erasure_en.pdf ; summary https://www.reedsmith.com/our-insights/blogs/viewpoints/102mm9l/edpb-report-on-the-right-to-erasure-key-takeaways-from-the-2025-coordinated-enfo/
- Crypto-shredding with per-user keys (MongoDB CSFLE right-to-erasure tutorial): https://mongodb.com/developer/products/mongodb/implementing-right-erasure-csfle
- GDPR Art. 8 age 16/13 and DPDP s. 9 children (secondary): https://iapp.org/news/a/scroll-swipe-shield-india-s-evolving-approach-to-children-s-data-in-a-comparative-perspective ; https://cyberpeace.org/resources/blogs/prohibition-of-behavioral-tracking-and-targeted-advertising-for-children-under-the-dpdp-act-2023
- DPDP Rules 2025 notified, phased rollout (secondary news): https://www.tribuneindia.com/news/business/govt-notifies-digital-personal-data-protection-rules-rollout-in-phases-specified-obligations-for-data-fiduciaries ; https://www.barandbench.com/news/centre-notifies-digital-personal-data-protection-rules-2025-how-different-are-they-from-the-draft-rules
- Mem0 paper (91% lower p95 latency, > 90% token savings vs full-context): https://arxiv.org/abs/2504.19413
- Long-context vs Mem0-style memory comparison (2026): https://arxiv.org/html/2603.04814

From prior knowledge, not re-fetched this session (UNVERIFIED here):
- GDPR full text (Art. 5, 7(3), 12(3), 17(1) "without undue delay", 35): https://eur-lex.europa.eu/eli/reg/2016/679/oj
- DPDP Act 2023 text (s. 2(f), 6, 9, 12): https://www.meity.gov.in/ (Act PDF)
- OWASP API Security Top 10 2023, API1 BOLA: https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/
- SQLite `secure_delete` pragma and WAL checkpoint: https://www.sqlite.org/pragma.html#pragma_secure_delete ; https://www.sqlite.org/wal.html
- Ollama OpenAI compatibility: https://github.com/ollama/ollama/blob/main/docs/openai.md
- Embedding inversion (Morris et al., "Text Embeddings Reveal (Almost) As Much As Text", 2023): https://arxiv.org/abs/2310.06816
- Persistent memory prompt injection in ChatGPT ("SpAIware", J. Rehberger, 2024): https://embracethered.com/
- Washington My Health My Data Act: https://app.leg.wa.gov/RCW/default.aspx?cite=19.373
- Cost figures: `research/bench/local_models/cost.py` (another agent's price table; not re-verified by me).

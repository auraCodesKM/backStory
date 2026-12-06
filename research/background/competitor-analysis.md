# Competitor Analysis: Memory Layers for Chat Assistants

Date: 2026-12-05. Author: research agent 1. Time-boxed (about 40 min).

## 0. Method and evidence labels

- **IMPLEMENTED**: I read the code in the repository at the commit stated below.
- **DOCUMENTED**: official documentation or vendor paper says it. I did not verify it in code.
- **MARKETING / VENDOR CLAIM**: vendor number or claim without independent check.
- **UNVERIFIED**: secondary source only, or I could not fetch the primary source in this session.

Code read in this session:
- Mem0 OSS: `mem0/configs/prompts.py`, `mem0/memory/main.py`, `mem0/memory/storage.py` from `main` branch (raw files, fetched 2026-12-05).
- Graphiti (Zep's open-source engine): shallow clone, commit `736cc2a` (2026-12-01).
- LangMem: shallow clone of `main` (2026-12-05).
- Letta and Supermemory: clone failed (network `fetch-pack` errors). Findings for these two come from docs only.

Selection of "others": **LangMem** (open-source, LLM-driven create/update/delete of memories; closest to what we can build in 6 h) and **OpenAI ChatGPT memory** (the consumer reference point for "view / delete / not creepy" user expectations). Cognee, A-MEM, Memobase were skipped: lower relevance to the four requirements and time box.

## 1. Mem0 (OSS, `mem0ai/mem0`)

**1. Extraction. IMPLEMENTED.**
- Current `main` uses a "V3 phased batch pipeline" in `Memory._add_to_vector_store` (main.py ~L918). One LLM call with `ADDITIVE_EXTRACTION_PROMPT` (prompts.py L468). The prompt says: "Your sole operation is ADD".
- Inputs to the prompt: new messages, last 10 messages of the session (`db.get_last_messages`), top-10 similar existing memories (vector search), optional summary, `includes`/`excludes`, `custom_instructions`.
- Granularity: "Contextually Rich, Not Atomic". It instructs to record transitions ("User switched from almond milk to oat milk ...").
- Bias is toward recall: "**When in doubt, extract.** A slightly redundant memory is far less costly than a missing one."
- It extracts from assistant messages too ("User was recommended X") and from "named speakers" in the assistant role.
- Existing memory IDs are mapped to integers before the LLM call ("Map UUIDs to integers (anti-hallucination)").
- Legacy prompts still in file: `FACT_RETRIEVAL_PROMPT` (L15) and `DEFAULT_UPDATE_MEMORY_PROMPT` (L176, ADD/UPDATE/DELETE/NONE). `FACT_RETRIEVAL_PROMPT` contains: "If the user asks where you fetched my information, answer that you found from publicly available sources on internet." This is a transparency problem if reused.
- `infer=False` stores each raw message as a memory with no extraction.

**2. Admission / rejection. IMPLEMENTED (absence).**
- No sensitive-data filter in code. The additive prompt explicitly lists "Health/wellness, opinions ... emotional states" as things to extract, and gives the example "My daughter Sara loves painting" → "User has a daughter named Sara". This is the opposite of our Legal constraint.
- Only filter hooks: `excludes` topics and `custom_instructions` (prompt-level, not enforced).

**3. Update / conflict. IMPLEMENTED.**
- V3 path is ADD-only. Dedup is: (a) the LLM skips facts equivalent to existing ones; (b) exact MD5 hash match on text (`mem_hash in existing_hashes`). New memories carry `linked_memory_ids` to related old memories. Old contradicting memories are **not** removed or marked invalid by this path. "I moved to Pune" produces a new memory that links to "lives in Mumbai"; both stay searchable. Resolution is left to the answering LLM.
- The older ADD/UPDATE/DELETE/NONE LLM decision (described in the Mem0 paper, arXiv 2504.19413) still exists as `DEFAULT_UPDATE_MEMORY_PROMPT` + `get_update_memory_messages`, but the V3 `add` path does not call it.
- History: SQLite `history` table (`storage.py`) stores `old_memory`, `new_memory`, `event`, `is_deleted` per memory id.

**4. Retrieval. IMPLEMENTED.**
- Vector search plus BM25 over lemmatized text (`lemmatize_for_bm25`, `normalize_bm25`), plus entity linking. Optional reranker (`rerank=False` default). `threshold` default **0.1** in `search()` (low; little protection against irrelevant recall). `top_k` filter.

**5. Temporal. IMPLEMENTED (partial).**
- Optional `expiration_date` (YYYY-MM-DD) per memory; expired memories hidden unless `show_expired=True`. No valid_from / valid_to on facts. Relative dates are resolved by the prompt against "Observation Date".

**6. Deletion. IMPLEMENTED.**
- `delete(memory_id)` → `_delete_memory`: hard-deletes the vector (`vector_store.delete`), strips the id from the entity store (errors swallowed: "Non-fatal — the helper swallows errors"), and **writes a history row with `old_memory = prev_value` and `is_deleted=1`**. The deleted text therefore stays in the SQLite history table.
- Raw messages saved by `db.save_messages(messages, session_scope)` are not touched by `delete`. The deleted fact can be re-extracted from them or from a re-ingested transcript; there is no tombstone that blocks re-admission.
- `delete_all` loops in batches because "Most vector stores cap list() at 100 results by default, which silently truncates deletes" (code comment) — evidence that bulk delete was buggy before.
- `reset()` drops everything.

**7. Isolation. IMPLEMENTED.** Metadata filters `user_id` / `agent_id` / `run_id` on every search and list. `delete_all` refuses to run with no filter.

**8. Latency / cost.**
- VENDOR CLAIM (Mem0 paper arXiv 2504.19413, Apr 2025): 91% lower p95 latency and >90% token cost saving versus full-context on LOCOMO; +26% relative J-score over OpenAI memory. Not re-fetched this session; numbers as recalled from the paper abstract → treat as UNVERIFIED until checked.
- Dispute: see Section 7.

**9. Known limitations (from code).** Contradictions not resolved in V3; deleted text retained in history; raw-message store not purged; low default threshold; telemetry (`capture_event`) on by default in OSS client.

## 2. Zep / Graphiti (`getzep/graphiti`, commit 736cc2a)

**1. Extraction. IMPLEMENTED.** LLM prompts in `graphiti_core/prompts/`: `extract_nodes.py`, `extract_edges.py`, `extract_nodes_and_edges.py`, `dedupe_nodes.py`, `dedupe_edges.py`, `summarize_nodes.py`. Input unit is an "episode" (message or document). Output: entity nodes and fact edges (subject–predicate–object with a natural-language `fact`).

**2. Admission. IMPLEMENTED (absence).** No sensitive-data filter seen. Custom entity/edge types can limit what is extracted (schema-level, not policy-level).

**3. Update / conflict. IMPLEMENTED.**
- `dedupe_edges.py` asks the LLM for `contradicted_facts`, with strict rules: "NEVER mark facts as contradicted unless the new fact explicitly makes the old fact false." "Do NOT infer contradiction from recency alone".
- `resolve_edge_contradictions` (edge_operations.py L795) compares `valid_at` / `invalid_at`. If the old edge became valid before the new one, it sets the old edge's `invalid_at` and `expired_at`. The old edge is **kept** (bi-temporal history), not deleted.
- This fits R4 ("I moved to Pune") directly: Mumbai edge gets `invalid_at`; Pune edge is current.

**4. Retrieval. IMPLEMENTED.** `search/search_config.py`: cosine similarity, BM25 full-text, graph BFS; rerankers `rrf` (reciprocal rank fusion), `mmr`, `cross_encoder`, node-distance, episode-mentions. Filters by `group_id` and by date fields.

**5. Temporal. IMPLEMENTED.** Each edge has `valid_at`, `invalid_at` (event time) and `created_at`, `expired_at` (system time). Episode `valid_at` is the reference time for relative dates.

**6. Deletion. IMPLEMENTED.** `Graphiti.remove_episode(episode_uuid, group_id)`:
- Deletes edges supported only by this episode; edges also supported by other episodes keep them (episode id removed from `edge.episodes`).
- Deletes nodes mentioned only by this episode.
- Rebuilds summaries of surviving nodes (`rebuild_node_summary`), so derived summary text does not keep the removed fact.
- Deletes the episode node.
- Gap: deletion is per **episode**, not per **fact**. To "forget that" one fact the caller must delete the edge (`EntityEdge.delete`) — then node summaries that mention it are not rebuilt by that path (not seen in edge delete). If the source episode remains, re-processing it re-creates the fact. No tombstone.
- `clear_data(driver, group_ids)` deletes all nodes of a group (`DETACH DELETE`).

**7. Isolation. IMPLEMENTED.** `group_id` on every node/edge. Docstring: "Multi-tenant callers must pass group_id." If `group_id=None`, `remove_episode` does not check the group (footgun).

**8. Latency / cost.**
- VENDOR CLAIM (Zep paper arXiv 2501.13956, Jan 2025): 94.8% vs 93.4% (MemGPT) on DMR; up to 18.5% accuracy gain and ~90% latency reduction on LongMemEval. Not re-fetched this session → UNVERIFIED in exact figures.
- Cost driver (IMPLEMENTED, by structure): several LLM calls per episode (node extract, edge extract, node dedupe, edge dedupe/contradiction, summaries). This is many times Mem0's single call. At our $0.02/user/month budget this is a risk (our estimate, not measured).

**9. Limitations.** Fact-level deletion incomplete as above; ingestion cost; graph DB (Neo4j/FalkorDB/Kuzu/Neptune) is heavy for a 6 h build.

## 3. Letta (MemGPT) — DOCUMENTED only (clone failed)

- **Extraction**: no separate extractor. The agent edits its own memory with tool calls: `memory_insert`, `memory_replace`, `memory_rethink` on labelled **core memory blocks** (always in context), and `archival_memory_insert` / `archival_memory_search` for long-term passages (embedding search). Legacy names: `core_memory_append`, `core_memory_replace`. (docs.letta.com base tools, archival memory pages.)
- **Admission**: none documented beyond the agent's system prompt.
- **Update/conflict**: the LLM rewrites the block text (`memory_replace`). No history of the old value in the block (UNVERIFIED whether Letta versions blocks).
- **Retrieval**: core blocks are always in the prompt (no relevance gating → "creepy" risk if large); archival is semantic search via tool call (adds an LLM round-trip → latency).
- **Deletion**: passages can be deleted via the API (`agents/passages` resource). Whether deleted text survives in message history / recall memory: UNVERIFIED.
- **Isolation**: per-agent state; one agent per user is the documented pattern.
- **Latency/cost**: no reliable published numbers found.

## 4. Supermemory — DOCUMENTED only (clone failed)

- Docs define three relations between memories: **updates** (new fact supersedes old; `isLatest` flag; old kept in history), **extends** (adds detail, both valid), **derives** (system infers facts never stated).
- Forgetting: docs list time-based expiry of temporary facts; a separate "forget" control page exists (not fetched).
- "Derives" is a risk for us: inferred facts are what users call creepy, and they can infer sensitive categories.
- A third-party review states the update/derive/forget logic runs in the hosted engine and is not in the open-source repo (UNVERIFIED; secondary).
- Latency/cost: MARKETING claims only; not checked.

## 5. LangMem (`langchain-ai/langmem`) — IMPLEMENTED

- **Extraction**: `create_memory_manager` / `MemoryStoreManager` in `knowledge/extraction.py`. Prompt `_MEMORY_INSTRUCTIONS` asks to "Extract & Contextualize", "Compare & Update", and "Synthesize & Reason ... using deduction, induction, and abduction" (inference beyond what the user said).
- **Admission**: no sensitive filter.
- **Update/conflict**: LLM tool calls patch or create memories (`Done` tool ends the loop). **`enable_deletes: bool = False` by default** — the LLM cannot delete contradicted memories unless configured.
- **Isolation**: `namespace` tuple with runtime placeholder `{langgraph_user_id}` (tools.py).
- **Storage/retrieval**: LangGraph `BaseStore` (vector search if configured).

## 6. OpenAI ChatGPT memory — DOCUMENTED (help center; cached variants differ)

- Two mechanisms: saved memories (user can view and delete) and reference to chat history.
- Deleting a saved memory "won't remove mentions from past chats"; the user must delete chats, archived chats, files and the memory summary as well. → OpenAI does **not** offer "gone everywhere" from one action.
- One version of the FAQ: log of deleted saved memories may be retained up to 30 days for safety/debugging (UNVERIFIED; only in one cached copy).
- Temporary Chat neither reads nor writes memory.
- Health: newer memory feature "not covered under your BAA"; improved memory disabled by default in ChatGPT for Healthcare / Regulated Workspace.
- OpenAI's Feb 2024 launch post said ChatGPT is steered away from proactively remembering sensitive information such as health details unless the user asks (UNVERIFIED in this session: not re-fetched).

## 7. Mem0 vs Zep LOCOMO dispute

- **Mem0 side**: Mem0 paper (arXiv 2504.19413) reported Mem0 ahead of Zep on LOCOMO. Mem0 co-founder replied in a GitHub issue (Issue #5 on Zep's benchmark repo, per secondary sources) that Zep included the adversarial category in its J score; standard LOCOMO practice is categories 1–4. Mem0's figure for Zep: 58.44% ± 0.20 vs Zep's self-reported 75.14% ± 0.17. (UNVERIFIED: I saw these numbers only in a search summary, not the issue itself.)
- **Zep side**: blog "Lies, Damn Lies, & Statistics: Is Mem0 Really SOTA in Agent Memory?" says Mem0 ran Zep incorrectly (sequential instead of concurrent search; timestamps put into message text instead of `created_at`) and that Zep beats Mem0 by ~10% when run correctly. Zep also says LOCOMO is a weak benchmark and prefers LongMemEval.
- **Shared point**: both sides criticise LOCOMO. A cited critique notes a full-context baseline (~73% J) beat Mem0's best graph setup (~68% J) because LOCOMO dialogues fit in modern context windows (UNVERIFIED, secondary).
- **Conclusion for us**: no independent, comparable numbers. Do not cite either vendor's accuracy as fact. Our own eval on the 30 provided conversations is more relevant.

## 8. Comparison table

| Aspect | Mem0 OSS | Graphiti / Zep | Letta | Supermemory | LangMem | ChatGPT memory |
|---|---|---|---|---|---|---|
| Evidence level | Code | Code | Docs | Docs | Code | Docs |
| Extraction | 1 LLM call, ADD-only, "when in doubt, extract" | Multi-call node+edge extraction | Agent self-edits via tools | Hosted engine (closed) | LLM tool loop, includes inference | Proprietary |
| Sensitive filter | None; prompt asks for health, children | None | None | None documented | None | Steering only (UNVERIFIED) |
| Contradiction | Not resolved in V3; link only | LLM flags + `invalid_at`/`expired_at`, history kept | LLM rewrites block | `updates` + `isLatest` | Patch; deletes off by default | Proprietary |
| Retrieval | Vector + BM25 + entity; threshold 0.1; optional rerank | Vector + BM25 + BFS; RRF/MMR/cross-encoder | Core always in context; archival semantic | Hybrid (docs) | Store search | Proprietary |
| Temporal | `expiration_date` | Bi-temporal edges | None documented | Expiry for temporary facts | None | None documented |
| Delete one fact | Vector hard-deleted; text kept in `history`; raw messages kept | Edge delete; episode delete cascades + summary rebuild | Passage delete API | "Forget" (not fetched) | Store delete | Saved memory deleted; past chats keep it |
| Re-ingest blocks deleted fact? | No | No | Unknown | Unknown | No | No (user must delete chats) |
| Isolation | user_id/agent_id/run_id filters | group_id | Per agent | Container tags (docs, UNVERIFIED) | Namespace | Per account |

## 9. Opportunities for us (gaps tied to evidence)

1. **Consent-aware sensitive admission.** No system inspected filters health/money/religion/children in code; Mem0's prompt actively extracts them. Our gap: classify sensitive category at extraction; store only if the user explicitly asked to remember it (resolves Legal vs "remember my diabetes"), and record the consent quote. Evidence: Mem0 prompts.py L468+ ; LangMem `_MEMORY_INSTRUCTIONS`; ChatGPT steering (UNVERIFIED).
2. **Verifiable deletion with tombstones.** Mem0 keeps deleted text in `history` and raw messages; Graphiti fact delete does not block re-extraction; ChatGPT says deletion does not reach past chats. Gap: on "forget", delete row + embedding + any derived text, keep a tombstone (hash/normalized key, no plaintext) that the admission step checks so re-ingest cannot bring it back; return a deletion receipt.
3. **Supersede, not stack, on change (R4).** Mem0 V3 leaves "Mumbai" and "Pune" both live. Graphiti's `invalid_at` approach is correct but heavy. Gap: one keyed slot per attribute (e.g. `location.current`) with `valid_to` on supersede — Graphiti semantics at SQLite cost.
4. **Speaker / fiction attribution.** Mem0 extracts facts from assistant messages and named speakers; no system checks whether a statement is role-play, hypothetical, or about a third party. Gap: extraction field `about: user|other|hypothetical`; store only `user` facts.
5. **Relevance gate against creepiness.** Mem0 default threshold 0.1; Letta core blocks always in context; Supermemory "derives" infers unstated facts. Gap: stricter threshold + category-based gating (sensitive memories only retrieved when the topic is relevant), and no inferred memories.
6. **Cost.** Graphiti needs several LLM calls per episode. One small-model extraction call per conversation (not per message) fits $0.02/user/month more easily (our estimate; must be measured).

## 10. What we should copy (small scale)

- Mem0: integer ID mapping of existing memories in the prompt (reduces hallucinated IDs). MD5 hash dedup. Mandatory scope filter (`delete_all` refuses with no filter). Prompt rule to resolve relative dates against observation date.
- Graphiti: contradiction rule text ("only when both cannot be true"; "not from recency alone"); `valid_at`/`invalid_at` on facts; rebuild derived summaries after delete; reject operations without tenant id.
- LangMem: deletes as an explicit, opt-in capability of the LLM, not default.
- ChatGPT: user-visible list of saved memories; a "no-memory" mode (Temporary Chat).

## 11. What we should not build

- A knowledge graph / graph DB (Graphiti-style). Cost and build time exceed 6 h and the budget; a keyed SQLite table gives supersede semantics.
- Inferred / "derived" memories (Supermemory derives, LangMem abduction). Creepiness and sensitive-inference risk.
- Agent self-editing memory loops (Letta). Extra LLM round-trips break the 300 ms budget.
- An audit/history table that stores deleted plaintext (Mem0 pattern). Conflicts with "gone everywhere".
- Benchmarks on LOCOMO for marketing. Disputed; use our own test cases.

## 12. Sources (accessed 2026-12-05)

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

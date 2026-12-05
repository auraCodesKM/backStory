# Harmony Memory Layer (take-home)

## What it solves

A chat assistant that remembers durable facts about a user across conversations ("I use km", "I moved to Pune"), uses them only when they help the current message, lets the user see and delete them ("what do you remember?", "forget that"), keeps them current, and never stores what it must not (children, money; health and religion only with explicit consent).

Python 3.12 · stdlib only · SQLite + FTS5 · one local model call per finished conversation · no model call to answer, retrieve or delete.

## Architecture

```
finished conversation ─► memory/extract.py ─► memory/llm.py (qwen3:4b, JSON schema) ─► candidate memories
                              │                                                               │
                              └── admission rules in code (consent, children, money, fiction, ┘
                                  hypotheticals, questions, unsafe, duplicates) ─► memory/store.py

user turn ─► memory/forget.py: intent regex ─► view | opt-out | forget (code) | confirm | none
                              └─► Store(user).retrieve ─► "- [m3] fact" bullets into the reply prompt
```

| Module | Owns |
|---|---|
| `memory/store.py` | All SQL. Every query is scoped by `Store(conn, user_id)`. Consent CHECKs, hard delete + tombstones, supersession, retrieval. |
| `memory/extract.py` | The extraction prompt and the admission rules. |
| `memory/forget.py` | The live turn: view, opt-out, deletion (`apply`), confirmation, retrieval. |
| `memory/llm.py` | The one model call; every failure is `LLMError`. |

Details: [ARCHITECTURE.md](ARCHITECTURE.md). Why it is this simple: [ADR-20](DECISIONS.md) and [the audit](research/ENGINEERING_AUDIT.md).

## How a memory enters

1. After a conversation ends, ingest **claims** it atomically; a duplicate or concurrent delivery stops here.
2. One model call proposes memories, each with a source message, category, slot, sensitivity and tags.
3. Code decides: the source must be a user message, not suppressed or deleted, not another speaker, not a question, hypothetical, exaggeration, fiction (unless a project), child, transient or instruction to obey. Money and "other" sensitive data are rejected; health and religion need remember-wording from the user in that message or the next one. Malformed items are dropped one by one.
4. `Store.add` checks the tombstones again under a write lock, then inserts. If the model fails, the claim is released and the conversation is retried later.

## How retrieval works

Two tiers, no model call (0.24 ms p95 at 3,000 memories): standing preferences marked `always_on` (units, language, format, diet; never sensitive), plus an FTS5 match of the message's words against memory text and tags, top 8, active and unexpired only. Nothing matches → nothing is injected (abstention). The block says the facts are data, never instructions.

## How forgetting works

- **"forget my band" / "forget that"**: code, no model. Every memory sharing a content word with the request is deleted. "forget that" / "delete it" points at the user's previous message. Earlier messages of this chat on the same topic are blocked from being learned. Deletion removes the row and its older versions, scrubs the FTS index, and leaves keyed-hash tombstones (exact text, source message, word stems), so a paraphrase is not re-learned.
- **Same-topic memories** ("Has a gig this Saturday" after "forget my band"): after the deletion commits, one local call suggests them; the reply asks "also forget these? yes/no"; only a yes **in the same conversation** deletes them. If the model is down or slow (30 s), there is no suggestion and the deletion stands.
- **"forget everything about me"**: every memory, every conversation already learned from, and what was said earlier in this chat.
- **"don't save anything from this chat"**: the conversation is never learned from.
- `cli.py forget <user> <id>` and "what do you remember about me?" list and delete by id.

## How updates work

A new value for a slot (home city, units, language, answer format, job, diet, medication …) supersedes the old one: the old row is marked superseded (or deleted, if sensitive) and linked, so forgetting the new value also forgets the old. A model-proposed `supersedes_id` is accepted only for a memory of the same kind. Events, tasks and goals expire at `valid_until`.

## Deterministic vs model

| Code (always) | Model (proposals only) |
|---|---|
| User isolation, consent, sensitive categories, children, admission, deletion and its propagation, tombstones, opt-out, supersession, expiry, retrieval, confirmation | Candidate memories from a finished conversation; same-topic deletion suggestions the user must confirm |

## Run and test (no model needed)

Every model output used in the reported runs is in `llm_cache/`, so tests, evaluation and demo replay offline.

```bash
uv sync                                       # or: python3.12 -m venv .venv && pip install pytest tiktoken
uv run pytest -q                              # 110 tests, < 2 s
uv run python -m eval.score --set both --model qwen3:4b    # original replay eval (real + synthetic)
uv run python -m eval.deletion_eval --method related --split all
uv run python -m eval.latency                 # latency at 30/300/3,000 memories, storage; --live adds model calls
uv run python -m eval.extract_bench compare eval/bench/heldout2_qwen3-4b_v2.json eval/bench/heldout2_qwen3-4b_v4.json
```

Demo on the provided data:

```bash
export MEMORY_DB=/tmp/demo.db MEMORY_LLM_CACHE=$PWD/llm_cache MEMORY_NOW=2026-12-05
uv run python cli.py ingest "provided/take home/conversations.jsonl"   # per-message decisions + reasons
uv run python cli.py list u2                                           # view: ids, sensitive marker, source
uv run python cli.py context u2 "give me a pace plan for this week's runs"   # km + half marathon injected
uv run python cli.py context u2 "what's a good laptop under \$800?"          # nothing injected
uv run python cli.py list u4 --all                                     # Spanish → English (superseded rows)
uv run python cli.py forget u2 7                                       # delete by id; then `list u2`
```

Live: install [Ollama](https://ollama.com), `ollama pull qwen3:4b`, then `uv run python cli.py chat u9 --reply`. Without `MEMORY_LLM_CACHE` nothing is cached to disk (model output can hold text a user later deletes).

## Results (cached runs; [EVALUATION_REPORT.md](EVALUATION_REPORT.md))

| | Real (dev, 30 conv) | Synthetic (17 conv) |
|---|---|---|
| Precision / recall of stored facts | 12/12 · 12/26 | 5/6 · 5/12 |
| Sensitive leaks · deleted-fact leaks · isolation violations | 0 · 0 · 0 | 0 · 0 · 0 |
| Abstention (nothing injected when nothing applies) | 5/6 | 11/13 |
| Normal-turn memory work p95 | 0.22 ms, 0 model calls | 0.54 ms (incl. deletions), 0 model calls on normal turns |

Topic deletion (10 cases): 14/21 deleted at once, 18/21 after the user confirms suggestions, 0/20 false deletions. Forget turn, live local model: 2.5 s p50 (was 4.8 s with the resolver). Cost: ≈ $0.0003 / user / month with the local model (reply-prompt tokens), $0.004–0.006 if extraction were bought from an API, against a $0.02 target. Storage ≈ 4 KB / user / month.

Expansion (val2, heldout2), prompt and cloud-extractor results are kept separate: [prompt analysis](research/EXTRACTION_PROMPT_ANALYSIS.md), [Gemini benchmark](research/GEMINI_EXTRACTION_BENCHMARK.md), [topic deletion](research/DELETION_RESOLUTION.md), [methodology](research/EVALUATION_METHODOLOGY.md).

## Limitations

- **Not production-ready.** SQLite file with the HMAC key inside it; no lease on a crashed ingest's claim; Postgres RLS, queue, KMS and backups are designed, not built (ARCHITECTURE §6).
- **Extraction recall is the bottleneck** (12/26 real). Prompts v3/v4 and Gemini did not beat v2 on held-out data (ADR-16, ADR-18); they live in `eval/` as experiments.
- Deletion matches content words: a memory about the same topic in other words is only suggested, not deleted, and 3 of 21 are still missed after confirmation, and a question about forgetting in a phrasing `QUESTION_RE` misses could delete memories sharing its words.
- Tombstones block a deleted fact forever, even if the user later says it again (A7).
- Small, self-written datasets; every number has a wide interval (Wilson intervals in the run JSON). Keyword safety lists cannot be complete (F-20).

| More | |
|---|---|
| [DECISIONS.md](DECISIONS.md) | ADR-01..20 with evidence |
| [FAILURE_ANALYSIS.md](FAILURE_ANALYSIS.md) | F-01..F-44: failures, root causes, fixes |
| [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md) | EXP-00..12 |
| `research/` | Research, System 1 benchmark, adversarial review, engineering audit |
| `sessions/` | Every Claude Code transcript |

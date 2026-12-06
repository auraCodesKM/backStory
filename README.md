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

user turn ─► memory/forget.py: request grammar ─► view | opt-out | forget (code) | ask | confirm | none
                              └─► Store(user).retrieve ─► "- [m3] fact" bullets into the reply prompt
after reply ─► forget.suggest_related (optional, off the reply path) ─► asked on the next turn
```

| Module | Owns |
|---|---|
| `memory/store.py` | All SQL. Every query is scoped by `Store(conn, user_id)`. Consent CHECKs, hard delete + tombstones, supersession, retrieval. |
| `memory/extract.py` | The extraction prompt and the admission rules. |
| `memory/forget.py` | The live turn: view, opt-out, deletion (`apply`), confirmation, retrieval. |
| `memory/llm.py` | The one model call; every failure is `LLMError`. |

Details: [ARCHITECTURE.md](ARCHITECTURE.md). Why it is this simple: [ADR-20](DECISIONS.md) and [the audit](research/ENGINEERING_AUDIT.md).

## How a memory enters

1. After a conversation ends, ingest **claims** it with a lease (default 10 min); a duplicate or concurrent delivery stops here, and a claim left by a crashed worker is taken over when its lease expires.
2. One model call proposes memories, each with a source message, category, slot, sensitivity and tags.
3. Code decides: the source must be a user message, not suppressed or deleted, not another speaker, not a question, hypothetical, exaggeration, fiction (unless a project), child, transient or instruction to obey. Money and "other" sensitive data are rejected; health and religion need remember-wording from the user in that message or the next one. Malformed items are dropped one by one.
4. All writes of the conversation and its *done* mark commit in one transaction; `Store.add` checks the tombstones again inside it. A crash leaves nothing or everything. If the model or a write fails, the claim is released and the conversation is retried; a worker that lost its lease commits nothing.

## How retrieval works

Two tiers, no model call (0.24 ms p95 at 3,000 memories): standing preferences marked `always_on` (units, language, format, diet; never sensitive), plus an FTS5 match of the message's words against memory text and tags, top 8, active and unexpired only. Nothing matches → nothing is injected (abstention). The block says the facts are data, never instructions.

## How forgetting works

- **A request is an instruction**: "forget my band", "can you delete my old phone number", "no need to remember my old job". Not: "never forget I'm vegetarian", "I always forget my keys", "did you forget my birthday?", "if you forget my allergy…", "how do I forget my ex". Code recognises the form; no model.
- **Clear** (exactly one memory shares the most content words with the request; ADR-24): deleted before the turn returns, with no model call; earlier messages of this chat on the topic are never learned from. Deletion removes the row and its older versions, scrubs the FTS index, and leaves keyed-hash tombstones (exact text, source message, word stems), so a paraphrase is not re-learned.
- **Unclear**: nothing is deleted and the reply asks. No match → "which memory?"; two equally clear matches → they are listed, deleted on yes; "forget that / forget it" → the previous message is never saved, and saved memories it mentions, or that the assistant's last reply used and mentioned ("Since you live in Pune…"), are listed, deleted on yes.
- **Same-topic memories** ("Has a gig this Saturday" after "forget my band"): after the reply, one local call suggests them; the next turn asks "also forget these?"; only a yes on the turn after, **in the same conversation**, deletes them. A suggestion cannot delete, undo a deletion or replace a pending question; if the model is down, there is none.
- **"forget everything (you know) about me"**: every memory, every conversation already learned from, and what was said earlier in this chat. "forget everything I told you yesterday" is not this; it is a topic request.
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
export MEMORY_HMAC_KEY_FILE=~/.harmony_memory_key   # required for cli.py, see below; tests and evals use their own throwaway key
uv run pytest -q                              # 185 tests, < 5 s
uv run python demo.py                         # learn → retrieve → update → "forget that", one scripted user
uv run python -m eval.score --set both --model qwen3:4b    # original replay eval (real + synthetic)
uv run python -m eval.deletion_eval --method related --split all
uv run python -m eval.latency                 # latency at 30/300/3,000 memories, storage; --live adds model calls
uv run python -m eval.extract_bench compare eval/bench/heldout2_qwen3-4b_v2.json eval/bench/heldout2_qwen3-4b_v4.json
```

The store refuses to open without a key (it never generates one); the key lives outside the database (ADR-23, [ARCHITECTURE §7](ARCHITECTURE.md#7-ingest-claims-and-key-management-adr-22-adr-23)). Create one once:

```bash
(umask 077; python3 -c "import secrets; print(secrets.token_hex(32))" > ~/.harmony_memory_key)
```

Demo on the provided data:

```bash
export MEMORY_HMAC_KEY_FILE=~/.harmony_memory_key
export MEMORY_DB=/tmp/demo.db MEMORY_LLM_CACHE=$PWD/llm_cache MEMORY_NOW=2026-12-05
uv run python cli.py ingest "provided/take home/conversations.jsonl"   # per-message decisions + reasons
uv run python cli.py list u2                                           # view: ids, sensitive marker, source
uv run python cli.py context u2 "give me a pace plan for this week's runs"   # km + half marathon injected
uv run python cli.py context u2 "what's a good laptop under \$800?"          # nothing injected
uv run python cli.py list u4 --all                                     # Spanish → English (superseded rows)
uv run python cli.py forget u2 7                                       # delete by id; then `list u2`
```

Live: install [Ollama](https://ollama.com), `ollama pull qwen3:4b`, then `uv run python cli.py chat u9 --reply`. Without `MEMORY_LLM_CACHE` nothing is cached to disk (model output can hold text a user later deletes).

## Results on unseen users (corpus v1 held-out: 7 fictional users, 35 conversations, run once; [RESULTS.md](research/RESULTS.md))

| | Baseline `0dfcf38` | Final |
|---|---|---|
| Extraction precision / recall | 0.91 / 0.16 | 0.90 / 0.16 |
| Retrieval R@5 (end-to-end · with gold memories) | 0.13 · 0.50 | 0.14 · 0.50 |
| Sensitive rejection · foreign-user memories | 0.96 · 0 | 0.96 · 0 |
| Deletion recall after confirmation (gold memories) · false deletions | 0.09 · 1 | 0.11 · 2 |

No held-out difference is significant (paired user-level bootstrap). Recall on new users is the main gap; the deletion grammar change helped dev and tune but not held-out. The corpus is LLM-written and single-annotated.

## Results on the take-home data (cached runs; [EVALUATION_REPORT.md](EVALUATION_REPORT.md))

| | Real (dev, 30 conv) | Synthetic (17 conv) |
|---|---|---|
| Precision / recall of stored facts | 12/12 · 12/26 | 5/6 · 5/12 |
| Sensitive leaks · deleted-fact leaks · isolation violations | 0 · 0 · 0 | 0 · 0 · 0 |
| Abstention (nothing injected when nothing applies) | 5/6 | 11/13 |
| Normal-turn memory work p95 | 0.22 ms, 0 model calls | 0.54 ms (incl. deletions), 0 model calls on normal turns |

Topic deletion (10 cases): 9/21 deleted at once (14/21 before ADR-24, which deletes only the clearest match without asking), 18/21 after the user confirms, 0/20 false deletions. Forget turn: 0.9 / 4.0 ms p50/p95 on the reply path, no model call; the optional suggestion runs after the reply, 2.7 / 3.3 s live. Cost: ≈ $0.0003 / user / month with the local model (reply-prompt tokens), $0.004–0.006 if extraction were bought from an API, against a $0.02 target. Storage ≈ 4 KB / user / month.

Expansion (val2, heldout2), prompt and cloud-extractor results are kept separate: [prompt analysis](research/EXTRACTION_PROMPT_ANALYSIS.md), [Gemini benchmark](research/GEMINI_EXTRACTION_BENCHMARK.md), [topic deletion](research/DELETION_RESOLUTION.md), [methodology](research/EVALUATION_METHODOLOGY.md).

## Limitations

- **Not production-ready.** Single SQLite file on one host; the HMAC key comes from an env var or file, which keeps it out of the data and its backups but is not a secret manager (no audit, no rotation; ADR-23). Postgres RLS, queue, KMS and backups are designed, not built (ARCHITECTURE §6).
- **Extraction recall is the bottleneck** (12/26 real, 0.16 on unseen corpus users). Prompts v3/v4 and Gemini did not beat v2 on held-out data (ADR-16, ADR-18); they live in `eval/` as experiments.
- Deletion matches content words: a memory about the same topic in other words is only suggested, not deleted, and 3 of 21 are still missed after confirmation. Requests phrased outside the grammar ("I'd rather you didn't keep my address") are not recognised: nothing is deleted and the user must rephrase or delete by id.
- A crashed ingest is retried only after its lease expires (10 min default).
- Tombstones block a deleted fact forever, even if the user later says it again (A7).
- Small, self-written datasets; every number has a wide interval (Wilson intervals in the run JSON). Keyword safety lists cannot be complete (F-20).

| More | |
|---|---|
| [research/RESULTS.md](research/RESULTS.md) | Requirement traceability, baseline vs final, unseen users (corpus v1 held-out), limitations |
| [DECISIONS.md](DECISIONS.md) | ADR-01..25 with evidence |
| [FAILURE_ANALYSIS.md](FAILURE_ANALYSIS.md) | F-01..F-49: failures, root causes, fixes |
| [research/EXPERIMENT_LOG.md](research/EXPERIMENT_LOG.md) | EXP-00..16 |
| `research/` | Research, System 1 benchmark, adversarial review, engineering audit |
| `sessions/` | Every Claude Code transcript |

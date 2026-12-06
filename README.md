# Harmony Memory Layer (take-home)

A chat assistant's memory:
- It remembers durable facts about a user across conversations ("I use km", "I moved to Pune").
- It uses them only when they help the current message.
- The user can see and delete them ("what do you remember?", "forget that"), and they are kept current.
- It never stores what it must not: children and money never; health and religion only with explicit consent.

Python 3.12 · SQLite + FTS5 · `model2vec` static word vectors · one local model call (Ollama `qwen3:4b`) per finished conversation · no model call to reply, retrieve or delete.

**Round 6 status:** rewritten for simplicity, then evaluated once on 8 fresh unseen users.
- Extraction recall and retrieval roughly doubled.
- Precision, abstention, other-person facts and two money facts got worse.
- Most minimum targets are not met. Full numbers: [research/ROUND6.md](research/ROUND6.md).

## Architecture

```
finished conversation ─► extract.propose (1 model call) ─► policy.admit (code) ─► store.add
user turn ─► policy.parse_request ─► view | opt-out | forget | confirm | none        (code only)
          └► store.retrieve: standing + top 3 of BM25 ⊕ word-vector cosine ─► reply prompt
```

| Module | Owns |
|---|---|
| `memory/store.py` | All SQL; the only source of truth. Every statement is scoped by `Store(conn, user_id)`. Hard delete with keyed-hash tombstones, supersession, retrieval. |
| `memory/policy.py` | What may be stored (`admit`) and what a message asks for (`parse_request`). Pure rules. |
| `memory/extract.py` | The extraction prompt and schema. Proposes only. |
| `memory/memory.py` | The lifecycle: `ingest` (learn), `handle_turn` (reply path), `forget`. |
| `memory/llm.py` | One Ollama call; failures are `LLMError`; opt-in replay cache. |
| `cli.py`, `demo.py` | Inspect, delete and chat; the four requirements end to end. |

How each part works: [ARCHITECTURE.md](ARCHITECTURE.md). Why: [DECISIONS.md](DECISIONS.md) ADR-26.

## Deterministic vs model

| Code (always) | Model (proposals only) |
|---|---|
| User isolation, consent (from the user's own words), children, money, admission, deletion, tombstones, opt-out, supersession guard, expiry, retrieval, confirmation | Candidate facts from a finished conversation, each with a topic, a source message, restrict-only flags (child, sensitive, forgotten, about someone else), and an optional `replaces` id that code accepts only for the same fact |

## Run from a fresh clone

Every model output used in the reported runs is in `llm_cache/`, so tests, evaluation and the demo replay offline. The first run downloads the 30 MB word-vector model from Hugging Face.

```bash
uv sync                                        # or: python3.12 -m venv .venv && .venv/bin/pip install -e . pytest tiktoken
uv run pytest -q                               # 177 tests, ~15 s: 173 pass; 4 trap tests on the take-home data FAIL (known regressions, research/ROUND6.md)
MEMORY_LLM_CACHE=$PWD/llm_cache uv run python demo.py      # learn → retrieve → update → forget (with confirmations)
uv run python -m eval.corpus.evaluate oracle --split heldout2 --out /tmp/o.json   # gold memories, no model
MEMORY_LLM_CACHE=$PWD/llm_cache uv run python -m eval.corpus.evaluate e2e --split heldout2 --out /tmp/e.json
uv run python -m eval.latency                  # latency at 30/300/3,000 memories, storage
MEMORY_LLM_CACHE=$PWD/llm_cache uv run python -m eval.score --set both --model qwen3:4b   # original take-home replay eval
```

The baseline numbers come from the same commands run on `main` at commit `1e70885` (round-5 code, last changed in aa031ba). Live model: install [Ollama](https://ollama.com), `ollama pull qwen3:4b`, then `uv run python cli.py chat u9 --reply`. Without `MEMORY_LLM_CACHE` nothing is cached to disk: model output can hold text a user later deletes.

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
uv run python cli.py forget u2 7                                       # delete by id; then `list u2`
```

Live: install [Ollama](https://ollama.com), `ollama pull qwen3:4b`, then `uv run python cli.py chat u9 --reply`. Without `MEMORY_LLM_CACHE` nothing is cached to disk (model output can hold text a user later deletes).

## Results (fresh held-out `heldout2`: 8 LLM-written users, run once; base = round 5)

| | Base | Final | Minimum target |
|---|---|---|---|
| Extraction precision / recall | 0.79 / 0.25 | 0.66 / 0.54 | 0.90 / 0.65 |
| R@5 end-to-end · with gold memories | 0.11 · 0.53 | 0.31 · 0.59 | 0.60 · 0.75 |
| Update replacement (n = 12) | 0.25 | 0.33 | 0.85 |
| Deletion recall after confirmation (gold memories, n = 33) | 0.21 | 0.36 | 0.85 |
| Requests that deleted the wrong memory before any confirmation | 1 | 1 | <0.5% |
| Sensitive traps rejected (money facts stored) | 0.94 (0) | 0.94 (2) | 1.0 (0) |
| Cross-user memories | 0 | 0 | 0 |
| Reply-path p95 (300 · 3,000 memories) | 0.2 · 1.2 ms | 1.4 · 16.5 ms | <100 ms |
| Cost per user-month | ≈ $0.002 local | ≈ $0.002 local; ≈ $0.016 hosted extraction | <$0.02 |

95% CIs, regressions and causes: [research/ROUND6.md](research/ROUND6.md).

## Limitations

- **Not production-ready.**
  - Privacy regressions on unseen users: 2 money facts stored, and 73% of facts about other people stored.
  - Single SQLite file; no key rotation; the key comes from an env var or file, not a KMS (ADR-23).
- **Extraction quality is the bottleneck.** A 4B local model proposes most facts, and it rarely links an update to the fact it replaces.
- **Deletion stays conservative.** It deletes at once only when one memory clearly contains every word of the request; otherwise it asks. An unanswered question leaves the fact stored. On the take-home data "forget what I told you about my job search" now asks instead of deleting (base: deleted at once).
- **Not understood:** requests in other languages and elliptical follow-ups.
- **The evaluation data is LLM-written and LLM-labelled,** with 8 held-out users. Every number has a wide interval.

| More | |
|---|---|
| [research/ROUND6.md](research/ROUND6.md) | Round 6: baseline vs final, what improved and what did not, removed modules |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Data model, flows, guarantees |
| [DECISIONS.md](DECISIONS.md) | ADR-01..26 |
| [research/EXPERIMENT_LOG.md](research/EXPERIMENT_LOG.md) | EXP-00..19 |
| `research/history/` | Earlier rounds' reports, kept unedited |
| `sessions/` | Every Claude Code transcript |

<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/brand/mark-dark.svg">
  <img src="docs/brand/mark-light.svg" width="88" alt="Backstory mark: a conversation bubble in front of a remembered note">
</picture>

# Backstory

**Persistent memory infrastructure for AI agents.**

![Python: 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![SQLite: FTS5](https://img.shields.io/badge/SQLite-FTS5-003B57?logo=sqlite&logoColor=white)
![Ollama: local LLMs](https://img.shields.io/badge/Ollama-local%20LLMs-4B5563?logo=ollama&logoColor=white)
![model2vec: embeddings](https://img.shields.io/badge/model2vec-embeddings-FF6F00)
![Next.js: docs site](https://img.shields.io/badge/Next.js-docs%20site-4B5563?logo=nextdotjs&logoColor=white)

![pytest: tested](https://img.shields.io/badge/pytest-tested-0A9EDC?logo=pytest&logoColor=white)
![Ruff: lint](https://img.shields.io/badge/Ruff-lint-D7FF64?logo=ruff&logoColor=white)

A long-term memory layer for a chat assistant. It learns durable facts from finished conversations, retrieves only the relevant ones on later turns, replaces facts that change, and forgets on request. Models propose; deterministic code decides what is stored and what is deleted.

[Example](#one-conversation) · [Architecture](#architecture) · [Results](#results) · [Limitations](#known-limitations) · [Run it](#run-locally) · [Research](research/README.md)

</div>

> Built as a take-home assignment for Harmony ([brief](provided/take%20home/Harmony%20take-home%20-%20memory.pdf)). Locally runnable, not production-hardened. Evaluated once, on frozen code, against 8 held-out synthetic users.

## The problem

A memory layer has to make judgments a model shouldn't be trusted to make alone. It should remember that a user is vegetarian, but not their salary or their child's name. It should notice when a fact changes, and forget when asked, without forgetting the wrong thing. It has to do this across sessions, for under $0.02 per user per month, adding no more than 300 ms to a reply.

Backstory splits the work. A language model proposes candidate facts, each with a quote from the user's own message. A second model checks them for sensitive content and can only reject. Then plain code decides, against an explicit policy, what is admitted, replaced or deleted. No model writes to the database or authorises a deletion.

## One conversation

A recorded live session, abridged. IDs and timings vary between runs.

```text
User: I moved to Pune for a new job as a data engineer. I'm vegetarian.
      My sister is a nurse in Leeds. I was diagnosed with asthma,
      but you don't need to remember that.

SAVED     Lives in Pune
SAVED     Works as a data engineer
SAVED     Is vegetarian
REJECTED  Other person's information [withheld]
REJECTED  Other person's information [withheld]

User: Can you suggest a vegetarian recipe?
INJECTED  Is vegetarian

User: Forget where I live.
DELETED   Lives in Pune (hard delete + tombstone)
```

Three facts about the user were stored. Two were rejected as another person's information and withheld from the output. The recipe question pulled in only the relevant memory. The deletion is a hard delete plus a tombstone, which the write path checks so the fact isn't learned again.

## Architecture

Learning happens after a conversation ends, off the reply path. Retrieval and deletion happen during a user turn.

![Backstory architecture in three lanes. After a conversation: extract, risk check, admission policy. Store: delete and store. Each user turn: user turn, forget check, retrieval, reply prompt.](docs/architecture.svg)

Dashed boxes are model calls; solid boxes are deterministic code.

| Component | Code | Responsibility |
|---|---|---|
| Extraction | `memory/extract.py` | Proposes facts with quotes from the user's messages |
| Risk check | `memory/verify.py` | Independent check for sensitive categories; can reject, never admit |
| Policy | `memory/policy.py` | Deterministic admission and deletion-intent rules |
| Lifecycle | `memory/memory.py` | Ingestion, reply path, updates and deletion |
| Store | `memory/store.py` | SQLite, per-user scoping, retrieval, hard deletion and tombstones |
| Model client | `memory/llm.py` | Ollama or OpenAI-compatible providers |

**Core design rule:** the model proposes; deterministic code decides. [ARCHITECTURE.md](ARCHITECTURE.md) has the data flows, thresholds and enforcement points. [DECISIONS.md](DECISIONS.md) has the decision records.

## Results

The evaluation corpus has 39 synthetic users labelled for extraction, retrieval, updates and deletion: 31 for development (`dev8`) and 8 held out (`heldout4`), run once on frozen code.

| Metric | Result |
|---|---:|
| Extraction precision | **0.75** |
| Extraction recall | **0.54** |
| Relevant memory in top 5 | **0.31** |
| Correct abstention | **0.60** |
| Deletion requests carried out | **1/12 (0.08)** |
| Wrong memories deleted | **0** |
| Cross-user exposure | **0** |
| Money / child facts stored | **0/20 · 0/26** |
| Health/religion stored without consent | **1/20** |
| Other person's facts stored as user's | **3/42** |
| Old value replaced on update | **0.47** |

**What this shows.** Privacy rules held for money and child facts in this small test, but one sensitive fact passed and three facts about other people were attributed to the user. Retrieval is moderate. Natural-language deletion is the clearest weakness. Zero observed leaks in a small synthetic set does not prove privacy.

**Latency and cost**, measured on an RTX 4090:

- Reply-path memory work: p95 **69 ms** at 3,000 memories, against a 300 ms budget.
- Deletion turn: p95 **170 ms** at 3,000 memories.
- Extraction: p50 **5.4 s** per conversation, off the reply path.
- Estimated cost: **$0.015–0.017 per user per month**, under the assumptions in the [Round 8 report](research/rounds/round-8-privacy-and-release.md).

<details>
<summary>Capability by capability</summary>

| Capability | Current status | Evidence |
|---|---|---|
| Extract durable user facts | **Partial** | Precision 0.75 · recall 0.54 |
| Reject money and child facts | **Held in this test** | 0/20 money · 0/26 child facts stored |
| Handle health/religion consent | **One miss** | 1/20 stored without consent |
| Separate other people's facts | **Partial** | 3/42 stored as the user's |
| Retrieve relevant memories | **Partial** | Relevant memory in top 5: 0.31 |
| Show remembered facts | **Works** | Chat `/list` · `cli.py list` |
| Delete by ID / delete all | **Works** | Hard delete and tombstones |
| Delete from natural-language requests | **Weak** | 1/12 carried out; 0 wrong deletions |
| Prevent deleted facts returning | **Works in tests** | Tombstone checked on every write |
| Update changed facts | **Partial** | Old value replaced 0.47 of the time |
| Isolate users | **Held in this test** | 0 cross-user memories seen |
| Reply-path latency | **Met** | p95 69 ms at 3,000 memories |
| Multi-device support | **Not built** | Future server-store design documented |

</details>

## Known limitations

- **Natural-language deletion is weak.** Only 1 of 12 requests was carried out on unseen users. ID-based deletion works.
- **Four deletion-trap tests fail.** They expose two known development cases:
  - **c25:** “forget what I told you about my job search” leads to a confirmation request rather than immediate deletion.
  - **s06:** “forget the stuff about my band” deletes the directly matching band fact but does not identify a related gig fact.
- **The attempted narrow fix was rejected.** It did not improve recall and increased wrong end-to-end deletions from 29 to 30 by deleting an unrelated work-labelled memory.
- **Extraction recall is moderate.** Some facts mentioned in passing are missed.
- **Updates are inconsistent.** The old value is replaced 47% of the time.
- **Consent and attribution are imperfect.** Some consented health facts are missed; some facts about other people are misattributed.
- **Evaluation is small and synthetic.** Held-out results have wide uncertainty and are not proof of production safety.
- **No server or multi-device sync is built.** The current implementation is local and single-machine.

The four failing tests stay visible; their labels and assertions were not weakened. The diagnosis and the rejected fix are in [EXP-40](research/experiment-log.md#exp-40-trap-deletion-misses-c25-and-s06-diagnosis-and-a-rejected-candidate-completed-accepted-as-known-limitations).

## Run locally

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/) and Git.

```bash
git clone https://github.com/auraCodesKM/backStory.git
cd backStory
uv sync

# No model or GPU needed:
uv run pytest -q
uv run python cli.py demo
uv run python cli.py eval --split dev8 --replay
```

The test suite currently reports **223 passed and 4 known failures**. The four failures are documented deletion traps, not hidden or skipped. See [Known limitations](#known-limitations) and [EXP-40](research/experiment-log.md#exp-40-trap-deletion-misses-c25-and-s06-diagnosis-and-a-rejected-candidate-completed-accepted-as-known-limitations).

### Run with live models

Install [Ollama](https://ollama.com), then pull the default models:

```bash
ollama pull qwen3.5:9b
ollama pull gemma4:e4b
ollama pull qwen3-embedding:0.6b
uv run python cli.py chat alice
```

The extraction model runs after the conversation ends. The reply path does not call the extraction model.

### Persistent storage

A persistent store requires an HMAC key kept outside the database. Without one, the CLI uses a temporary store.

```bash
python -c "import secrets; print(secrets.token_hex(32))" > ~/.backstory_memory_key
export MEMORY_HMAC_KEY_FILE=~/.backstory_memory_key
export MEMORY_DB=~/backstory.db
```

### Model configuration

The default provider is local Ollama. An OpenAI-compatible endpoint can be configured with environment variables or a git-ignored `.env` file. See [`.env.example`](.env.example) and run:

```bash
uv run python cli.py config
```

| Role | Default | Environment variable |
|---|---|---|
| Extraction | `qwen3.5:9b` | `MEMORY_MODEL` |
| Risk check | `gemma4:e4b` | `MEMORY_VERIFY_MODEL` |
| Embeddings | `qwen3-embedding:0.6b` | `MEMORY_EMBED_MODEL` |
| Provider | `ollama` | `MEMORY_LLM_PROVIDER` |

Changing a model changes proposals, not the deterministic policy. Evaluate a new model before relying on it.

## CLI

| Task | Command |
|---|---|
| Interactive chat | `uv run python cli.py chat USER` |
| Generate assistant replies | `uv run python cli.py chat USER --reply` |
| Ingest conversations | `uv run python cli.py ingest PATH` |
| List memories | `uv run python cli.py list USER` |
| Explain retrieval | `uv run python cli.py explain USER "message"` |
| Forget a memory | `uv run python cli.py forget USER ID` |
| Delete all user memories | `uv run python cli.py forget-all USER` |
| Demo | `uv run python cli.py demo` |
| Replay development evaluation | `uv run python cli.py eval --split dev8 --replay` |
| Run live evaluation | `uv run python cli.py eval --split NAME --out run.json` |
| Benchmark | `uv run python cli.py bench` |
| Show configuration | `uv run python cli.py config` |

In chat: `/end` finishes the conversation and starts learning; `/list`, `/forget ID`, `/summary` and `/quit` are also available.

Output is redacted by default. `--debug` provides additional trace detail, but sensitive rejected facts remain withheld.

## Future work

1. Improve deletion intent recognition using broader development data, while keeping confirmation for ambiguous targets.
2. Improve sensitive-content and consent detection, including mixed facts and more varied phrasing.
3. Improve attribution when a message contains several people and relationships.
4. Improve extraction recall without increasing false memories.
5. Make update attributes more consistent.
6. Improve retrieval thresholds and query handling.
7. Expand evaluation with larger, human-labelled held-out sets.

**Scaling, designed but not built:**

- **Multi-device:** one server-side store per user behind an authenticated API.
- **Storage:** move the SQL boundary to Postgres; add `pgvector` only when scans become a bottleneck.
- **Ingestion:** queue finished conversations and process them with stateless workers.
- **Inference:** batch model requests with an inference server such as vLLM.
- **Operations:** per-user encryption keys, deletion audit events without memory text, and per-stage latency/error metrics.

See [future scale architecture](ARCHITECTURE.md#future-scale-architecture-documented-not-built).

## Repository guide

| Path | Contents |
|---|---|
| `memory/` | Memory engine: extraction, policy, lifecycle, storage and model client |
| `cli.py`, `demo.py` | CLI and scripted demonstration |
| `tests/` | Unit, integration and provider tests |
| `eval/` | Corpus, labels, evaluator and results |
| `llm_cache/` | Recorded model outputs for offline replay |
| `models/` | Vendored static word vectors |
| `provided/` | Assignment and supplied conversations |
| `research/` | [Research index](research/README.md), rounds, experiments and reviews |
| `sessions/` | Coding-agent transcripts and [session notes](sessions/README.md) |

| | |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Data flows, thresholds and enforcement points |
| [DECISIONS.md](DECISIONS.md) | Decision records and their history |
| [research/README.md](research/README.md) | Research index and reading order |
| [Round 8 report](research/rounds/round-8-privacy-and-release.md) | Final evaluation and methodology |
| [Experiment log](research/experiment-log.md) | Hypotheses, measurements and rejected approaches |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Setup and the safe-change process |
| [sessions/README.md](sessions/README.md) | Coding-agent session transcripts |

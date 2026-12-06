# Harmony Memory Layer

A long-term memory layer for a chat assistant. It learns durable facts from finished conversations, retrieves only relevant memories, updates changed facts, and handles requests to forget.

> **Project status:** take-home implementation; locally runnable, not production-hardened.
>
> - **Unseen evaluation:** 8 held-out users, run once on frozen code.
> - **Strengths:** no money or child facts stored in the held-out set; no cross-user exposure observed.
> - **Main weakness:** only **1 of 12** natural-language deletion requests was carried out on unseen users.
> - **Known test status:** 223 passed; 4 documented deletion-trap tests fail. Details below.

## At a glance

| | |
|---|---|
| **Stack** | Python 3.12 · SQLite/FTS5 · Ollama · local embeddings |
| **Entry point** | `cli.py` |
| **Reply-path target** | ≤300 ms added latency |
| **Measured reply path** | p95 69 ms at 3,000 memories |
| **Estimated cost** | $0.015–0.017/user/month under documented assumptions |
| **Evaluation corpus** | 39 synthetic users; 31 development, 8 held out |

**Start here:** [Architecture](#architecture) · [Run locally](#run-locally) · [Evaluation](#evaluation) · [Known limitations](#known-limitations) · [Research index](research/README.md)

---

## The assignment

The memory layer must:

1. Learn what to remember about a user from conversations.
2. Use relevant memories when the same user starts a new conversation.
3. Let users see and delete remembered information, including by saying “forget that”.
4. Update a memory when something changes.

The assignment also creates competing requirements: remember useful facts without becoming intrusive; protect sensitive information; support deletion; work across devices; stay below $0.02/user/month and add no more than 300 ms to replies.

## Capabilities

“Held out” refers to the 8 unseen users in `heldout4`. See [full results](#evaluation).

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

These are measured results, not guarantees. Zero observed leaks in a small synthetic set does not prove privacy.

## Architecture

The system has two main paths: learning happens after a conversation ends; retrieval and deletion happen during a user turn.

```mermaid
flowchart TD
    A[Finished conversation] --> B[LLM proposes candidate facts]
    B --> C[Grounding: quote must match user message]
    C --> D[Independent risk check]
    D --> E{Deterministic admission policy}
    E -->|Reject| F[Record reason; do not store]
    E -->|Accept| G[Update or add memory]
    G --> H[Tombstone check]
    H --> I[(SQLite: rows, FTS5, vectors)]

    J[New user message] --> K{Deletion request?}
    K -->|No| L[Hybrid retrieval + relevance thresholds]
    L --> M[Top memories or nothing]
    M --> N[Assistant reply]
    K -->|Yes| O{Clear target?}
    O -->|One clear match| P[Hard delete + tombstone]
    O -->|Ambiguous / meaning-only| Q[Ask for confirmation]
    Q -->|User confirms| P
    I --> L
    I --> O
    P -. blocks re-learning .-> H
```

### Main components

| Component | Code | Responsibility |
|---|---|---|
| Extraction | `memory/extract.py` | Proposes facts with quotes from the user's messages |
| Risk check | `memory/verify.py` | Independent check for sensitive categories; can reject, never admit |
| Policy | `memory/policy.py` | Deterministic admission and deletion-intent rules |
| Lifecycle | `memory/memory.py` | Ingestion, reply path, updates and deletion |
| Store | `memory/store.py` | SQLite, per-user scoping, retrieval, hard deletion and tombstones |
| Model client | `memory/llm.py` | Ollama or OpenAI-compatible providers |

**Core design rule:** the model proposes; deterministic code decides. Models do not write to the database or authorise deletion.

See [ARCHITECTURE.md](ARCHITECTURE.md) for data flows, thresholds and enforcement points. See [DECISIONS.md](DECISIONS.md) for the ADR index and decision history.

## Run locally

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/) and Git.

```bash
git clone https://github.com/auraCodesKM/harmony-memory-layer.git
cd harmony-memory-layer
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
python -c "import secrets; print(secrets.token_hex(32))" > ~/.harmony_memory_key
export MEMORY_HMAC_KEY_FILE=~/.harmony_memory_key
export MEMORY_DB=~/harmony.db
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

## Example behaviour

A recorded live session demonstrates mixed admission and retrieval:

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

This is an abridged example. IDs and timings vary between runs. The full trace and additional examples are in the CLI demo and research reports.

## Evaluation

The corpus contains 39 synthetic users with labels for extraction, retrieval, updates and deletion.

| Split | Users | Purpose |
|---|---:|---|
| `dev8` | 31 | Development, diagnosis and model comparisons |
| `heldout4` | 8 | Unseen evaluation, run once on frozen code |

### Held-out results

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

**Interpretation:** privacy checks held for money and child facts in this small test, but one sensitive fact passed and three other-person facts were attributed to the user. Retrieval is moderate. Natural-language deletion is the clearest weakness.

### Latency and cost

Measured on an RTX 4090:

- Reply-path memory work: p95 **69 ms** at 3,000 memories.
- Deletion turn: p95 **170 ms** at 3,000 memories.
- Extraction: p50 **5.4 s** per conversation, off the reply path.
- Estimated cost: **$0.015–0.017/user/month**, under the assumptions in the [Round 8 report](research/rounds/round-8-privacy-and-release.md).

For methodology, confidence intervals, development comparisons and full resource measurements, see the [Round 8 report](research/rounds/round-8-privacy-and-release.md).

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

The four failing tests remain visible. Their labels and assertions were not weakened. The full diagnosis and rejected experiment are documented in [EXP-40](research/experiment-log.md#exp-40-trap-deletion-misses-c25-and-s06-diagnosis-and-a-rejected-candidate-completed-accepted-as-known-limitations).

## Future work

1. Improve deletion intent recognition using broader development data, while keeping confirmation for ambiguous targets.
2. Improve sensitive-content and consent detection, including mixed facts and more varied phrasing.
3. Improve attribution when a message contains several people and relationships.
4. Improve extraction recall without increasing false memories.
5. Make update attributes more consistent.
6. Improve retrieval thresholds and query handling.
7. Expand evaluation with larger, human-labelled held-out sets.

### Scaling (designed, not implemented)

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

### Further reading

- [Architecture](ARCHITECTURE.md) — data flows, thresholds and enforcement.
- [Decision records](DECISIONS.md) — current decisions and ADR history.
- [Research index](research/README.md) — recommended reading order.
- [Round 8 report](research/rounds/round-8-privacy-and-release.md) — final evaluation and methodology.
- [Experiment log](research/experiment-log.md) — hypotheses, measurements and rejected approaches.
- [Contributing](CONTRIBUTING.md) — setup and safe change process.
- [Coding-agent sessions](sessions/README.md) — session transcript index.

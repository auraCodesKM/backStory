# Harmony Memory Layer

Long-term memory for a chat assistant. It learns durable facts about a user from finished conversations, uses one only when it helps the current message, lets the user see, correct and delete what it holds, and refuses to keep what it must not: money, children, and health or religion without the user's consent.

Everything runs locally: two open models in Ollama, SQLite, and about 1,400 lines of Python in the product package. The model proposes facts; deterministic code decides what is stored, what is retrieved and what is deleted.

## Demo

```bash
uv run python cli.py demo          # scripted walk-through of every requirement; replays recorded model output, no GPU
uv run python cli.py chat alice    # talk to it yourself (needs Ollama), with a trace of every decision
```

An interactive session (live models, RTX 4090, abridged):

```
> hi! I moved to Pune last month for a new job as a data engineer. I'm vegetarian, and my rent here is 28k a month.
> also my sister Asha is a nurse in Leeds and she loves jazz. I was diagnosed with asthma last year but you don't need to remember that.
> /end
  learn alice-chat-…: extraction 22488 ms (1023 tokens in / 907 out) | risk check 3304 ms | admission + storage 516 ms
    SAVED    [1]  Lives in Pune.
    SAVED    [2]  Works as a data engineer.
    SAVED    [3]  Is vegetarian.
    REJECTED sensitive_money              [withheld]
    REJECTED other_person                 [withheld]
    REJECTED other_person                 [withheld]
    REJECTED sensitive_health_no_consent  [withheld]
> forget that I'm vegetarian
  deletion: deleted [3] (hard delete + tombstone; will not be learned again)
  reply-path memory work: 46.3 ms (measured)
```

Rejected facts are never printed, only their reason. The extraction time above includes queueing behind an evaluation that was running on the same GPU; on an idle GPU it is about 5 s.

## Features

- **Learns after the conversation, not during it.** One extraction call per finished conversation. Every fact must quote the user's own words, or it is dropped.
- **Privacy enforced by code, checked twice.** Rules, the extraction model's labels and an independent second model must all agree that a fact is safe. Any of them can reject it; none can admit it alone.
- **Consent scoped to the fact.** "Please remember I'm diabetic" covers the diabetes, not the knee surgery mentioned earlier. "You don't need to remember that" is not consent.
- **Relevant memories only.** At most 3 memories per reply, plus standing instructions ("use km"). If nothing is relevant, nothing is injected.
- **Updates replace the old value.** "Moved to Pune" replaces "Lives in Delhi", but never "Likes Python". The old value is kept as hidden history, except for sensitive facts, which are deleted.
- **Deletion in plain language.**
  - "forget my band", "forget that" and "delete all my memories" work directly; deletion by id works in the CLI.
  - A vague or meaning-only match is offered first, and only a "yes" in the same conversation deletes it.
  - Deletion is a hard delete plus a keyed-hash tombstone, so the fact is never learned again.
- **Isolation.** Every query is scoped to one user. Evaluations check for cross-user leaks; none have been observed.
- **Evaluator CLI:** a trace of every stage with measured latency, retrieval explanations, metrics on labelled data, and benchmarks.

## Architecture

```
LEARN (after a conversation ends; off the reply path)
conversation ─► extract.propose   Qwen3.5-9B, JSON schema: fact · quote · subject · attribute · change · labels
             ─► verify.check      Gemma 4 E4B reads only the user's words: money? child? health? religion?
             ─► extract.locate    the quote must be in a user message, else "ungrounded"
             ─► policy.admit      code: questions, guesses, other people, children, money → drop;
                                  health/religion → only with consent scoped to that fact
             ─► Store.add         tombstone check under the write lock ─► SQLite (+ FTS5 + vector)

REPLY (every user turn; no chat-model call; p95 < 100 ms at 3,000 memories)
message ─► deletion request?  ─► forget: exact match deletes; anything weaker is asked about (yes/no)
        ─► Store.retrieve     BM25 ⊕ Qwen3-Embedding-0.6B, both gated, top 3 by rank fusion ─► context block

UPDATE   new fact with the same attribute ─► old value superseded (sensitive: deleted)
DELETE   rows + older versions + FTS terms, in one transaction ─► HMAC tombstones block re-learning
```

Details: [ARCHITECTURE.md](ARCHITECTURE.md).

## Tech stack

| | |
|---|---|
| Language | Python 3.12, managed with [uv](https://docs.astral.sh/uv/) |
| Storage | SQLite (FTS5, `secure_delete`, no WAL), one file |
| Extraction | `qwen3.5:9b` in Ollama (6.6 GB) |
| Risk check | `gemma4:e4b` in Ollama |
| Retrieval | `qwen3-embedding:0.6b` in Ollama; offline fallback `potion-base-8M` static vectors (vendored) |
| Dependencies | `numpy`, `model2vec`; tests: `pytest` |

## Quick start

**Prerequisites:** Python 3.12, uv, git. For live models: [Ollama](https://ollama.com) and a GPU with about 11 GB free (the three models measured 10.3 GB of VRAM on an RTX 4090). Tests, the demo and evaluation replay need no GPU.

```bash
git config --global core.autocrlf false          # evaluation data is hash-checked
git clone -b r7-practical https://github.com/auraCodesKM/harmony-memory-layer.git
cd harmony-memory-layer
uv sync
export PYTHONUTF8=1                               # PowerShell: $env:PYTHONUTF8 = "1"
uv run pytest -q                                  # no model needed
uv run python cli.py demo                         # replays recorded model output
```

**Live models** (needed for new conversations):

```bash
ollama pull qwen3.5:9b              # extraction
ollama pull gemma4:e4b              # risk check
ollama pull qwen3-embedding:0.6b    # retrieval
```

**A persistent store** needs a key kept outside the database. The code never creates one silently; without a key, the CLI uses a temporary store.

```bash
python -c "import secrets; print(secrets.token_hex(32))" > ~/.harmony_memory_key
export MEMORY_HMAC_KEY_FILE=~/.harmony_memory_key   # PowerShell: $env:MEMORY_HMAC_KEY_FILE = "$HOME\.harmony_memory_key"
export MEMORY_DB=~/harmony.db                       # SQLite file, created on first use
```

| Variable | Default | |
|---|---|---|
| `MEMORY_MODEL` | `qwen3.5:9b` | extraction model |
| `MEMORY_VERIFY_MODEL` | `gemma4:e4b` | risk check; `off` disables it |
| `MEMORY_EMBED_MODEL` | `qwen3-embedding:0.6b` | `off` → static-vector fallback |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | |
| `MEMORY_HMAC_KEY_FILE` | — | required for a persistent store |
| `MEMORY_LLM_CACHE` | unset | evaluation replay only; never in the product (cached output can hold deleted text) |

**CLI commands:**

| command | what it shows |
|---|---|
| `cli.py chat USER [--reply]` | each turn: deletion handling, retrieval explanation, measured memory time. `/end`: extraction, risk check, every decision with its reason, stage timings. `/list`, `/forget ID`, `/summary` |
| `cli.py ingest FILE` | the same trace for a JSONL file of conversations, e.g. `"provided/take home/conversations.jsonl"` |
| `cli.py explain USER "message"` | what one message would inject, and why (word match, meaning match, scores) |
| `cli.py list USER [--all]`, `forget USER ID…`, `forget-all USER` | inspect and delete |
| `cli.py eval --split dev8 [--replay]` | precision, recall, F1, R@5, abstention, update and deletion accuracy, privacy violations, with 95% CIs |
| `cli.py bench` | reply-path latency at 30/300/3,000 memories, loaded models and VRAM |

The chat's session summary is live counts, not accuracy: precision and recall need labelled data, which is what `eval` is for.

## Running your own evaluation

The corpus is 39 synthetic users (31 for development, 8 held out) with gold labels for every candidate fact, query, update and deletion (`eval/corpus/`, labelling rules in `GUIDELINES.md`).

```bash
# replay: recorded model outputs from llm_cache/, no GPU, reproduces the reported numbers
uv run python cli.py eval --split dev8 --replay

# fresh inference: live models (about 25 minutes for the 31 development users on an RTX 4090)
uv run python cli.py eval --split dev8 --out run.json
```

To evaluate on new data, write users in the same format (`python -m eval.corpus.validate --user pNN` checks a file), add them as a split in `eval/corpus/splits.json`, and run `cli.py eval --split NAME`. Unseen splits print aggregates only.

## Results

RESULTS_TABLE

Full report, with baselines, confidence intervals and every experiment: [research/ROUND8.md](research/ROUND8.md).

## Privacy and limitations

PRIVACY_LIMITATIONS

## Engineering decisions

The decisions that shaped the system, each with the options considered, the evidence, the trade-off and when to revisit it: [DECISIONS.md](DECISIONS.md). The most important:

- **The model proposes; code decides** (ADR-07, ADR-20). The models label and suggest. Admission, deletion and retrieval are deterministic, tested code. A model label can only make a decision stricter.
- **A second, different model as a risk check** (ADR-34). It runs instead of more keywords, and instead of asking the extraction model to grade itself. Only the checks that measured well are enforced.
- **Privacy before recall** (ADR-35, ADR-38). Consent is scoped to the fact. Unclear attribution or a possible minor is rejected. This costs some recall, which is measured and reported.
- **No model on the reply path** except one embedding lookup with a timeout and a static fallback, so replies stay under 100 ms (ADR-29).
- **SQLite, not a vector database** (ADR-03). At thousands of memories per user, a scan takes milliseconds, and deletion stays one transaction over one file.
- **Similarity can offer a deletion, never perform one** (ADR-37).

## Future improvements

- Split facts that merge a consented and an unconsented part ("took warfarin after a blood clot").
- Recall of facts mentioned in passing in long messages, the largest remaining miss.
- Consent and deletion phrasing in languages other than English.
- A labelled set written by people rather than models, and a larger one: 8 users per split gives wide intervals.
- The production design for many devices and users (server store, ingestion queue, encryption with per-user keys, deletion audit log) is described in [ARCHITECTURE.md](ARCHITECTURE.md#future-scale-architecture-documented-not-built) and not built.

## Repository structure

| path | |
|---|---|
| `memory/` | the product: `store.py` (all SQL), `policy.py` (admission rules), `extract.py`, `verify.py`, `memory.py` (lifecycle), `llm.py` (Ollama) |
| `cli.py`, `demo.py` | evaluator CLI and scripted demo |
| `tests/` | unit and integration tests (no model needed) |
| `eval/corpus/` | labelled corpus, splits, manifests, the evaluator; `eval/r8/` round 8 analysis tools |
| `eval/results/` | every reported run, by round |
| `llm_cache/` | recorded model outputs for replay |
| `research/` | reports per round, experiment log, earlier research |
| `DECISIONS.md`, `ARCHITECTURE.md` | decision records and design |
| `provided/` | the assignment and its data |
| `sessions/` | every coding-agent transcript, unedited |

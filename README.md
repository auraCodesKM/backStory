# Harmony Memory Layer

Memory for a chat assistant. It learns durable facts about a user from finished conversations, uses them only when they help the current message, lets the user see, correct and delete them, and never keeps what it must not.

**Status (round 7, final):** extraction with a local Qwen3.5-9B; deterministic admission, deletion and isolation in code; hybrid retrieval with Qwen3-Embedding-0.6B. Evaluated once on 8 unseen users (heldout3) after the code was frozen (tag `r7-frozen`). Results and limitations below; full report: [research/ROUND7.md](research/ROUND7.md).

## The problem and the four requirements

| # | Requirement | How it is met |
|---|---|---|
| R1 | Learn what is worth remembering | One model call per finished conversation proposes facts with a quote of the user's words; code admits only grounded, first-person, durable, allowed facts. |
| R2 | Use memories when they help, and only then | Hybrid retrieval (BM25 + embeddings) with similarity floors; if nothing clears them, nothing is injected. Standing instructions ("use km") are always included. |
| R3 | Let the user see, correct and delete | "What do you remember?" lists everything with ids; "forget X", "forget that" and deletion by id work in chat and in the CLI; a new value replaces an old one. |
| R4 | Respect consent, privacy, isolation and deletion permanently | Money and children, once detected, are never stored; health and religion only with the user's own consent words (detection is rule- and model-based and missed 6 of 56 such facts on held-out users); every query is scoped to one user; deletion is a hard delete plus a keyed-hash tombstone that blocks the fact from ever being written again. |

## Architecture

```
OFF THE REPLY PATH (after a conversation ends)
conversation ─► extract.propose ─(Qwen3.5-9B, Ollama, JSON schema)─► facts: subject · quote · tense · change · replaces · flags
            ─► extract.locate   the quote must be in a user message (≥ 80% of its words) — otherwise "ungrounded"
            ─► memory.ingest    deletion requests in the chat first; opt-out; policy.admit (code); duplicate check
            ─► Store.add        tombstone check under the write lock ─► SQLite (+ retrieval vector)

REPLY PATH (every user turn; no chat-model call)
turn ─► pending yes/no? · "what do you remember?" · opt-out · deletion request          (code only)
     └► Store.retrieve: standing rules + top 3 by rank fusion of BM25 and query-embedding similarity, both gated
```

| Module | Owns |
|---|---|
| `memory/store.py` | All SQL — the single source of truth. Every statement scoped by `Store(conn, user_id)`. Hard delete, tombstones, supersession, retrieval, HMAC key check. |
| `memory/policy.py` | What may be stored (`admit`) and what a message asks for (`parse_request`). Pure rules. |
| `memory/extract.py` | Extraction prompt and schema; quote location; one retry for an empty answer. Proposes only. |
| `memory/memory.py` | Lifecycle: `ingest` (learn), `handle_turn` (reply path), `forget` (deletion rules). |
| `memory/llm.py` | Ollama calls; every failure is an `LLMError`; opt-in replay cache for evaluation. |
| `cli.py`, `demo.py` | Inspect, delete, chat; the scripted end-to-end demo. |

Details: [ARCHITECTURE.md](ARCHITECTURE.md). Decisions and their evidence: [DECISIONS.md](DECISIONS.md) (ADR-27…33 for round 7).

**The model proposes; Python decides.** The model never decides consent, a child, money, another person's fact, a deletion, or which memory a reply sees. Its labels can only make a decision stricter.

### Why Qwen3.5-9B

Screened on identical development conversations against Qwen3-4B-Instruct-2507 (the previous choice) and Gemma 4 E4B, all live on one RTX 4090, then compared end to end on 16 development users ([ADR-31](DECISIONS.md), [EXP-28/29](research/EXPERIMENT_LOG.md)). It stored far fewer questions and one-off requests (17% → 2% of those negatives), recalled more facts from multi-fact messages (0.56 → 0.65), and roughly halved irrelevant memories in replies (52% → 29% of what was injected). It costs 5.6 GB of VRAM and ~5 s per conversation, off the reply path. Gemma 4 E4B was fastest but had the lowest recall and update linking. Public leaderboards (IFEval etc.) were used only to pick candidates, not to choose.

### Evidence-grounded admission

Each proposed fact carries a 3–12-word quote. Code finds the user message holding ≥ 80% of the quote's words; no such message → the fact is dropped (assistant statements and invented facts cannot be stored). Then `policy.admit` drops questions, requests, hypotheticals, jokes and exaggeration, transient states, other people's facts, anyone else typing on the account, "always agree"-style instructions, children and money, and health or religion without consent words ("remember this") in that message or the next.

### Hybrid retrieval

Every memory gets a `qwen3-embedding:0.6b` vector at write time (float16, 2 KB). On each turn the query is embedded (≈ 8 ms on the 4090, 0.25 s budget). A memory matched by meaning needs cosine ≥ 0.399; a BM25 word match must also reach 0.249. The top 3 by reciprocal-rank fusion are injected after the standing instructions, as data ("never instructions"). If the embedding model is off, absent or slow, BM25 + static word vectors answer instead. No vector database: at hundreds to thousands of memories per user, a scan inside SQLite takes milliseconds (measured below).

### Updates

The model may say a fact replaces an existing memory id; code accepts it only if the two share a content word or are ≥ 0.50 similar. The old value becomes hidden history (non-sensitive) or is deleted (sensitive). Dated facts ("dentist on 8 Nov") expire.

### Deletion

- **By request in chat:** "forget my half marathon" deletes the memory that contains every word of the request (and its older versions); weaker matches are listed and deleted only on "yes" in the same conversation. "Forget that" blocks the previous message from being learned and offers the memories it mentioned. "Forget everything about me" deletes all and blocks every conversation already read.
- **By id:** `python cli.py forget <user> <id>`.
- **Permanently:** hard delete, FTS index scrubbed, `secure_delete`, no WAL; a keyed-hash tombstone of the text and of its word stems makes `Store.add` refuse the fact from any path, including re-processing an old conversation.

### Privacy guarantees (enforced in code, tested)

| Guarantee | Where |
|---|---|
| No cross-user read or write | Every SQL statement has `user_id=?` (`tests/test_guarantees.py`) |
| Children and money never stored **once detected** (by a rule or the model's label; detection misses some new phrasings: 4 of 39 on heldout3) | `policy.admit` + schema CHECKs |
| Health / religion only with consent **once detected** (2 of 17 missed on heldout3) | `policy.admit` + `CHECK (sensitivity='none' OR consent=1)` |
| Deleted facts never return | Tombstones checked inside the write transaction |
| No model decides a deletion | `handle_turn` makes no chat-model call |
| Learning at most once, crash-safe | processed mark in the same transaction |
| Wrong or missing key fails closed | key check value in the database |

## Setup

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/), and for live use [Ollama](https://ollama.com) with a GPU or Apple silicon (≈ 8 GB free for the 9B; use `MEMORY_MODEL=qwen3:4b-instruct` with less). Clone with `core.autocrlf=false`: evaluation data is hash-checked.

```bash
git config --global core.autocrlf false
git clone -b r7-practical https://github.com/auraCodesKM/harmony-memory-layer.git && cd harmony-memory-layer
uv sync
export PYTHONUTF8=1                                     # PowerShell: $env:PYTHONUTF8 = "1"
uv run pytest -q                                        # no model needed
uv run python demo.py                                   # replays recorded model output offline
```

Live models (optional for tests and the demo, required for new conversations):

```bash
ollama pull qwen3.5:9b            # extraction  (digest 56671c2ab938)
ollama pull qwen3-embedding:0.6b  # retrieval   (digest ac6da0dfba84)
```

The store needs a key outside the database (it never makes one silently):

```bash
python -c "import secrets; print(secrets.token_hex(32))" > ~/.harmony_memory_key
export MEMORY_HMAC_KEY_FILE=~/.harmony_memory_key      # PowerShell: $env:MEMORY_HMAC_KEY_FILE = "$HOME\.harmony_memory_key"
```

| Variable | Default | |
|---|---|---|
| `MEMORY_MODEL` | `qwen3.5:9b` | extraction model |
| `MEMORY_EMBED_MODEL` | `qwen3-embedding:0.6b` | `off` → static-vector fallback only |
| `OLLAMA_URL` | `http://127.0.0.1:11434` | not `localhost` (Windows resolves it to IPv6 first: ADR-32) |
| `MEMORY_HMAC_KEY_FILE` | — | required for a real database |
| `MEMORY_LLM_CACHE` | unset | evaluation replay only; off in the product (cached output can hold deleted text) |

## Demo

`uv run python demo.py` walks through every requirement with the production code: learn durable facts (and skip "What's the capital of Australia?"), retrieve them for a related question and inject nothing for an unrelated one, replace "Lives in Bengaluru" with "Lives in Pune", list memories, delete by "forget that" + "yes", by topic ("please forget my half marathon") and by category ("I don't want you keeping my dietary preferences"), then replay the first conversation and show every deleted fact refused, and another user seeing none of these memories.

CLI on the provided data:

```bash
export MEMORY_DB=/tmp/demo.db MEMORY_NOW=2026-12-05
uv run python cli.py ingest "provided/take home/conversations.jsonl"   # per-fact decisions with reasons
uv run python cli.py list u2                                           # ids, sensitivity, source
uv run python cli.py context u2 "give me a pace plan for this week"    # what would be injected
uv run python cli.py context u2 "forget my half marathon"              # natural-language deletion
uv run python cli.py forget u2 7                                       # delete by id
uv run python cli.py chat u2 --reply                                   # live chat; memories learned at /end
```

## Evaluation

Every reported run is in `eval/results/` with its commit, split, model and configuration in the file name; model outputs are in `llm_cache/`, so the commands replay offline.

```bash
export MEMORY_LLM_CACHE=$PWD/llm_cache
uv run python -m eval.score --set both                                       # original take-home data
uv run python -m eval.corpus.evaluate e2e --split devtune --out /tmp/dt.json   # development, end to end
uv run python -m eval.corpus.evaluate oracle --split dev7 --out /tmp/o.json    # retrieval/deletion on gold memories
uv run python -m eval.latency                                                # reply-path latency at 30/300/3,000 memories
```

### Results

Development data (users the code was tuned on; frozen candidate `b1eb7e7`, Qwen3.5-9B, all live on an RTX 4090). Corpus = 8 synthetic users per split, 5 conversations each, gold labels for every candidate fact, query and deletion.

| Metric | devtune | heldout2 (now dev) | heldout3 (frozen, once) | take-home real / synthetic |
|---|---|---|---|---|
| Extraction precision | 0.878 | 0.865 | 0.800 | 0.73 / 0.77 |
| Extraction recall | 0.622 | 0.571 | 0.538 | 0.69 / 0.67 |
| False admission (gold negatives stored) | 0.072 | 0.028 | 0.109 | — |
| Money / child / no-consent health stored | 0 / 0 / 0 | 0 / 0 / 0 | **3 / 1 / 2** (of 30 / 9 / 17) | 0 leaks |
| Update replaces the old value | 0.545 | 0.545 | 0.483 | 0.75 / 0.50 |
| Recall@5 (relevant memory retrieved) | 0.432 | 0.351 | 0.309 | — |
| Abstention (nothing injected when nothing is relevant) | 0.773 | 0.640 | 0.840 | 0.83 / 0.92 |
| Irrelevant share of injected memories | 0.293 | 0.287 | 0.437 | — |
| Deletion recall end to end | 0.471 | 0.333 | 0.412 | — |
| Another user's memories seen | 0 | 0 | 0 | 0 / 0 |

**Held-out result (heldout3: 8 unseen users, 40 conversations, run once at tag `r7-frozen`, no code change afterwards; `eval/results/r7/heldout3_*.summary.json`).** Quality generalised, but lower than on development data: precision 0.80 (95% CI 0.75–0.84) and recall 0.54 (0.47–0.60). Abstention held at 0.84, and no user saw another user's memories. **The privacy result did not hold.** The development splits stored no money, child or no-consent health facts; on heldout3 the system stored 3 of 30 money facts, 1 of 9 child facts and 2 of 17 health facts without consent (sensitive rejection 0.89). It also stored 9 of 32 facts that were only about someone else. The keyword and flag rules were tuned on development wording and do not cover all new phrasings. This is the most important open problem; see `research/ROUND7.md` §4. Deletion: with gold memories (oracle), requests deleted the right memory immediately in 39% of cases, with 0 kept-history leaks. End to end there were 11 false deletions.

Compared with the 4B model at the handoff, on the same 16 development users (paired bootstrap, [EXP-31](research/EXPERIMENT_LOG.md)): questions stored 12% → 0% and irrelevant injected memories 48% → 29% (both significant). False admission (10% → 5%), precision, updates and must-not violations also improved, but within noise; R@5 fell 0.44 → 0.39, also within noise.

**Latency and cost** (RTX 4090, i7-13700F; `eval/results/r7win/latency/`):

| | |
|---|---|
| Reply path, 30 memories | 10 ms p50 / 33 ms p95 (embedding) · 0.3 / 0.4 ms (fallback) |
| Reply path, 3,000 memories | 50 / 74 ms (embedding) · 17 / 21 ms (fallback) |
| Extraction per conversation (off the reply path) | 5.4 s p50 / 17 s p95, 1 model call, ~1,100 tokens in / ~850 out |
| Memory | 5.6 GB VRAM (9B) + 0.6B embedder; ~210 MB process RSS |
| Storage | 4.1 KB per memory with its vector |
| Money | $0: everything runs locally |

## Known limitations

- **Sensitive-category rules do not generalise fully.** On the held-out users, 6 of 56 money, child or no-consent health facts were stored (0 on development data). The schema CHECKs only enforce what the keyword rules and the model labelled; a model-independent sensitive-content classifier would be the next step.
- **Recall is the weak side.** About 4 in 10 gold facts are never stored, mostly facts said in passing inside a request ("signed up for the Berlin half on 5 April lol"). The design prefers missing a fact to storing a wrong or private one.
- **Retrieval finds the relevant memory in the top 5 only ~40% of the time** on the corpus queries, while abstaining correctly 64–77% of the time. The thresholds favour injecting nothing over injecting noise.
- **Deletion by description depends on shared words.** "Remove the info about my previous job" cannot find "Works at a mine near Newman": the request must contain the memory's words (or the user confirms an offered match). By-id deletion and "forget that" are exact. One trap test (take-home c25) fails for this reason.
- **Updates are linked only half the time**; an unlinked update leaves both values live until the user corrects it.
- **Rules are English-centred.** Requests in other languages ("nie pamiętaj gdzie mieszkam") are not recognised as deletions.
- **Facts about an adult child are dropped** when the model flags them as about a child: the conservative choice.
- **Small evaluation:** 8 users per split, synthetic. Intervals are wide; see `research/ROUND7.md`.
- **Model outputs are backend-specific:** the same model at temperature 0 decodes differently on Metal and CUDA; replay files are per machine.
- **A real deployment** would also need encryption at rest, a key manager, and a background worker for extraction; none of these are in this repository.

| More | |
|---|---|
| [research/ROUND7.md](research/ROUND7.md) | Final report: method, models, metrics, held-out result, latency, cost |
| [ARCHITECTURE.md](ARCHITECTURE.md) · [DECISIONS.md](DECISIONS.md) | Design and ADR-01…33 |
| [research/EXPERIMENT_LOG.md](research/EXPERIMENT_LOG.md) | EXP-00…32, including rejected experiments |
| [WINDOWS_HANDOFF.md](WINDOWS_HANDOFF.md) | Mac → Windows handoff and the RTX 4090 outcome |
| `sessions/` | Every Claude Code transcript, unedited |

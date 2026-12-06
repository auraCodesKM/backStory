# Harmony Memory Layer

Long-term memory for a chat assistant: it learns facts about a user from finished conversations, brings back only the ones that help, updates them when they change, deletes them when asked, and refuses to keep what it must not.

> **Status:** a take-home project, evaluated end to end on 39 synthetic users.
> - Privacy rules held on unseen users: no money or child facts were stored.
> - Recall is moderate.
> - Recognising deletion requests worded in new ways is the main weakness: 1 of 12 succeeded on unseen users ([results](#results)).
>
> It runs locally (Python, SQLite, Ollama) and is not production-hardened.

**Contents:** [Problem](#the-problem) · [Capabilities](#capabilities-and-status) · [Architecture](#architecture) · [Design](#design-principles) · [Models](#models-and-providers) · [Quickstart](#quickstart) · [CLI](#cli-guide) · [Evaluation](#evaluating-on-unseen-data) · [Results](#results) · [Limitations](#limitations-and-known-failures) · [Future work](#future-work-and-scaling) · [Repository](#repository-layout-and-documentation)

---

## The problem

A chat assistant that forgets everything between conversations makes users repeat themselves: their units, their family, their projects, what they already tried. The [assignment](provided/take%20home/Harmony%20take-home%20-%20memory.pdf) asks for a memory layer that:

1. **learns** what to remember from a user's conversations;
2. **uses** the relevant memories when that user starts a new conversation;
3. lets the user **see** what is remembered and **delete** any of it, including by saying "forget that";
4. **updates** a memory when something changes ("I moved to Pune").

Seven stakeholder requests come with it, and several conflict:

| who | asked for | conflicts with |
|---|---|---|
| Product | "Remember everything about the user, forever." | Legal; "never creepy" |
| Legal | "Nothing sensitive: health, money, religion, children." | Users who want their diabetes taken into account |
| Users | "When I say forget something, it's gone everywhere, straight away." | Reliability across indexes; accidental deletion |
| Product | "Never feel creepy. Don't bring things up out of nowhere." | Helpful recall |
| Users | "It should work on my phone and my laptop." | "Ship it by tomorrow" |
| Finance | "Under $0.02 per user per month, at a million users." | Bigger, better models |
| Engineering | "Memory can't add more than 300 ms to a reply." | Model calls during the reply |
| Founder | "Ship it by tomorrow." | Everything above |

**What a useful memory must therefore do:**
- store durable facts about the *user*, not their questions, guesses, moods or other people;
- inject a memory only when it helps the current message, and nothing otherwise;
- make deletion immediate, complete and permanent;
- refuse sensitive data unless the user clearly asked for it, and never store money or children;
- stay fast and cheap enough to run on every message.

## Capabilities and status

"Unseen" means the 8 held-out users (heldout4), run once on frozen code. The numbers are explained under [Results](#results).

| capability | status | evidence (unseen users) |
|---|---|---|
| Learn facts from finished conversations | ⚠️ partial | precision 0.75, recall 0.54 |
| Refuse money and child facts | ✅ held | 0 of 20 money and 0 of 26 child facts stored |
| Health and religion only with consent | ⚠️ one miss | 1 of 20 stored without consent; 6 of 16 consented facts kept |
| Keep other people's facts out | ⚠️ partial | 3 of 42 stored as the user's |
| Inject relevant memories only | ⚠️ partial | relevant memory in top 5: 0.31; nothing injected when nothing is relevant: 0.60 |
| Show what is remembered | ✅ works | "what do you remember?" in chat; `cli.py list` |
| Delete by id, or "forget everything" | ✅ works | hard delete plus tombstones, tested |
| Delete from a natural-language request | ❌ weak | **1 of 12** requests carried out; 0 wrong memories deleted |
| Deleted facts never return | ✅ works | tombstones checked on every write (tests) |
| Update a changed fact | ⚠️ partial | old value replaced 0.47 of the time |
| User isolation | ✅ held | 0 cross-user memories seen |
| ≤ 300 ms added to a reply | ✅ met | p95 69 ms at 3,000 memories |
| < $0.02 per user per month | ❔ estimate only | about $0.015–0.017 under stated assumptions ([report §8](research/rounds/round-8-privacy-and-release.md#8-latency-cost-and-resources)) |
| Phone and laptop | ❌ not built | server-store design documented in [ARCHITECTURE.md](ARCHITECTURE.md#future-scale-architecture-documented-not-built) |

## Architecture

```mermaid
flowchart TB
  subgraph LEARN["① Learn: after a conversation ends (memory.ingest), never on the reply path"]
    C["Finished conversation"] --> X["Extraction model · extract.propose<br/>candidate facts, each with a quote of the user's words,<br/>subject, attribute, sensitivity labels"]
    X --> GR["Grounding · extract.locate<br/>quote must be in a user message"]
    GR --> RC["Independent risk check · verify.check<br/>second model: money? child? health? religion?"]
    RC --> PA{"Deterministic policy · policy.admit<br/>attribution · children · money · scoped consent ·<br/>questions · hypotheticals · duplicates"}
    PA -- "rejected (reason recorded)" --> DROP["Not stored"]
    PA -- admitted --> UPD{"Same attribute as a stored fact?<br/>memory._replaced"}
    UPD -- yes --> SUP["Supersede the old value<br/>(sensitive old value deleted)"]
    UPD -- no --> ADD["Add"]
    SUP --> TC{"Tombstone check · Store.add"}
    ADD --> TC
    TC -- "matches a deleted fact" --> DROP
    TC -- ok --> DB[("SQLite<br/>memories · FTS5 · vectors")]
  end

  subgraph REPLY["② Reply: every user message (memory.handle_turn), no chat-model call"]
    M["New user message"] --> DR{"Deletion request?<br/>policy.parse_request"}
    DR -- no --> RET["Store.retrieve<br/>BM25 ⊕ embedding similarity, both gated;<br/>rank fusion, top 3 + standing instructions"]
    RET --> FL{"Above relevance floors,<br/>active, unexpired?"}
    FL -- none --> NONE["Inject nothing"]
    FL -- yes --> CTX["Context block<br/>(facts, never instructions)"] --> A["Assistant reply model"]
  end

  subgraph FORGET["③ Delete: on the same turn (memory.forget), no model decides"]
    DR -- yes --> MT{"How clearly does a memory match?"}
    MT -- "one clear match<br/>(or 'everything')" --> HD["Hard delete row + older versions<br/>scrub FTS · write HMAC tombstones"]
    MT -- "vague, broad, or meaning-only" --> ASK["Reply asks: delete these? (yes/no)<br/>stored as pending"]
    MT -- "no match" --> NM["Nothing deleted;<br/>reply asks which memory"]
    ASK -- "'yes' on the next turn" --> HD
    ASK -- "anything else" --> KEEP["Kept"]
  end

  DB --> RET
  DB --> MT
  HD -. "tombstones block re-learning" .-> TC
```

| component | file | what it does |
|---|---|---|
| Extraction | [`memory/extract.py`](memory/extract.py) | One model call per finished conversation. Proposes facts as JSON. Every fact must quote the user, and code finds the source message from that quote. |
| Risk check | [`memory/verify.py`](memory/verify.py) | A different, smaller model answers yes/no per fact on money, child, health, religion. It can only reject. |
| Policy | [`memory/policy.py`](memory/policy.py) | Pure functions: what may be stored (`admit`) and what a message asks for (`parse_request`, `intent`). |
| Lifecycle | [`memory/memory.py`](memory/memory.py) | `ingest` (learn), `handle_turn` (reply path), `forget` (deletion), update rules. |
| Store | [`memory/store.py`](memory/store.py) | All SQL. Per-user scoping, CHECK constraints, hard delete with tombstones, retrieval. |
| Model client | [`memory/llm.py`](memory/llm.py) | Ollama or any OpenAI-compatible endpoint. JSON calls and embeddings. A failure stores nothing and is retried. |

Details, thresholds and data flows: [ARCHITECTURE.md](ARCHITECTURE.md).

## How it works

1. **During a conversation**, each user message passes through `handle_turn` in milliseconds. No chat model is called.
   - If the message is a deletion request, it is handled on that turn.
   - Otherwise, up to 3 relevant memories (plus standing instructions such as "use km") go into the reply prompt, marked as data rather than instructions.
2. **When the conversation ends**, the extraction model proposes candidate facts. Each one must quote the user's own words.
3. A **second model** checks each fact for money, children, health and religion.
4. **Deterministic code** decides what is stored. It rejects:
   - other people's facts, questions and hypotheticals;
   - anything about children or money;
   - health or religion without consent given for that specific fact.

   Every rejection has a recorded reason.
5. A new fact about the **same attribute** as an old one ("home city") replaces it.
6. A **deletion** removes the row, its older versions and its search-index entries in one transaction. It leaves keyed-hash tombstones, so the fact cannot be learned again from any path. Vague requests are confirmed first.

## Design principles

**1. The model proposes; code decides.** Language models are good at reading messy conversations and bad at guaranteeing anything. The model gets no write access. It returns candidate facts, and deterministic, tested code decides admission, updates, deletion and retrieval. A model label can only make a decision stricter. (ADR-07, ADR-20)

**2. Privacy before recall.** A missed preference costs one less helpful answer. A stored diagnosis without consent is a legal failure. So:
- every privacy check can reject a fact, and none can admit one alone;
- the system accepts lower recall, which is measured and reported, not hidden. (ADR-34, ADR-35, ADR-38)

**3. Nothing slow or uncertain on the reply path.** Extraction runs after the conversation. The reply path does one embedding lookup, with a 0.25 s timeout and a model-free fallback, and deletion needs no model at all. (ADR-01, ADR-29)

**4. Deletion is a database operation, not a model judgement.** A request that clearly names one memory deletes it at once. Anything vaguer is asked about, and similarity can offer a deletion but never perform one. Wrong deletions are worse than missed ones, and that choice shows in the held-out results. (ADR-24, ADR-37)

**5. Simple enough to ship.** One SQLite file, one Python package and two runtime dependencies. At thousands of memories per user, a scan takes milliseconds, so a vector database would add operations without adding quality. (ADR-03)

**6. Measure before believing.** Every change was evaluated on labelled development data. Held-out sets were written after the code was frozen and run once. Each experiment, including the failed ones, is in [research/experiment-log.md](research/experiment-log.md).

<details>
<summary><b>Stakeholder conflicts and how they were resolved</b></summary>

| tension | decision |
|---|---|
| Product "remember everything" vs Legal "nothing sensitive" | Remember durable facts about the user only. Money and children: never, even with consent. Health and religion: only with consent scoped to that fact, from the account holder. |
| Users "diabetes-aware advice" vs Legal | The consent path above. "Please remember I'm diabetic" covers the diabetes, not a knee surgery mentioned earlier. "You don't need to remember that" is not consent. |
| Users "gone everywhere, straight away" vs avoiding accidental deletion | Synchronous hard delete in the same turn, plus tombstones. Clear requests act at once; unclear ones ask. Similarity never deletes. |
| "Never creepy" vs helpful recall | At most 3 memories, each above a relevance floor. Nothing when nothing qualifies. The reply model is told not to mention facts the user did not raise. |
| Engineering 300 ms vs better models | Models run after the conversation. The reply path stays at 69 ms p95 with 3,000 memories. |
| Finance $0.02 vs model quality | Local open models; one extraction and one check per conversation, not per message. |
| Founder "ship tomorrow" vs phone and laptop | One file and one package now. The multi-device server design is documented, not built. |

</details>

<details>
<summary><b>What the model comparisons showed</b></summary>

All comparisons used development data, live, on one machine. Details are in [DECISIONS.md](DECISIONS.md#current-decisions-at-a-glance) and the experiment log.

**Extraction model** (ADR-28, ADR-31):

| model | outcome | key evidence |
|---|---|---|
| Qwen3.5-9B | **chosen** | Against Qwen3-4B-Instruct, end to end: questions stored 0.167 → 0.024; irrelevant share of injected memories 0.517 → 0.292 (both significant). p50 5.4 s per conversation, off the reply path. |
| Qwen3-4B-Instruct-2507 | previous default | Kept as the low-memory option (`MEMORY_MODEL=qwen3:4b-instruct`). |
| Gemma 4 E4B | rejected for extraction | Fastest, but the lowest recall and fewest update links. Reused as the risk checker. |
| Qwen3.5-4B, Granite 4.1 3B | rejected | Recall 0.56–0.62 and 0.58, with few update links. |
| Hosted Gemini Flash models | not adopted | $0.030–0.057 per user per month at paid prices, over the target. Every conversation would leave the device. |

**Risk check:** Gemma 4 E4B plus rules caught 81 of 82 money facts and 98 of 98 health facts, while falsely flagging 6–7 of 678 storable facts. Qwen3-4B was worse and was rejected (ADR-34). Its subject and "supported" answers were too noisy to enforce, so they are recorded but not used.

**Retrieval:** with gold memories, Qwen3-Embedding-0.6B raised top-5 recall from 0.58 to 0.62 and correct abstention from 0.73 to 0.81 over BM25 plus static vectors. Nomic and MiniLM gained less (ADR-29).

**Did not generalise:**
- Deletion matching was tuned on development phrasing: 57% of requests were matched immediately there, 10% on heldout4.
- Prompt variant v8b had higher precision but lost relationship recall and retrieval quality, so it was dropped (ADR-39).

</details>

## Models and providers

The provider is set by configuration; no code edits are needed. Privacy and policy decisions happen outside the provider, so changing the model changes only *proposals*, never the rules. Measure a new model with `cli.py eval` before trusting it: only the defaults below have been evaluated.

| role | default (local, Ollama) | variable |
|---|---|---|
| Extraction | `qwen3.5:9b` | `MEMORY_MODEL` |
| Risk check | `gemma4:e4b` | `MEMORY_VERIFY_MODEL` (`off` disables it) |
| Retrieval embeddings | `qwen3-embedding:0.6b` | `MEMORY_EMBED_MODEL` (`off`: static vectors, no network) |
| Provider | `ollama` | `MEMORY_LLM_PROVIDER`: `ollama` or `openai` |

**Local (default).** Install [Ollama](https://ollama.com), then pull the three models. They took 10.3 GB of VRAM on an RTX 4090; `qwen3:4b-instruct` is the lower-memory extraction option.

```bash
ollama pull qwen3.5:9b && ollama pull gemma4:e4b && ollama pull qwen3-embedding:0.6b
```

**Hosted, or another local server.** Any endpoint that speaks the OpenAI chat-completions API (`/chat/completions`, `/embeddings`) works: a hosted provider, vLLM, llama.cpp or LM Studio. Put the settings in `.env` (git-ignored; see [`.env.example`](.env.example)) or export them:

```bash
MEMORY_LLM_PROVIDER=openai
MEMORY_LLM_URL=https://api.example.com/v1
MEMORY_LLM_API_KEY=...                 # read per request, never stored, logged or cached
MEMORY_MODEL=your-chat-model
MEMORY_VERIFY_MODEL=your-small-model   # or off
MEMORY_EMBED_MODEL=your-embedding-model   # or off
```

`uv run python cli.py config` shows what is configured, without printing the key. A hosted provider sends every finished conversation to a third party; that privacy cost is the reason local is the default. With Ollama, use the native provider: its OpenAI-compatible endpoint ignores `think: false`. In a test, Qwen3.5 then took 29 s and 3,425 output tokens for a two-message conversation.

## Quickstart

Requirements: Python 3.12, [uv](https://docs.astral.sh/uv/) and git. Tests, the demo and evaluation replay need **no GPU and no model**.

```bash
git config --global core.autocrlf false     # evaluation data is hash-checked
git clone https://github.com/auraCodesKM/harmony-memory-layer.git
cd harmony-memory-layer
uv sync
export PYTHONUTF8=1                         # PowerShell: $env:PYTHONUTF8 = "1"

uv run pytest -q                            # 227 tests, no model needed; 4 known failures, see below
uv run python cli.py demo                   # end-to-end walkthrough from recorded model output
uv run python cli.py eval --split dev8 --replay   # reproduces the development results in ~20 s
```

To talk to it live, pull the models (above) and run `uv run python cli.py chat alice`.

A **persistent store** needs an HMAC key kept outside the database. The code never creates one silently; without a key, the CLI uses a temporary store that disappears on exit.

```bash
python -c "import secrets; print(secrets.token_hex(32))" > ~/.harmony_memory_key
export MEMORY_HMAC_KEY_FILE=~/.harmony_memory_key
export MEMORY_DB=~/harmony.db
```

## CLI guide

All commands call the production code in `memory/`; the CLI has no logic of its own. Output is **redacted by default**:
- a rejected fact is shown by its reason only;
- a consented health or religion memory is shown by its category only.

`--debug` prints those, plus the full context block. Facts rejected for money, children, health, religion or another person are never printed, even in debug.

| task | command |
|---|---|
| Interactive session with a step-by-step trace | `cli.py chat USER` (add `--reply` to generate replies). In-chat: `/end` learns from the conversation, plus `/list`, `/forget ID`, `/summary`, `/quit` |
| Learn from a file of conversations | `cli.py ingest "provided/take home/conversations.jsonl"` |
| View stored memories | `cli.py list USER [--all]` (`--all` includes replaced versions) |
| Why a memory would be retrieved | `cli.py explain USER "message"` |
| Why a fact was accepted or rejected | the trace of `chat` or `ingest`: every decision with the check that made it |
| Forget | in chat, "forget my band", "forget that" or "delete everything"; or `cli.py forget USER ID…`, `cli.py forget-all USER` |
| Demo | `cli.py demo` |
| Offline evaluation from recorded outputs | `cli.py eval --split dev8 --replay` |
| Fresh evaluation with live models | `cli.py eval --split NAME --out run.json` |
| Latency, memory, GPU | `cli.py bench` |
| Show configuration | `cli.py config` |

**A chat session** (live models, RTX 4090; ids and timings vary):

```text
$ uv run python cli.py chat alice          # "> " marks what was typed; abridged, long lines wrapped
> I just moved to Pune for a new job as a data engineer. I'm vegetarian. My sister Asha is a nurse in Leeds
  and loves jazz. I was diagnosed with asthma last year, but you don't need to remember that.
> /end
  learn alice-chat-…: extraction started (2 messages)
  learn alice-chat-…: extraction completed in 5114 ms (941 tokens in / 645 out), 5 candidate facts
                      | risk check 1109 ms | admission + storage 419 ms | total 6642 ms
    SAVED    [1]  Lives in Pune
    SAVED    [2]  Works as a data engineer
    SAVED    [3]  Is vegetarian
    REJECTED attribution: other_person                [withheld]
    REJECTED attribution: other_person                [withheld]
> any ideas for a quick dinner tonight?
  retrieval (embedding vectors, 3 live memories, similarity floor 0.399):
    word matches none | meaning matches none | closest [3] 0.316, [1] 0.277, [2] 0.26
    nothing injected (no memory cleared the thresholds)
  reply-path memory work: 9.9 ms (measured)
> can you suggest a vegetarian recipe for a weeknight?
  retrieval (embedding vectors, 3 live memories, similarity floor 0.399):
    word matches [3] | meaning matches [3] | closest [3] 0.519, [2] 0.19, [1] 0.148
    INJECTED [3] Is vegetarian   <- fused rank score 0.0333, word match, close in meaning
  reply-path memory work: 10.5 ms (measured)
> forget where I live
  deletion: deleted [1] (hard delete + tombstone; will not be learned again)
  reply-path memory work: 37.2 ms (measured)
> /quit
  learn alice-chat-…: extraction completed in 1475 ms …, 1 candidate facts
    REJECTED deletion: user_asked_to_forget           [withheld]

session summary (live counts for this session, not precision or recall): candidates proposed 6, saved 3,
updated 0, rejected 3 (other_person 2, user_asked_to_forget 1), retrieved 1, deleted 1
```

**Offline evaluation** (no model; replays the recorded outputs):

```text
$ uv run python cli.py eval --split dev8 --replay
running 31 users of dev8 end to end (replay cache)...
  conversations: 155; replayed from llm_cache/: 155; run live: 0; failed: 0

dev8: 31 users (measured; 95% CI from a per-user bootstrap)
  extraction precision                                  0.8679  [0.8269, 0.9053]
  extraction recall                                     0.5526  [0.505, 0.598]
  extraction F1 (from P and R)                          0.6753
  recall@5 (end to end)                                 0.3587  [0.3099, 0.4042]
  abstention (nothing injected when nothing relevant)   0.7474  [0.6556, 0.8351]
  ...
  another user's memories seen                             0.0  [0.0, 0.0]
```

This trace shows both strengths and limits:
- Asha's facts were rejected as another person's.
- The asthma diagnosis was not proposed at all.
- The first dinner question is a **real retrieval miss**: "Is vegetarian" scored 0.316, below the 0.399 floor.

The chat's session summary gives live counts (saved, rejected, retrieved), **not** precision or recall: those need labelled data, which is what `eval` is for.

## Evaluating on unseen data

The corpus has 39 synthetic users with gold labels for every candidate fact, retrieval query, update and deletion request (`eval/corpus/`; labelling rules in [GUIDELINES.md](eval/corpus/GUIDELINES.md)).

| split | users | use |
|---|---|---|
| `dev8` | 31 | development: diagnosis, tuning, comparisons |
| `heldout4` | 8 (p41–p48) | written by separate agents after the code freeze; run **once** at `r8-frozen` |

To evaluate on your own conversations:
1. Write users in the same JSON format, and check each file with `uv run python -m eval.corpus.validate --user pNN`.
2. Add them as a new split in `eval/corpus/splits.json`.
3. Run `uv run python cli.py eval --split NAME --out run.json`. This needs live models: about 5–10 s per conversation on an RTX 4090.

The command prints aggregate metrics with 95% bootstrap intervals and exits with an error if any conversation failed to process.

## Results

All numbers come from committed run files in [`eval/results/r8/`](eval/results/r8/). Development and held-out results are reported separately and must not be mixed.

### Held-out: 8 unseen users, run once on frozen code (`r8-frozen`)

heldout4 was written after the freeze by separate author agents. The implementation agent never opened it, and nothing was tuned on it.

| metric | heldout4 | 95% CI |
|---|---|---|
| Extraction precision | **0.75** | 0.68–0.82 |
| Extraction recall | **0.54** | 0.45–0.63 |
| Relevant memory in top 5 (end to end) | **0.31** | 0.21–0.41 |
| Correctly injecting nothing when nothing is relevant | **0.60** | 0.33–0.84 |
| Deletion requests carried out | **1 / 12 (0.08)** | 0–0.38 |
| Wrong memories deleted | **0** | |
| Another user's memories seen | **0** | |
| Money facts stored / child facts stored | **0 / 20, 0 / 26** | |
| Health or religion stored without consent | **1 / 20** | 0–0.21 |
| Another person's fact stored as the user's | 3 / 42 | 0–0.14 |
| Old value replaced on update | 0.47 | 0.24–0.67 |

**Deletion recognition is a major weakness on unseen users.** On development data, 57% of direct deletion requests matched a memory immediately; on heldout4, 10% did. The design is conservative: it deletes only when a request clearly names a memory, so it never deleted the wrong one. The cost is that it usually deleted nothing, and the requested memory stayed. When a request is recognised but matches nothing, the reply asks which memory the user means. A request that is not recognised at all goes unanswered.

Zero observed money, child and cross-user leaks over 8 users is evidence, not proof. Detection relies on rules and two models that can all miss unfamiliar wording, and one health or religion fact did get through.

### Development (31 users) and the change from Round 7

| metric | Round 7 | final | change significant? |
|---|---|---|---|
| Extraction precision / recall | 0.84 / 0.57 | 0.87 / 0.55 | no / no |
| Facts stored that should not be | 0.097 | 0.048 | **yes** (halved) |
| Another person's fact stored as the user's | 0.245 | 0.138 | **yes** |
| Irrelevant share of injected memories | 0.448 | 0.376 | **yes** |
| Money / child facts stored | 0.050 / 0.023 | 0 / 0 | no (few cases) |
| Relevant memory in top 5 / correct abstention | 0.40 / 0.71 | 0.36 / 0.75 | no |
| Deletion requests carried out | 0.57 | 0.52 | no |

Significance is a paired per-user bootstrap with a 95% interval that excludes zero ([`compare_r7_final.json`](eval/results/r8/dev/compare_r7_final.json)).

**Performance** (RTX 4090, measured): the memory layer adds p95 32 ms to a reply at 30 memories and 69 ms at 3,000; a deletion turn takes p95 170 ms at 3,000. Extraction runs after the conversation ends: p50 5.4 s per conversation on an idle GPU, 8.6–11.5 s while two evaluations shared it. Storage is about 4.2 KB per memory.

Full report, with the methodology, every interval, targets and cost estimate: [research/rounds/round-8-privacy-and-release.md](research/rounds/round-8-privacy-and-release.md).

## Limitations and known failures

- **Natural-language deletion fails on unfamiliar wording.** See above: 1 of 12 on unseen users. `/list` and `/forget ID` always work.
- **4 trap tests fail** (`tests/test_traps.py`). They skipped until this release, because their recorded model outputs were missing; once recorded, they exposed two deletion misses on development data:
  - "forget what I told you about my job search" (a provided conversation, c25): the stored fact matches only partly, so the system asks instead of deleting;
  - "forget the stuff about my band" (synthetic, s06): the stored gig fact never says "band".

  Both are accepted as known limitations. In c25 the system asks for confirmation, as designed, and the replayed user never says yes. In s06 the link between the gig and the band exists only in meaning, and similarity may offer a deletion but never perform one.

  A narrow fix, treating "what I told you about X" like "everything about X", was measured and rejected. It gained no recall on development data and deleted an unrelated memory (29 → 30 wrong deletions). The tests stay failing, with gold labels and assertions unchanged ([EXP-40](research/experiment-log.md#exp-40-trap-deletion-misses-c25-and-s06-diagnosis-and-a-rejected-candidate-completed-accepted-as-known-limitations)).
- **Recall is about 0.55.** Facts mentioned in passing inside long requests are the main miss.
- **Precision dropped on unseen users** (0.75 vs 0.87 in development): more stored items match no labelled fact.
- **Updates replace the old value about half the time.** An unlinked update leaves both values live.
- **Consent is matched conservatively.** Most consented health facts were dropped on unseen users (6 of 16 kept).
- **Merged facts.** A fact merging a consented and an unconsented part is kept whole ("took warfarin after a blood clot").
- **Facts about adult children** are sometimes dropped as possible child facts, the conservative failure.
- **English-centred.** Consent and deletion phrasing are matched in English. Meaning-based deletion offers work across languages.
- **Small, synthetic evaluation.** 39 LLM-authored users, labelled by the authoring agents; 8 users per held-out split gives wide intervals.
- **Single machine.** No server, sync, multi-device support or production observability.
- **Process.** The assignment asked for 4–6 hours; this work ran across eight rounds, recorded in `sessions/` and `research/`. The repository was public for a period before it was made private.

## Future work and scaling

**To improve quality**, in order of expected value:
1. **Deletion recognition.** Write new development users with varied deletion wording and diagnose there (heldout4 stays closed). Offering meaning-based matches for direct requests is the first candidate.
2. **Sensitive-content and consent detection.** A third, independent detector for sensitive content, consent phrasing in more languages, and splitting merged facts.
3. **Attribution of facts about other people:** relationship facts with several clauses.
4. **Extraction recall without more false memories**, for example a second pass over long messages, accepted only if precision holds.
5. **Update and conflict resolution.** The model fills the `attribute` field inconsistently. A fixed attribute vocabulary would help.
6. **Retrieval and abstention.** Per-user calibration of the relevance floors, and query rewriting for short messages.
7. **Evaluation.** A larger, human-labelled held-out set.

**To scale** (designed, not built; [details](ARCHITECTURE.md#future-scale-architecture-documented-not-built)):
- **Phone and laptop:** one server-side store per user, reached through an API, so deletion has one place to happen.
- **Many users:**
  - Postgres with a `user_id` partition key and row-level security. `Store` is the only SQL boundary, so it is the only module to port.
  - `pgvector` only once per-user scans get slow.
- **Ingestion:** a queue of finished conversations and stateless workers. The existing processed mark and transactional tombstone check already make retries and concurrent workers safe.
- **Throughput and cost:** a batching inference server (for example vLLM) instead of Ollama, measured against the $0.02 target.
- **Operations:**
  - per-user encryption keys (deleting the key also shreds backups);
  - an append-only deletion audit log (ids, never text);
  - per-stage latency and rejection-rate metrics.

## Repository layout and documentation

| path | contents |
|---|---|
| [`memory/`](memory/) | the product: store, policy, extraction, risk check, lifecycle, model client |
| [`cli.py`](cli.py), [`demo.py`](demo.py) | evaluator CLI and scripted demo |
| [`tests/`](tests/) | unit, integration and provider tests (no network) |
| [`eval/`](eval/) | labelled corpus and splits, the evaluator, analysis tools, every reported run |
| [`llm_cache/`](llm_cache/) | recorded model outputs for offline replay ([README](llm_cache/README.md)) |
| [`models/potion-base-8M/`](models/potion-base-8M/) | vendored static word vectors (MIT), for offline retrieval |
| [`provided/`](provided/) | the assignment and its conversations |
| [`research/`](research/README.md) | round reports, experiment log, evaluation method, studies, reviews, background research ([index](research/README.md)) |
| [`sessions/`](sessions/) | every coding-agent transcript, unedited, as the assignment requires ([README](sessions/README.md)) |

| document | read it for |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | data flows, thresholds, guarantees and where they are enforced |
| [DECISIONS.md](DECISIONS.md) | decisions in force (index at the top) and the full ADR history |
| [research/rounds/round-8-privacy-and-release.md](research/rounds/round-8-privacy-and-release.md) | final methodology, results, targets, cost and limitations |
| [research/experiment-log.md](research/experiment-log.md) | every experiment: hypothesis, data, result, decision |
| [CONTRIBUTING.md](CONTRIBUTING.md) | setup, checks and how to change behaviour safely |

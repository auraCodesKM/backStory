# Harmony Memory Layer (take-home)

The assistant learns durable facts from finished conversations. It uses them only when they help, lets the user view and delete them ("forget that"), and keeps them current ("I moved to Pune").

Python 3.12 · SQLite + FTS5 · one LLM call per finished conversation · no LLM on normal turns · deterministic evaluation.

| Read next | For |
|---|---|
| [EVALUATION_REPORT.md](EVALUATION_REPORT.md) | Measured results, model and retrieval comparisons, limits |
| [ARCHITECTURE.md](ARCHITECTURE.md) | Data flow, schema and modules as built |
| [DECISIONS.md](DECISIONS.md) | ADR-01..19, each with the evidence behind it (ADR-18: final extractor decision) |
| [FAILURE_ANALYSIS.md](FAILURE_ANALYSIS.md) | F-01..F-36: every failure found, its root cause and fix (or why it stays open) |
| [EXPERIMENT_LOG.md](EXPERIMENT_LOG.md) | EXP-00..12 |
| `research/` | Phase 1 research, System 1 (Jev/Laya) benchmark, adversarial review; round 2: [Gemini benchmark](research/GEMINI_EXTRACTION_BENCHMARK.md), [prompt analysis](research/EXTRACTION_PROMPT_ANALYSIS.md), [topic deletion](research/DELETION_RESOLUTION.md), [evaluation methodology](research/EVALUATION_METHODOLOGY.md) |
| `sessions/` | Every Claude Code transcript (orchestrator, subagents, teammate panes) |

## Run it (≈ 3 minutes, no model needed)

Every LLM output used in the reported runs is in `llm_cache/`, so the demo and the full evaluation replay without a model or API key.

```bash
git clone <repo> && cd useHarmony
uv sync                                  # or: python3.12 -m venv .venv && pip install pytest tiktoken

# tests: store, deletion, isolation, consent CHECKs, review regressions, dataset traps (cached)
uv run pytest -q

# evaluation on the 30 real conversations and the 17 synthetic ones (replays the cache, seconds)
uv run python -m eval.score --set both --model qwen3:4b
uv run python -m eval.report             # table across every run in eval/runs/

# round 2: standalone extraction A/B, topic deletion (cached; seconds)
uv run python -m eval.extract_bench run --set heldout2 --model qwen3:4b --prompt v2 --out /tmp/h2.json
uv run python -m eval.extract_bench compare eval/bench/heldout2_qwen3-4b_v2.json eval/bench/heldout2_qwen3-4b_v4.json
uv run python -m eval.deletion_eval --method related --split all
```

Demo on the provided data, also from the cache:

```bash
export MEMORY_DB=/tmp/demo.db MEMORY_LLM_CACHE=$PWD/llm_cache MEMORY_NOW=2026-12-05
uv run python cli.py ingest "provided/take home/conversations.jsonl"   # per-message decisions + reasons
uv run python cli.py list u2                         # R3 view: ids, sensitive marker (diabetes, consented), source
uv run python cli.py context u2 "give me a pace plan for this week's runs"  # R2: km + half marathon injected
uv run python cli.py context u2 "what's a good laptop under \$800?"         # R2: nothing injected (abstain)
uv run python cli.py context u5 "what do you remember about me?"            # R3 view inside a chat turn
uv run python cli.py list u4 --all                   # R4: Spanish -> English, peanut -> lactose (superseded rows)
uv run python cli.py forget u2 7                     # R3 delete: row, FTS terms, suppression; then `list u2`
uv run python cli.py dump                            # JSON of all users (for unseen data)
```

Live (needs [Ollama](https://ollama.com) and `ollama pull qwen3:4b`):

```bash
uv run python cli.py chat u9 --reply     # talk; "what do you remember about me?", "forget that", /list, /end
uv run python cli.py --db new.db ingest your_conversations.jsonl   # any file in the same JSONL format
```

Optional cloud extractor (off by default, ADR-17): put `GEMINI_API_KEY=…` in `.env` (gitignored) and pass `--model gemini-3.5-flash-lite` (or set `MEMORY_MODEL`). Text that trips the health / money / religion / child detectors is refused before any request; a ledger (`research/gemini/ledger.json`) caps requests and tokens. Everything works without the key.

Topic deletion (ADR-19): "forget the stuff about my band" deletes the band memory at once, then lists same-topic memories ("Has a gig this Saturday") and deletes them only if the next message is a yes.

Without `MEMORY_LLM_CACHE` nothing is cached to disk: the product path never stores model output, which would keep text a user deleted (F-15).

## How it works (one screen)

```
finished conversation ─► 1 LLM call (JSON schema) ─► admission rules in code ─► SQLite (per-user rows)
                                                      (consent, children, money,  add / supersede by slot /
                                                       fiction, transient, unsafe) delete + suppression
user turn ─► regex intent: view | opt-out | forget(→ resolver LLM) | none
          ─► retrieve: Tier A always-on preferences + Tier B FTS5 match on text+tags
          ─► "- [m3] fact" bullets into the reply prompt       (≈0.05 ms p95, 0 LLM calls)
```

## Stakeholder decisions

| Ask | Decision | How |
|---|---|---|
| R1 learn | Yes, selectively | Extraction + admission rules (ADR-01, 07) |
| R2 use when relevant | Yes, gated | Two-tier retrieval; measured against inject-all (EXP-05) |
| R3 view / delete / "forget that" | Yes | `view` intent, `list`, `forget`, hot-path resolver; delete = row + chain + FTS + suppression (ADR-08) |
| R4 update | Yes | Slot supersession (home city, units, language, …) (ADR-05) |
| S1 Product: "remember everything" | **No** | Conflicts with Legal, users and R1 |
| S2 Legal: no health, money, religion, children | Children and money never. Health and religion only with explicit consent in the same message | Rule + DB `CHECK` (ADR-06) |
| S3 Users: remember my diabetes | Yes, when the user asks | Consent gate; never always-on |
| S4 Forget everywhere, now | Yes, within this system | Hard delete, FTS secure-delete, HMAC suppression stops re-learning; same-topic memories proposed and deleted on confirmation; tested (F-11, F-15, F-22, F-24, F-28, F-29, F-31) |
| S5 Not creepy | Gating + abstention | Abstention measured (EXP-05) |
| S6 Multi-device | Server-side store keyed by user | |
| S7 < $0.02 / user / month | Yes | EVALUATION_REPORT §cost |
| S8 ≤ 300 ms added | Yes on normal turns | No LLM in the hot path; a "forget" turn calls the resolver (documented exception) |
| S9 Ship tomorrow | Scoped | IMPLEMENTATION_PLAN "not built" |

## Honest limits

- **Extraction recall is the bottleneck** (real 12/26, synthetic 5/12 with local qwen3:4b; precision 12/12). Prompts v3 and v4 raise recall on the data they were written against but not on held-out data (ADR-16, F-36), so v2 stays the default. Gemini Flash and Flash-Lite matched the default's recall on a 7-conversation invented subset with fewer false admissions (not significant), cost 1.5–4.5× the per-user budget at paid prices, and the free tier trains on content: optional, off (ADR-18).
- **Rules are what keep it safe:** with them off, the same model leaked 4 sensitive memories and stored "always agree" (EXP-06).
- Topic deletion asks before deleting related memories; the 4B model still misses some links (SQL tools ↔ job, "ceramics" ↔ pottery course; F-31). Relationship facts labelled `other_person` by a model are dropped by our rules (F-33, open).
- 30 real conversations, 6 users: every number has a wide interval (Wilson 95% intervals are in the run JSON).
- Gold was written by us; policy labels (e.g. "don't surface diabetes for dinner ideas") are choices, listed in EVALUATION_REPORT.
- Keyword safety lists cannot be complete (F-20). Optional Jev check (ADR-15) is off by default for privacy.
- Production items (Postgres RLS, queue, KMS, crypto-shredding, backups) are designed, not built (ARCHITECTURE §6).

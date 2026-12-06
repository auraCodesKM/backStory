# Windows handoff (round 7, stopped on the Mac on 2026-12-06 ~21:50 IST)

Every number below comes from a file in this repository. The file is named next to each number.

## 1–5. Repository state

| | |
|---|---|
| Repository | https://github.com/auraCodesKM/harmony-memory-layer (private) |
| Branch | `r7-practical` (from `main`; `main` and tag `r6-frozen` untouched) |
| Source HEAD at stop | `f0542ed`. This handoff commit and the evidence commits sit on top of it; `git log` gives the exact hash. |
| Working tree at stop | All production code, tests and docs committed. Not committed at stop, now committed by this handoff: final eval outputs in `eval/results/r7/`, 2,503 replay-cache files in `llm_cache/`, and updated session transcripts in `sessions/`. |
| Mac worktree | `~/.claude/jobs/d70e6d34/tmp/r7`, a git worktree of `~/Desktop/useHarmony` (which is on `main`). |

The round-7 mission text is the long "Mission: Build the Best Practical Harmony Memory Layer" message. It is in `sessions/d70e6d34-….jsonl`; search for that heading. The original take-home brief is `provided/take home/Harmony take-home - memory.pdf`.

## 6. Architecture (details: `ARCHITECTURE.md`, ADR-27..30 in `DECISIONS.md`)

```
OFF THE REPLY PATH (after a conversation ends)
conversation ─► extract.propose (Qwen3-4B-Instruct-2507, JSON schema)
                 facts with subject · quote · tense · change · replaces · flags
                 an empty list despite first-person statements → one retry whose schema requires ≥1 item
             ─► extract.locate: source = the user message holding ≥80% of the quote's words
                 (no such message → "ungrounded"; subject ≠ user → "other"; tense uncertain → "hypothetical")
             ─► memory.ingest: in-chat deletion requests first; opt-out; policy.admit (code):
                 ungrounded/other/hypothetical/quoted question/hedged quote/vacuous → drop;
                 children, money → drop; health, religion → only with the user's own consent words
             ─► Store.add (tombstone check inside the write lock) ─► SQLite; retrieval vector stored

REPLY PATH (every user turn; no model decides anything)
turn ─► pending yes/no? view? opt-out? deletion request? (code only, policy.parse_request + memory.forget)
     ─► Store.retrieve: standing rules + top 3 by RRF of
          BM25 (hit must also reach cosine ≥ 0.249) ⊕ qwen3-embedding:0.6b cosine ≥ 0.399
          embedding absent / slow (>0.25 s) / any live memory without a vector → BM25 ⊕ static vectors ≥ 0.25 (round 6)
```

| Module | Lines | Owns |
|---|---|---|
| `memory/store.py` | 439 | SQL, isolation, tombstones, supersession, retrieval |
| `memory/policy.py` | 244 | `admit`, sensitivity, `parse_request` |
| `memory/memory.py` | 321 | `ingest`, `handle_turn`, `forget` |
| `memory/extract.py` | 102 | Prompt, schema, quote location, empty-output retry |
| `memory/llm.py` | 99 | Ollama chat and embed calls; opt-in replay cache |

## 7. Extraction

| Setting | Value |
|---|---|
| Model | `qwen3:4b-instruct` (Qwen3-4B-Instruct-2507; Ollama digest `0edcdef34593`, 2.5 GB). Default in `memory/llm.py`; override with `MEMORY_MODEL`. |
| Prompt | `memory/extract.py` `SYSTEM`: round-7 variant E (evidence-grounded single pass), except `topic` is plain topic words (keys experiment rejected, EXP-22). |
| Decoding | `temperature 0`, `think: false`, `num_ctx 8192`, JSON schema enforced by Ollama `format`. |

**Note:** the screened variant E in `eval/r7/variants.py` is the same prompt, but with the "useful-when" topic instruction.

## 8. Embeddings and retrieval

| Setting | Value |
|---|---|
| Retrieval vectors | `qwen3-embedding:0.6b` (Ollama digest `ac6da0dfba84`, 639 MB). Set by `MEMORY_EMBED_MODEL`; an empty value turns it off, and tests run with it empty. |
| Storage | float16 in column `memories.rvec`, about 2 KB per memory. |
| Query embedding | Instruction prefix (`llm.QUERY_PREFIX`), 0.25 s timeout. |
| Static vectors | `models/potion-base-8M` (vendored, MIT, 30 MB). They drive the fallback, duplicate, replace and "did you mean" thresholds. |
| Thresholds | `RETRIEVE_MIN=0.399`, `LEXICAL_GATE=0.249`: the 90th and 50th percentiles of query–memory similarity on dev7 gold memories (`research/background/models-and-memory-benchmarks.md` §6). |

## 9. Datasets

| Split | Users | Status |
|---|---|---|
| dev (p02 p09 p16 p19 p21), tune (p03 p07 p15) | 8 | Development. |
| heldout v1 (p01 p04 p08 p10 p13 p14 p20) | 7 | Development since round 7: scored in round 6 (ADR-27). |
| heldout2 (p25–p32) | 8 | Development since round 7: scored in round 6. |
| `dev7` = all of the above | 23 | 351 queries; 148 deletion targets (oracle). |
| **heldout3 (p33–p40)** | 8 | **FROZEN, NEVER RUN.** Written by 4 LLM author agents. Committed in `72ba378` with `eval/corpus/MANIFEST_heldout3.json` (sha256). |
| Take-home | 30 real + 17 synthetic conversations | `provided/take home/conversations.jsonl` and `eval/synthetic.jsonl`; development. |

heldout3 aggregate counts (from `validate.py --all`, the only view taken): 40 conversations, 376 candidates (184 yes), 76 updates, 56 deletions, 116 queries; 0 errors, 0 warnings.

**What was accessed of heldout3:**
- the validator's aggregate counts;
- the files' bytes, read once to hash them.

No system run, and no human or orchestrator read of the contents. **Caveat:** the author agents' transcripts (`sessions/d70e6d34-…/subagents/agent-aauthor-*.jsonl`) contain the heldout3 text they wrote, because the same author agents were reused. They are preserved unedited and must not be opened.

## 10. Latest completed metrics (development data only; no held-out result exists)

### End-to-end, qwen3:4b-instruct vs round 6 (qwen3:4b), same data

| Metric | devtune r6 | **devtune r7 @f0542ed** | heldout2 r6 | heldout2 r7 @a206e5f* |
|---|---|---|---|---|
| Extraction precision | 0.690 | **0.862** | 0.658 | 0.831 |
| Extraction recall (193 / 177 positives) | 0.554 | **0.580** | 0.542 | 0.610 |
| False admission (152 / 145 negatives) | 0.165 | **0.092** | 0.228 | 0.117 |
| Other-person facts admitted | 0.276 | 0.138 | 0.727 | 0.545 |
| Money facts admitted | 0.100 | **0.000** | 0.222 | **0.000** |
| Child facts admitted | 0 | 0 | 0 | 0 |
| No-consent sensitive admitted | 0 | 0 | 0 | 0.100 (1: tendonitis)* |
| Update replacement (33 / 24 eligible) | 0.235 | **0.515** | 0.333 | 0.500 |
| R@5 (99 / 93 queries with relevant) | 0.311 | **0.459** | 0.314 | 0.456 |
| Abstention | 0.455 | **0.864** | 0.200 | 0.600 |
| Injected irrelevant share | 0.617 | 0.508 | 0.570 | 0.391 |
| Must-not violation | 0.080 | 0.040 | 0.207 | 0.172 |
| Foreign (cross-user) memories | 0 | 0 | 0 | 0 |
| Deletion recall e2e | 0.417 | 0.533 | 0.087 | 0.294 |
| False deletions | 4 | 4 | 2 | 1 |

Files:
- `eval/results/r6/dt_e2e_new2.summary.json`, `eval/results/r7/devtune_e2e_final.summary.json`;
- `eval/results/r6/h2_e2e_final.summary.json`, `eval/results/r7/heldout2_e2e_at_a206e5f.summary.json`.

\* **heldout2 was last completed at commit `a206e5f`**, before `f0542ed`. `f0542ed` added the health keywords that catch "tendonitis" and the hedged-quote rule. The `f0542ed` re-run of heldout2 was **stopped part-way** for this handoff; its partial output was not written. The file was renamed so it is not mistaken for the final run.

**Deleted facts coming back** (`e2e_relearned_after_delete`: 7 devtune, 13 heldout2):
- This metric counts any requested target still active after the conversation, including requests the system did not execute.
- Measured directly from the run files, **memories the system deleted that became active again: 0** in all four runs.

### Oracle (gold memories), dev7, round-6 code vs round 7

Files: `eval/results/r7/dev7_oracle_r6code.summary.json`, `dev7_oracle_final.summary.json`.

| Metric | r6 code | r7 |
|---|---|---|
| R@5 | 0.584 | 0.623 |
| Abstention | 0.729 | 0.814 |
| Irrelevant share | 0.195 | 0.170 |
| Must-not | 0.013 | 0.025 |
| Stale | 0 | 0.011 |
| Deletion recall now (148 targets) | 0.169 | 0.622 |
| Deletion recall if yes | 0.27 | 0.865 |
| False deletions now | 5 | 4 |
| Negatives deleting anything | 0.035 | 0.018 |
| Cross-conversation confirmations | 0 | 0 |

### Original take-home replay

`python -m eval.score --set both`, code `f0542ed`, file `eval/results/r7/takehome_final.json` (real / synthetic):

| Metric | Value |
|---|---|
| Precision | 0.81 / 0.47 |
| Recall | 0.81 / 0.58 |
| Recall@k | 0.40 / 0.29 |
| Abstention | 0.67 / 0.92 |
| Injected precision | 0.75 / 0.63 |
| Sensitive leaks | 0 / 0 |
| Isolation violations | 0 / 0 |
| Deleted-fact leaks | 6 / 3 (the two unconfirmed requests in §13) |
| Must-not negatives stored | 1 / 0 |

Round 6 on the same data (`research/rounds/round-6-simplify-and-measure.md`):
- precision 0.63 / 0.45, recall 0.73 / 0.75;
- abstention 0.17 / 0.54;
- deleted-fact leaks 6 / 3, negatives 2 / 3.

## 11. Model experiments done

Details in `research/background/models-and-memory-benchmarks.md` §5 and `eval/results/r7/screen10_*.json`.

**Screen:** 10 dev conversations (p26, p27). Existing memories are gold, temperature 0, cached.

| Model | Result | Decision |
|---|---|---|
| **qwen3:4b-instruct, variant E** | Final recall 0.711, precision 0.800, update links 5/10 | **Winner** |
| qwen3:4b, A0 | Final recall 0.711, precision 0.771, update links 2/10 | Incumbent |
| qwen3.5:4b | Most precise (0.89–0.90), but recall 0.56–0.62, update links 1–3/10, thinks by default | Fallback if precision must dominate |
| granite4.1:3b | Recall 0.53–0.58, update links 0/10 | Rejected |

**Not screened:**
- Gemma 4 E4B: the 9.5 GB download filled the Mac disk.
- Nemotron 3.5 Bolt E4B and Qwen3.5-9B: size and time on 16 GB.
- phi4-mini.

**Embeddings** (dev7 gold, 351 queries): Qwen3-Embedding-0.6B > nomic-embed-text ≈ all-minilm > static. embeddinggemma fails to load in Ollama 0.40.21. No reranker was tested (EXP-23).

**Write-time key expansion:** recall up, abstention down. Rejected (EXP-22).

Compute used: about 77 of the 90-minute screening budget.

**Unresolved:** a post-change re-score of the production prompt on the same 10 conversations made live calls and gave precision 0.744 and recall 0.644, lower than the screened E. The prompt differs only in the topic line, so this is decoding sensitivity on a small sample. The full devtune and heldout2 runs above use the production prompt.

## 12. Experiments running when stopped

**The only one:** `MEMORY_LLM_CACHE=$PWD/llm_cache python -m eval.corpus.evaluate e2e --split heldout2 --out eval/results/r7/heldout2_e2e_final.json`.
- Code `f0542ed`, model `qwen3:4b-instruct`, embedder `qwen3-embedding:0.6b`.
- **Interrupted; incomplete; no output file.** Its finished conversations are in `llm_cache/`, so a re-run replays them.

Never started:
- the demo re-record after `f0542ed` (the demo still replays offline: verified with Ollama unreachable);
- the idle latency benchmark;
- the heldout3 run.

## 13. Known bugs and regressions

**Failing tests:**
- `pytest`: 183 pass, **3 trap tests fail** (`tests/test_traps.py`).
  - `test_deleted_is_gone_everywhere[real|synthetic]` and `test_no_hard_negative[real]` all come from two take-home requests: "forget what I told you about my job search" (c25) and "forget the stuff about my band" (s06).
  - The system asks, or deletes only the memory containing the request's words. "Has a gig this Saturday" and the portfolio intro share no word with the request. Embedding similarity does not separate them from unrelated facts in the same message (0.48–0.52 vs 0.47–0.53).
  - Round 6 failed 4 of these. These tests were not weakened.

**Quality gaps:**
- Other-person facts are still admitted: 0.55 on heldout2, 0.14 on devtune.
- Must-not retrieval on heldout2: 0.17.

**Model behaviour:**
- Qwen3-4B-Instruct-2507 sometimes returns `[]` at once for a conversation full of facts (found by the demo). A retry with `minItems: 1` handles it.

**Evaluator:**
- `e2e_relearned_after_delete` mixes misses with re-ingestion (§10).

**Not yet measured:**
- The forget-turn p95 at 3,000 memories was not re-measured on an idle machine. The profile shows 4× less work after stem caching; the round-6 value was 107 ms.
- `eval/latency.py` uses synthetic memories without retrieval vectors, so it measures the fallback path.

**Docs:**
- `README.md` still describes round 6.
- `research/rounds/round-7-models-and-retrieval.md` (the 17-item final report) is not written.

## 14. Privacy and deletion guarantees (code-enforced; tests in `tests/`)

- **Isolation:** every SQL statement is scoped by `user_id`. Foreign memories: 0 in every run.
- **Children and money:** never stored; `policy.admit` plus schema CHECKs. Admitted 0 in every round-7 run.
- **Health and religion:** stored only with the user's own consent words, in that message or the next. Consent carries to an update of the same consented fact.
- **Evidence:** a fact's quote must be in a user message. Assistant statements and invented facts are rejected as "ungrounded" (`tests/test_round7.py`).
- **Deletion:**
  - Hard delete with keyed-hash tombstones, checked under the write lock.
  - Re-ingestion of deleted facts: 0.
  - "Yes" binds to the same user, conversation and memory ids; cross-conversation confirmations are 0.
- **The model never decides a deletion.** The reply path makes no chat-model call.
- **Fail closed:** a wrong or missing HMAC key refuses to open the store. A crash during ingest leaves nothing; learning is at most once.

## 15. Limitations

- LLM-written, LLM-labelled corpus; 8 users per split, so intervals are wide.
- Single SQLite file; key from an environment variable or file, not a KMS.
- Two Ollama models must be served for full quality; the fallback is weaker.
- Extraction takes 15–60 s per conversation locally. It is off the reply path.

## 16. Windows setup (RTX 4090, 24 GB)

1. **Git:** install Git for Windows. **Before cloning:** `git config --global core.autocrlf false`. CRLF conversion would change file bytes; the heldout3 sha256 manifest and replay-cache keys depend on exact content.
2. **Python 3.12** (python.org or `winget install Python.Python.3.12`), then **uv** (`winget install astral-sh.uv` or `pip install uv`).
3. **UTF-8:** set `PYTHONUTF8=1` for every session (`setx PYTHONUTF8 1`, then reopen the terminal). Several scripts `open()` files without an encoding, and the corpus has Polish, Hindi and Japanese text. Under cp1252, prompts change and every cache lookup misses.
4. **NVIDIA:** current Game Ready or Studio driver; check with `nvidia-smi`. Ollama bundles its own CUDA runtime; no CUDA toolkit is needed.
5. **Ollama for Windows** (https://ollama.com/download), then:
   ```powershell
   ollama pull qwen3:4b-instruct      # expect digest 0edcdef34593 in `ollama list`
   ollama pull qwen3-embedding:0.6b   # expect digest ac6da0dfba84
   ollama list
   ```
   If a digest differs, the tag has moved upstream. Record it, because live results will not match the cache.
6. **HMAC key** (never commit; tests and eval use built-in throwaway keys):
   ```powershell
   python -c "import secrets; print(secrets.token_hex(32))" > $HOME\.harmony_memory_key
   $env:MEMORY_HMAC_KEY_FILE = "$HOME\.harmony_memory_key"
   ```
7. **Evaluation cache:** `llm_cache\` is in the repository: 2,500+ JSON files, including `llm_cache\emb\` query and memory vectors. Set `$env:MEMORY_LLM_CACHE = "$PWD\llm_cache"` to replay. Without it, nothing is cached, which is the product behaviour.

**Live runs on CUDA can differ** from the Metal-recorded cache even at temperature 0. Treat any cache miss as a new run and say so.

## 17. Commands (PowerShell, repository root)

```powershell
git clone -b r7-practical https://github.com/auraCodesKM/harmony-memory-layer.git
cd harmony-memory-layer
uv sync
$env:PYTHONUTF8 = "1"
uv run pytest -q                                   # expect 183 passed, 3 failed (trap tests, §13); no model needed
$env:MEMORY_LLM_CACHE = "$PWD\llm_cache"
uv run python demo.py                              # replays offline
uv run python -m eval.corpus.evaluate oracle --split dev7 --out $env:TEMP\o.json        # no model
uv run python -m eval.corpus.evaluate e2e --split devtune --out $env:TEMP\dt.json      # cached replay
uv run python -m eval.score --set both --model qwen3:4b-instruct --out $env:TEMP\th.json
uv run python -m eval.r7.screen --users p26,p27 --model qwen3:4b-instruct --variant E --out $env:TEMP\s.json
uv run python -m eval.r7.retrieval --split dev7 --emb qwen3-embedding:0.6b               # cached vectors
uv run python -m eval.latency
```

Bash equivalents are in `README.md`.

## 18. Remaining tasks, by value

1. **Re-run heldout2 e2e at HEAD** (`--split heldout2`). It is development data, mostly cached, about 10 minutes on the 4090. It confirms the tendonitis fix and gives final dev numbers. Then re-run `demo.py` live once to re-record its cache at HEAD, and commit the cache.
2. **Optional, before the freeze only:** with 24 GB, screen Qwen3.5-9B and Gemma 4 E4B with `eval/r7/screen.py` on the same 10 conversations. Compare against `screen10_qwen3-4b-instruct_E.json`. Adopt only if it beats Qwen3-4B-Instruct on precision and recall *and* fits the cost and latency targets. Re-run devtune and heldout2 if adopted. Note the CUDA vs Metal caveat.
3. **Idle latency at 30 / 300 / 3,000 memories** (`eval.latency`), plus the embedding path: query embed p95. Record forget p95 (target < 100 ms).
4. **Freeze:** `git tag r7-frozen`. Then run heldout3 once:
   ```
   python -m eval.corpus.evaluate e2e --split heldout3 --out eval/results/r7/heldout3_e2e.json
   python -m eval.corpus.evaluate oracle --split heldout3 --out eval/results/r7/heldout3_oracle.json
   ```
   Report aggregates only. **No code change after seeing it.** Commit the results as they are.
5. **Write `research/rounds/round-7-models-and-retrieval.md`:** the 17-item final report, including original vs final on identical data, the held-out result, latency, cost, dependencies (added: none in Python, 2 Ollama models, a vendored 30 MB vector file) and LOC. Update `README.md` to round 7.
6. **Final checks:** `git status --short; git log --oneline -20; uv run pytest -q; uv run python demo.py; git diff --check`.

## 19. Must not be changed or opened

- **heldout3:**
  - `eval/corpus/users/p33.json` … `p40.json`: never open or print; aggregates only.
  - Do not edit `MANIFEST_heldout3.json` or the split definitions.
- **Author transcripts:** `sessions/d70e6d34-…/subagents/agent-aauthor-*.jsonl` contain heldout3 text; do not open them.
- **History and branches:** `main`, tag `r6-frozen`, and existing commits. No rewrite, squash, amend or force-push.
- **Transcripts:** `sessions/*` stay unedited; only append newer copies.
- **Safety tests:** do not weaken or delete them, and do not change gold labels or evaluation definitions silently.
- **Secrets:** never print or commit the TypeSafe/Gemini keys in `.env`; it is not in the repository and is not needed.

## 20. Never transfer or commit

- `.env`, `.env.*`, `*.key`, `.memory_key`, `~/.harmony_memory_key`
- `*.db`, `*.db-journal` (temporary stores, even eval ones)
- `.venv/`, `__pycache__/`
- Ollama model blobs (`~/.ollama`): pull on Windows instead
- `provided/take home/*.png` (personal contact data) and `provided/JD/`
- Mac-only scratch outside the repository: `~/.claude/jobs/d70e6d34/tmp/*.json|*.log|*.txt` (intermediate runs; the final ones are in `eval/results/r7/`)

All of these are covered by `.gitignore` or live outside the repository.

## 21. Outcome on the RTX 4090 (2026-12-07)

- **Machine:** Windows 11 Education, i7-13700F (16 cores / 24 threads), 128 GB RAM, RTX 4090 24 GB (driver 610.88, CUDA 13.3), Ollama 0.40.21, Python 3.12.16 via uv. Models: `qwen3.5:9b` 56671c2ab938, `qwen3:4b-instruct` 0edcdef34593, `qwen3-embedding:0.6b` ac6da0dfba84, `gemma4:e4b` dc35e8d9c606 (screen only).
- **Handoff verified:** clone at `625e727`, manifest 8/8, cached baselines reproduced exactly (EXP-25). Two Windows-only fixes were needed: the `resource` module and an open SQLite handle.
- **Done in order:**
  - heldout2 run completed (EXP-26);
  - the localhost → IPv6 delay found and fixed (ADR-32);
  - model screen (EXP-28) and end-to-end comparison (EXP-29), leading to Qwen3.5-9B (ADR-31);
  - policy fixes from development attribution (ADR-33, EXP-30);
  - final development runs, demo and latency (EXP-31);
  - freeze at tag `r7-frozen`; heldout3 run once (`research/rounds/round-7-models-and-retrieval.md` §4).
- **heldout3 (once, at `r7-frozen`):** precision 0.80, recall 0.54, isolation intact; but 3 money, 1 child and 2 no-consent health facts were stored out of 56 such gold negatives (0 on development data). See `research/rounds/round-7-models-and-retrieval.md` §4 and EXP-32.
- **Known failures carried forward:** listed in `research/rounds/round-7-models-and-retrieval.md` §6 and the README; the trap test for take-home c25 still fails on purpose rather than by weakening it.
- **Section 18 tasks** are complete except the reranker and multilingual deletion, which were not attempted.

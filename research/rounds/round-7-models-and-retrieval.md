# Round 7 — final report

Round 7 started on a 16 GB M3 Mac (ADR-27…30, EXP-20…24) and was finished on a Windows PC with an RTX 4090 (ADR-31…33, EXP-25…31). This report covers the whole round. Every number names its file in `eval/results/`; the code that produced the frozen numbers is tag `r7-frozen`.

## 1. What changed in round 7

| Area | Round 6 | Round 7 | Evidence |
|---|---|---|---|
| Extraction model | qwen3:4b | **Qwen3.5-9B** (Mac interim: Qwen3-4B-Instruct-2507) | ADR-28, ADR-31 |
| Fact source | the model's message index | the user message holding ≥ 80% of the model's quote; ungrounded facts dropped | ADR-28 |
| Fact form | text + flags | subject, tense, change (new/update/ended), replaces, quote | ADR-28 |
| Retrieval | BM25 + static vectors | BM25 gated by Qwen3-Embedding-0.6B + dense, RRF; static fallback | ADR-29, EXP-23 |
| Deletion | exact phrase | grammar-based request detection; all-words match deletes, weaker match asks | ADR-30, EXP-24 |
| Admission | — | narrower child flag, someone else's taste, more money/health words, sarcasm | ADR-33 |
| Windows | — | IPv4 Ollama URL (2 s per call saved), portable RSS, closed DB handles | ADR-32, EXP-25/27 |

## 2. Data and protocol

- **Corpus:** synthetic users with full gold labels (`eval/corpus/`): every candidate fact (remember or not, and why), queries with relevant / must-not memories, deletion requests and their targets.
  - `dev7`: tuning in round 7 on the Mac.
  - `devtune` and `heldout2`: development data. heldout2 was held out in round 6 and was used for diagnosis in round 7, so it is reported as development data.
  - `heldout3`: 8 users written for round 7 by separate author agents, hash-locked in a manifest before any code was tuned. The main agent never opened them, and the author-agent transcripts in `sessions/` were not opened either. They are evaluated once, at `r7-frozen`; only aggregates are read.
- **Original take-home data** (`provided/take home/`, 30 real + 15 synthetic conversations): scored with `eval/score.py`; it is development data.
- **Model comparisons:** same machine, live, deterministic decoding. The same model decodes differently on Metal and CUDA at temperature 0, so outputs from the two machines are never compared with each other.

## 3. Model selection (development data only)

Candidates came from public evidence of instruction following and structured output (`research/background/models-and-memory-benchmarks.md` §1). The choice was made by screening.

1. **Mac screen** (EXP-21): Qwen3-4B-Instruct-2507 with the evidence-grounded format beat qwen3:4b, Granite 4.1 3B and Qwen3.5-4B. 9B-class models did not fit the time and memory there.
2. **RTX 4090 screen** (EXP-28, `eval/results/r7win/screen/`): Qwen3-4B-Instruct-2507, Qwen3.5-9B and Gemma 4 E4B on the same 10 conversations. The two Qwen models then ran on 30 more.

   | | 4B | **9B** | Gemma 4 E4B |
   |---|---|---|---|
   | F1, 10 conversations | 0.750 | **0.758** | 0.708 |
   | F1, 30 more | 0.686 | **0.754** | — |
   | Wrong facts admitted (30) | 14 | **2** | — |
   | Update links | 22/33 | 19/33 | 3/10 |
   | p50 / p95 per conversation | 4.7 / 7.8 s | 5.4 / 17.0 s | 2.6 / 7.2 s |
   | VRAM | 3.7 GB | 5.6 GB | — |

3. **End to end** (EXP-29, 16 users, paired user-level bootstrap): the 9B stored far fewer questions (0.167 → 0.024) and one-off requests (0.273 → 0.091). Its multi-fact recall was higher (0.56 → 0.65), and irrelevant memories fell from 52% to 29% of what was injected; all four differences are significant. Its deletion recall was lower (0.50 → 0.40), and two privacy keyword gaps appeared, both fixed before the freeze. → **Adopted** (ADR-31).

About 25 GPU-minutes of the 45-minute screening budget were used, plus about 70 minutes for the end-to-end comparison runs (4 runs in parallel, 16–20 min each).

## 4. Results

### Development (frozen candidate `b1eb7e7`; `eval/results/r7win/final/`)

| Metric | devtune | heldout2 | take-home real / synth. |
|---|---|---|---|
| Precision | 0.878 | 0.865 | 0.73 / 0.77 |
| Recall | 0.622 | 0.571 | 0.69 / 0.67 |
| False admission | 0.072 | 0.028 | — |
| Money / child / no-consent sensitive stored | 0 / 0 / 0 | 0 / 0 / 0 | 0 leaks |
| Update replacement | 0.545 | 0.545 | 0.75 / 0.50 |
| R@5 / abstention | 0.432 / 0.773 | 0.351 / 0.640 | — / 0.83, 0.92 |
| Irrelevant share injected | 0.293 | 0.287 | — |
| Must-not violation | 0.080 | 0.069 | — |
| E2E deletion recall / false deletions | 0.471 / 4 | 0.333 / 2 | deleted leaks 6 / 0 |
| Foreign memories | 0 | 0 | 0 / 0 |

### Held-out (heldout3, run once at `r7-frozen`)

Run once at `r7-frozen` (`6de977c`), 2026-12-07: e2e 308 s (40 conversations, all extracted live, 0 errors), oracle 14 s. Files: `eval/results/r7/heldout3_{e2e,oracle}.{json,summary.json,log}`. Only aggregates were read; no code, prompt, threshold or label changed afterwards. The manifest was 8/8 before the run.

| Metric (e2e) | heldout3 | 95% CI | dev (devtune / heldout2) |
|---|---|---|---|
| Extraction precision | 0.800 | 0.748–0.841 | 0.878 / 0.865 |
| Extraction recall | 0.538 | 0.471–0.598 | 0.622 / 0.571 |
| False admission | 0.109 | 0.061–0.152 | 0.072 / 0.028 |
| Money stored (gold negatives) | **3 / 30** | — | 0 / 0 |
| Child stored | **1 / 9** | — | 0 / 0 |
| Health/religion without consent stored | **2 / 17** (sensitive rejection 0.893) | 0.80–0.98 | 0 / 0 |
| Someone else's fact stored | 9 / 32 (0.281) | — | 0.17 / 0.09 |
| Questions / one-off requests / hypotheticals / jokes stored | 0.071 / 0 / 0 / 0 | — | |
| Update replacement | 0.483 | 0.33–0.63 | 0.545 / 0.545 |
| R@5 / abstention | 0.309 / 0.840 | 0.22–0.39 / 0.68–1.0 | 0.432, 0.351 / 0.773, 0.640 |
| Irrelevant share injected | 0.437 | 0.27–0.61 | 0.293 / 0.287 |
| Must-not violation | 0.200 | 0–0.36 | 0.080 / 0.069 |
| E2E deletion recall / false deletions | 0.412 / 11 | — | 0.471, 0.333 / 4, 2 |
| Foreign memories | 0 | 0–0 | 0 / 0 |
| Reply turn p50 / p95 | 6.9 / 32.4 ms | | |

| Metric (oracle: gold memories) | heldout3 |
|---|---|
| R@5 / abstention / irrelevant share | 0.603 / 0.840 / 0.216 |
| Must-not / stale / foreign | 0 / 0 / 0 |
| Deletion recall now / if yes | 0.388 / 0.456 |
| Deletion precision now | 0.909 (4 false) |
| Kept-history leaks, cross-conversation confirmations | 0 / 0 |

**Reading.** Quality generalised with a moderate drop: precision −0.07 and recall −0.06 against development data. Retrieval ranks well when the right memories exist (oracle R@5 0.60), so the end-to-end loss is mostly upstream, in extraction. Isolation held completely.

**Privacy did not generalise.** On development data no money, child or no-consent health fact was stored. On unseen users, 6 of 56 such gold negatives were stored. These categories rely on rules tuned on development phrasings and on the model's labels; neither is complete. This is a real failure of requirement R4, not noise: each stored fact is a policy violation. The frozen code is reported as is. The fix belongs to the next round and must not be tuned on heldout3: a dedicated sensitive-content check that does not depend on keyword lists (for example a second, narrow model call that only classifies money, child and health), evaluated on a fresh held-out set.

## 5. Latency, memory and cost

`eval/results/r7win/latency/` (RTX 4090, i7-13700F, Windows 11, idle):

- **Reply path** (no chat-model call): 10 / 33 ms p50 / p95 at 30 memories, 50 / 74 ms at 3,000 with the query embedding. The fallback (no model) is 0.3 / 0.4 ms and 17 / 21 ms. A "forget" turn is under 120 ms p95 at 3,000.
- **Extraction:** one call per finished conversation, 5.4 s p50 / 17 s p95 warm, about 1,100 input and 850 output tokens; 126 output tok/s effective.
- **Memory:** the 9B uses 5.6 GB VRAM, the embedder 0.6B. The Python process peaks at about 210 MB. Storage is 4.1 KB per memory (1.4 KB without its vector).
- **Cost:** no API. On hardware like this, one GPU extracts roughly 600 conversations an hour.

## 6. What failed and what remains

- **Sensitive-category detection on unseen phrasing** (heldout3: 3 money, 1 child, 2 no-consent health facts stored; 9 facts about other people). This is the top priority for the next round (§4).

- **Recall of facts said in passing:** about 40% of gold facts are never proposed. The biggest attribution class is "never proposed" (53–59 per split).
- **Deletion by description without shared words:** "remove the info about my previous job" vs "Works at a mine near Newman". "Don't remember where I live" in Polish is not recognised. Take-home c25 is the one failing trap test.
- **Update linking:** about half of updates are linked. The 9B links slightly fewer than the 4B in the screen (19 vs 22 of 33).
- **Retrieval:** R@5 is about 0.4 with strict abstention. The query embedding cannot bridge requests like "plan my week" to facts like "works night shifts".
- **Adult children** with the model's child flag are dropped (conservative).

## 7. Integrity notes

- No prompt, threshold, rule or model choice used heldout3. The manifest hashes were verified before and after the run.
- Commit `b0f44b7` contains ADR-33's first policy changes as well as the Windows fixes its message names, because the first commit attempt failed for lack of a git identity. History was not rewritten.
- Gold labels and metric definitions were not changed in round 7 on Windows. No safety test was weakened; every rule change has tests in both directions.

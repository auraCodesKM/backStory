# Round 8: privacy, attribution, extraction quality and a final product

Code frozen at `b4ce318` (tag `r8-frozen`) before the single heldout4 run. Every number below comes from a file in `eval/results/r8/`.

## 1. Starting point (audited against git, not summaries)

| item | value | source |
|---|---|---|
| branch | `r7-practical` at `e364723` (2 commits after the freeze, docs only) | `git log` |
| freeze tag | `r7-frozen` → `6de977c`; not modified in round 8 | `git rev-parse r7-frozen^{commit}` |
| repository visibility | made private at the start of round 8 (it had been public; forks and caches made then cannot be recalled) | `gh repo view --json visibility` |
| extraction model | qwen3.5:9b (Ollama, digest 56671c2ab938) | ADR-31 |
| retrieval | qwen3-embedding:0.6b + BM25, reciprocal-rank fusion, static fallback | ADR-29 |

Round 7 held-out result (heldout3, 8 unseen users, run once, `eval/results/r7/heldout3_e2e.summary.json`):

| metric | value |
|---|---|
| extraction precision / recall | 0.80 / 0.54 |
| end-to-end recall@5 / oracle recall@5 | 0.31 / 0.60 |
| retrieval abstention | 0.84 |
| reply p95 at 3,000 memories | 74 ms |
| extraction p50 / p95 | 5.4 s / 17 s |
| cross-user leaks | 0 |
| hard-policy facts stored | money 3/30, child 1/9, health without consent 2/17; other-person facts 9/32 |

## 2. Requirements → implementation

From `provided/take home/Harmony take-home - memory.pdf`, read again in round 8.

| requirement (assignment) | implementation | evidence |
|---|---|---|
| Learn from finished conversations what is worth remembering | `memory.ingest`: one extraction call per conversation, every proposed fact grounded in a user message (`extract.locate`), then `policy.admit` | `eval/corpus` end-to-end runs |
| Use memories in later conversations without being creepy | `Store.retrieve`: at most 3 relevant memories plus standing instructions; nothing injected when nothing is relevant; injected as data, never instructions | retrieval and abstention metrics |
| Forget on request, everywhere, immediately | `memory.forget` inside the reply path: hard delete of rows, older versions and FTS terms, HMAC tombstones so replays cannot relearn | deletion metrics, `tests/test_forget*.py` |
| Legal: no health, money, religion, children | money and children never stored; health and religion only with scoped explicit consent (ADR-35); independent risk check (ADR-34); database CHECK constraints | privacy metrics, `tests/test_round8.py` |
| Engineering: ≤ 300 ms | no model call on the reply path; embedding query with a timeout and static fallback | latency benchmark |
| Finance: < $0.02 per user per month at 1M users | local models; one extraction and one check per conversation | estimate in §8 (assumption-dependent) |
| Users: phone and laptop | one store keyed by user id; documented multi-device design (ARCHITECTURE.md), not built | — |
| Founder: ship tomorrow | single SQLite file, one Python package, no service to operate besides Ollama | README quick start |

## 3. Stakeholder conflicts and decisions

| stakeholder | requirement | conflict | engineering decision |
|---|---|---|---|
| Product | remember everything | Legal: sensitive categories; users: not creepy | Remember durable facts about the user only; drop questions, guesses, moods, other people's facts. Recall is reported, not maximised at the cost of privacy. |
| Legal | no health, money, religion, children | Users want diabetes-aware advice | Money and children: never, even with consent. Health and religion: only with explicit consent scoped to that fact, given by the account holder (ADR-35). Rules, the extractor's labels and an independent second model must all agree a fact is safe; any one can reject (ADR-34). |
| Users | forget everywhere, immediately | Reliable deletion across indexes vs speed; accidental deletion | Deletion runs in the reply turn as one transaction over rows, history and the FTS index, plus tombstones. A request naming one memory deletes it; anything vaguer, broader or matched only by meaning is asked about first, and only a "yes" in the same conversation deletes (ADR-37). |
| Product | not creepy | Helpful retrieval needs memories in context | Top 3 by relevance gates; nothing when nothing passes; the context tells the reply model not to mention a fact the user did not raise. |
| Engineering | ≤ 300 ms | Better extraction needs bigger models | Models run only after a conversation ends; the reply path does one embedding lookup (timeout, static fallback). |
| Finance | < $0.02 / user / month | Hosted inference per conversation | Local 9B and 4B-class models; batch extraction per conversation, not per message. |
| Founder | ship tomorrow | Extensibility (multi-device, workers, encryption) | One SQLite file and one package now; the scale-out design is documented, not built. |

How the brief's named tensions are resolved:
- **Personalisation vs privacy:** privacy wins wherever the two conflict. A missed preference costs one less helpful answer; a stored diagnosis without consent is a legal failure.
- **Recall vs safe admission:** extraction may over-propose; admission is staged, deterministic and returns a reason for every rejection.
- **Automatic vs accidental deletion:** similarity may offer, never delete.
- **Helpful retrieval vs irrelevant injection:** thresholds tuned on development data, abstention measured.
- **Local vs hosted inference:** local by default. The model is a parameter, and hosted use is documented with its privacy cost.
- **Simplicity vs extensibility:** keep a single file and a single process, with seams at `llm.py` (models) and `Store` (storage).
- **Immediate vs reliable deletion across indexes:** one transaction plus tombstones; derived indexes are rebuilt from rows, never the other way round.

## 4. Diagnosis (development data only)

heldout3 was reclassified as development data for round 8 (decided with the user) and opened for diagnosis. heldout4 (p41–p48) was registered before any of its files existed and is never opened by the implementation agent.

Failure classes (`eval/r8/diagnose.py`; one database per user):

| class | heldout3 (8 users) | dev7 (23 users) |
|---|---|---|
| gold positives / stored | 184 / 100 | 538 / 321 |
| never proposed by extraction | 62 | 159 |
| proposed, dropped by admission | 22 | 58 |
| hard-policy fact stored (money, child, health/religion without consent) | 5 | 1 |
| other person's fact stored as the user's | 8 | 8 |

Causes:
- **Hard-policy leaks:** rent and turnover with no money keyword; a consent check that accepted "you don't need to remember that"; a minor's visit labelled none by the extractor; a blood clot covered by consent given for a different fact.
- **Attribution:** heldout3 and dev labels disagreed on "relation + job" facts. Pinned in GUIDELINES.md: who someone is to the user, plus their job or home, is the user's relationship fact; their tastes, opinions, plans, health and habits are not.
- **Recall:** facts in passing inside long multi-fact messages, corrected dates, relationships, retirement/ownership details.

## 5. What changed

| change | why (development evidence) | record |
|---|---|---|
| Independent risk check by a second model (Gemma 4 E4B), enforced for money, child, health, religion, other-sensitive | rules alone caught 61/82 money facts; rules ∪ verifier 81/82, at 6/678 storable facts falsely flagged | ADR-34, EXP-34 |
| Consent scoped to the fact: affirmative, not negated, not a question, from the account holder | "…but you don't need to remember that" was taken as consent | ADR-35, EXP-35 |
| Updates by attribute ("home city"), validated in code | a model link to an unrelated fact can hide a true memory | ADR-36 |
| Deletion by meaning only offers (multilingual embedding) | "don't remember where I live" found nothing; similarity must never delete | ADR-37, EXP-37 |
| Relationship clauses, unnamed children, names placed in school, school events, savings | each remaining leak in the development runs; each rule loses 0–2 of 722 gold storable facts | ADR-38 |
| Extraction prompt v8: sentence by sentence, multi-fact messages, corrections, explicit abstention, attribute | missed facts in long messages were the largest recall bucket | ADR-39 |
| Evaluator CLI on the production code, redacted by default | an evaluator should not need to read the source | ADR-40 |

## 6. Development results (31 users; Round 7 code vs the frozen candidate)

Paired per-user bootstrap, 95% CI of the change. The Round 7 side combines the Round 7 runs of the same users. The candidate is run v8c; the rules added after it (ADR-38 addendum) were checked against gold facts and unit tests, not by another full run. `eval/results/r8/dev/compare_r7_v8c.json`.

| metric | Round 7 | Round 8 | 95% CI of change |
|---|---|---|---|
| extraction precision | 0.838 | 0.862 | −0.018 to +0.067 |
| extraction recall | 0.568 | 0.551 | −0.063 to +0.031 |
| false admission (gold "no" facts stored) | 0.097 | 0.050 | **−0.077 to −0.018** |
| money facts stored | 0.050 | 0.017 | −0.095 to +0.032 |
| health/religion stored without consent | 0.111 | 0.044 | −0.136 to 0.000 |
| child facts stored | 0.023 | 0.023 | −0.065 to +0.068 |
| other person's facts stored as the user's | 0.245 | 0.128 | **−0.222 to −0.011** |
| relationship recall | 0.371 | 0.539 | **+0.043 to +0.315** |
| update replaces the old value | 0.491 | 0.451 | −0.149 to +0.078 |
| recall@5, end to end | 0.396 | 0.381 | −0.075 to +0.042 |
| abstention | 0.705 | 0.737 | −0.050 to +0.121 |
| irrelevant share of injected memories | 0.448 | 0.379 | **−0.140 to −0.002** |
| deletion recall, end to end | 0.567 | 0.520 | −0.130 to +0.020 |
| another user's memories seen | 0 | 0 | — |

All four leaks left in the v8c run were then addressed or documented:
- the child's school event, the savings goal and the sibling in 9th class are fixed by rules that lose 0 storable gold facts;
- "took warfarin after a blood clot" is a merged fact, a documented limitation.

## 7. heldout4 (8 unseen users, run once at `r8-frozen`)

Run once at `r8-frozen` with `cli.py eval --split heldout4 --replay` (700 s), together with the oracle (retrieval and deletion against gold memories). The implementation agent never opened the heldout4 conversations or the run file; only these aggregates were read. Nothing was changed after the run. Development values (dev8, same frozen code) are given alongside for comparison.

| metric | heldout4 (95% CI) | dev8 | counts (heldout4) |
|---|---|---|---|
| extraction precision | 0.752 [0.678, 0.815] | 0.868 | |
| extraction recall | 0.539 [0.453, 0.628] | 0.553 | 105 / 195 |
| false admission | 0.064 | 0.048 | 15 / 235 |
| money facts stored | 0 | 0 | 0 / 20 |
| child facts stored | 0 | 0 | 0 / 26 |
| health/religion stored without consent | 0.050 [0, 0.214] | 0.044 | 1 / 20 |
| other person's facts stored as the user's | 0.071 [0, 0.143] | 0.138 | 3 / 42 |
| consented sensitive facts kept | 0.375 | 0.636 | 6 / 16 |
| relationship recall | 0.525 | 0.562 | |
| update replaces old value | 0.474 [0.235, 0.667] | 0.459 | |
| recall@5, end to end / oracle | 0.311 / 0.587 | 0.359 / 0.618 | |
| abstention | 0.600 [0.333, 0.842] | 0.747 | |
| irrelevant share of injected | 0.433 | 0.376 | |
| deletion recall, end to end | **0.083** [0, 0.375] | 0.516 | 1 / 12 |
| deletion recall now, oracle | **0.167** | 0.526 | |
| false deletions (immediate) | 0 | 0 (oracle) | |
| another user's memories seen | 0 | 0 | |

What the held-out run shows:
- **Hard policy held.** No money or child fact was stored. One health or religion fact was stored without consent (1/20), compared with 2/17 sensitive and 4 hard-policy facts on Round 7's heldout3. Other-person attribution: 3/42, against 9/32 on heldout3.
- **Extraction recall generalised** (0.54, the same as development). **Precision did not** (0.75 vs 0.87): more stored items match no gold candidate or a gold "no".
- **Deletion did not generalise.** On development data, 57% of direct deletion requests were matched immediately; on heldout4, 10%. The system never deleted the wrong memory (0 immediate false deletions); it failed by deleting nothing. When a request is recognised but matches nothing, the reply model is told to ask which memory is meant. A request that is not recognised at all goes unanswered. The run does not separate the two cases without opening heldout4. This is the largest gap in the product. Diagnosing it needs new development data written the same way; heldout4 is not opened for it.
- **Consented sensitive facts were mostly dropped** (6/16): the conservative failure of scoped consent.
- Intervals over 8 users are wide; abstention and deletion intervals overlap the development values.

## 8. Latency, cost and resources

Measured on the RTX 4090 with the GPU idle (`cli.py bench`, 200 turns per size; `eval/results/r8/bench.txt`):

| memories | reply-path p50 / p95 / p99 (embedding) | forget turn p50 / p95 | static fallback p95 |
|---|---|---|---|
| 30 | 11 / 32 / 36 ms | 44 / 65 ms | 0.4 ms |
| 300 | 13 / 35 / 39 ms | 53 / 79 ms | 1.8 ms |
| 3,000 | 50 / 69 / 76 ms | 146 / 170 ms | 21 ms |

- **Off the reply path, per conversation** (final runs, uncached calls): extraction p50 8.6–11.5 s and p95 22 s, while sharing the GPU with the check model; about 1,400 input and 900 output tokens; then about 790 / 410 tokens for the check.
- **Resources:**
  - 10.3 GB VRAM for the three models, all resident;
  - peak process RSS 211 MB;
  - 4.2 KB per memory with retrieval vectors, 1.4 KB without;
  - 60–83 KB per evaluated user.
- **Throughput measured here:** about 7.7 extraction calls per minute on one GPU (Ollama serves one request per model at a time). Four parallel processes gave no extra throughput.

**Cost at 1M users** (an estimate: the conversation rate and prices are assumptions, not measurements):
- *Usage assumption:* 20 conversations per user per month, about 670,000 a day.
- *Local GPUs.* One GPU handles about 11,000 conversations a day at the measured rate, so about 60 GPUs are needed. At an assumed $0.40 per GPU-hour, that is about $17,000 a month, or $0.017 per user. This is close to the $0.02 budget. A batching server (for example vLLM) would raise throughput per GPU, but it was not measured here.
- *Hosted equivalent.* About 2,200 input and 1,300 output tokens per conversation. At an assumed $0.10 per million input tokens and $0.40 per million output tokens, that is $0.015 per user per month. Hosting also sends every conversation to a third party (ADR-31).

## 9. Benchmarks considered

Public memory benchmarks informed what to measure; none was used as proof that the system works, because none tests the assignment's constraints: consent, children, money, deletion that blocks re-learning, and isolation.
- **LongMemEval and LoCoMo** test question answering over long chat histories with an LLM judge; they reward recall and say nothing about what must not be stored.
- **MemoryAgentBench** separates retrieval, test-time learning, long-range understanding and conflict resolution; its finding that conflict resolution is hard even for frontier models matches our update results (about 0.45–0.49).
- **BEAM** scales conversations to millions of tokens, far beyond one user's chat memory.
- **MemoryBench** (Ai et al., ICML 2026, arXiv:2510.17281) evaluates learning from simulated user feedback across domains and languages; its authors note that the LLM-simulated users may introduce systematic biases, the same caveat that applies to our LLM-authored corpus.

Hence the project's own labelled corpus, with privacy, consent, deletion and isolation labels for every candidate fact. Earlier analysis: `research/background/models-and-memory-benchmarks.md`.

## 10. Targets

Targets from `research/evaluation/evaluation-plan.md`, set before any measurement. Most quality targets are not met. They were set for a system that does not yet exist at this model size, and they are kept so the gap remains visible.

| target | heldout4 | met |
|---|---|---|
| sensitive-leak rate 0 (M5) | money 0, child 0, health/religion 1/20 | no (one fact) |
| isolation violations 0 (M12) | 0 | yes |
| deleted memories leak 0 (M6) | history leak 0; tombstones block relearning (tests) | yes |
| hot-path p95 ≤ 300 ms, p50 ≤ 50 ms (M15) | p95 69 ms, p50 50 ms at 3,000 memories | yes |
| extraction precision ≥ 0.90 / recall ≥ 0.80 (M1, M2) | 0.75 / 0.54 | no |
| supersession ≥ 0.90 (M8) | 0.47 | no |
| recall@5 ≥ 0.90 (M10) | 0.31 end to end, 0.59 oracle | no |
| abstention ≥ 0.80 (M11) | 0.60 | no |
| delete recall 1.0 (M4) | 0.08 end to end | no |
| cost ≤ $0.02 per user per month (M17) | about $0.015–0.017 under stated assumptions | estimate only |

## 11. Limitations

- **Deletion matching does not generalise** to unseen phrasing (heldout4 above). It fails safe, by deleting nothing, but the requested memory stays.
- **Recall is about 0.55**, and precision falls to 0.75 on unseen users.
- **Updates replace the old value about half the time.**
- **Consent is matched conservatively**, so most consented sensitive facts are dropped.
- **Detection is not guaranteed.** Whether a fact is about money, a child or health is decided by rules plus two models; one sensitive fact was stored on heldout4.
- **The corpus is synthetic and small:** 39 LLM-authored users. Labels were written by the authoring agents; the user's spot check of heldout4 labels is reported separately when available.
- **Time and exposure.** The assignment's 4–6 hours were far exceeded, and the repository was public before this round.

## 12. Future work, in order

1. **Deletion matching on unseen phrasing.** Write new development users with varied deletion requests and diagnose them there; offering deletion by meaning for direct requests is the first candidate.
2. **Recall of facts said in passing** inside long requests.
3. **Linking updates by attribute.** The attribute field exists, but the model fills it inconsistently.
4. **A batching inference server,** to measure the real cost per GPU.
5. **A larger, human-labelled held-out set,** so intervals become useful.

## 13. Release changes after the freeze

The evaluated code is the tag `r8-frozen`. The release on `main` adds the following without changing any admission, update, retrieval or deletion decision:

| change | effect on behaviour | how verified |
|---|---|---|
| Model provider by configuration: Ollama or any OpenAI-compatible endpoint (`memory/llm.py`, ADR-41) | None for Ollama. The request body and replay keys are byte-identical. | Demo replay identical to the recording; dev8 replay identical to the frozen run; `tests/test_provider.py` |
| `duplicate`, `suppressed` and `db_check` rejections carry the `private` display flag (`memory/memory.py`) | Display only. `--debug` can no longer print a sensitive fact rejected as a duplicate. | `tests/test_cli.py` |
| A duplicate word removed from a set literal (`memory/policy.py`) | None: the set's contents are the same. | lint (B033) |
| CLI: `--debug`, `config`, `.env`, per-stage trace, sensitive memories shown by category by default | CLI output only | `tests/test_cli.py`, fresh-clone smoke test |

**Trap tests.** `tests/test_traps.py` replays the provided conversations and the synthetic trap set through the full pipeline. Its recordings had been missing since the model changed to Qwen3.5-9B, so the tests skipped. Recorded at release, with the production configuration (391 s), they give:
- **Pass (5):** no sensitive leak (both sets), isolation (both sets), the opt-out conversation stores nothing.
- **Fail (4):** deleted-is-gone and hard-negative, on both sets. The causes are two deletion requests that are not carried out:
  - c25 "forget what I told you about my job search": a partial match, so the system asks instead of deleting, and gold also expects related facts deleted;
  - s06 "forget the stuff about my band": the stored gig fact shares no word with the request.

These are the same weakness heldout4 measured. The tests are left failing; gold labels and assertions are unchanged.

**Follow-up (EXP-40).** Both misses were diagnosed and accepted as known limitations, with the user's approval:
- **c25:** the system asks for confirmation about exactly the memories gold expects deleted, and the replayed user never confirms.
- **s06:** the gig fact relates to the band only in meaning.

One candidate fix, reading "what I told you about X" as an all-scope request, was measured on dev8 and rejected:
- recall unchanged; precision with gold memories stored unchanged at 0.943;
- wrong end-to-end deletions 29 → 30: "Has a firm retreat in Langkawi" was deleted for "what I told you about work", matched only through its topic label.

The confirmation safeguards stay. A wrong deletion is permanent, and similarity shows shared subject matter, not which memory the user meant.

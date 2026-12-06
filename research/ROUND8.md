# Round 8: privacy, attribution, extraction quality and a final product

Status: in progress. Sections marked *pending* are filled in only from measured runs.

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
| Finance: < $0.02 per user per month at 1M users | local models; hosted-equivalent cost estimate in §8 | *pending* |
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

| class | heldout3 (8 users) | dev7 (32 users) |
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

## 5. Changes (*end-to-end effect pending*)

- ADR-34 independent risk check; ADR-35 scoped consent; ADR-36 updates by attribute; ADR-37 deletion offers by meaning.
- Extraction prompt v8: sentence-by-sentence, multi-fact messages, relationships as their own item, corrections as updates, explicit "no items" abstention, `attribute` field, group subject.

## 6–9. *pending*: development comparison, heldout4 (single run), latency and cost, limitations.

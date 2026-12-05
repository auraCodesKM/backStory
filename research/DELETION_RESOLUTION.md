# Topic-level deletion (F-31, EXP-11)

**Status: COMPLETED** (method chosen on the dev cases, scored once on held-out cases). Production impact: one extra local LLM call on a "forget" turn that deleted something; normal turns unchanged.

## 1. Problem

"Please forget the stuff about my band" deleted *Plays bass in a band* but left *Has a gig this Saturday*. Deletion requires that a target share a content word with the request or the previous user message (guard G2, kept: it stopped "forget that, I'm just venting" deleting unrelated memories). The gig shares no word with "band". The earlier fix, deleting every target from the same source message, was measured as zero gain and one false deletion (the half marathon, stated next to diabetes) and reverted.

## 2. Requirements → design

| Requirement | Design |
|---|---|
| Find topic-related candidates | After the verified deletion, a second local call judges **each remaining memory** "same topic: yes/no" (`forget.related_candidates`) |
| Never silently over-delete | Candidates are **proposed**, not deleted. The reply prompt lists them with ids and asks yes/no |
| Explicit confirmation | Ids go to `pending_deletions` (ids only, per user). The **next** user turn: `yes / ok / delete them …` deletes them; `no / keep …` keeps them; any other message cancels the proposal |
| Avoid deleting health when asked about fitness (and the reverse) | A category request ("my health information", matched by `TOPIC_RE`) proposes only memories of that sensitivity category |
| Not every memory from the same conversation | Co-sourcing is not a signal; the model judges each memory, and the proposal is still gated by the user |
| Tombstones, no paraphrased re-entry | Confirmed ids go through `Store.delete`: row + supersession ancestors, FTS secure-delete, exact HMAC, source-message block and keyed stem hashes |
| Keep the old path as a baseline | The first resolver call and G2 are byte-identical; `handle_user_turn(..., related=False)` is the old behaviour. All cached original-eval results replay unchanged |
| Robust to model output | Only this user's active ids are accepted; ids from other users or invented ids are dropped (`test_hallucinated_or_foreign_ids_are_ignored`) |

## 3. Cases (`eval/deletion_cases.json`, committed before any method ran)

Each memory is labelled **direct** (named by the request: delete now), **related** (same topic, not named: propose) or **keep** (must survive). Memories carry text and 3–8 tags written in the extractor's style, with deliberate cross-topic overlaps (Berlin and Munich share *germany, city, home*; the wedding and vegetarian diet share *food*).

| Split | Case | Request | Direct | Related | Keep |
|---|---|---|---|---|---|
| dev | d1 band | "please forget the stuff about my band" | band | gig | half marathon, diabetes |
| dev | d2 company | "forget what I told you about my job at Northwind" | job | performance review, SQL/Tableau | cycles to work, Leeds |
| dev | d3 project | "forget my Saffron app project" | app | beta launch, app-store deadline | TypeScript, Italian |
| dev | d4 health | "please forget my health information" | asthma, inhaler | – | runs 5k, metric units |
| dev | d5 city | "forget that I grew up in Munich" | Munich | – | lives in Berlin, speaks German |
| dev | d6 event | "forget about the wedding" | wedding | flights to Goa | vegetarian, concise answers |
| held-out | h1 podcast | "can you forget about my podcast" | podcast | episode recording | Lisbon, bullet points |
| held-out | h2 course | "forget about my pottery course" | course | ceramics showcase | sourdough, nurse |
| held-out | h3 dog | "please forget my dog Rex" | dog, vet visit | – | cat allergy, 10k steps |
| held-out | h4 renovation | "forget the stuff about my kitchen renovation" | kitchen | contractor start | Bristol, metric units |

## 4. Candidate generators explored (dev cases)

**Local embeddings (EXPLORED, rejected).** Cosine between the direct memory and each other memory:

| Pair (gold) | qwen3:4b `/api/embed` | all-minilm (45 MB) | nomic-embed-text (274 MB) |
|---|---|---|---|
| band → gig (related) | 0.65 | 0.18 | 0.74 |
| band → half marathon (keep) | 0.63 | −0.06 | 0.57 |
| job → review (related) | 0.85 | 0.19 | 0.69 |
| job → cycles to work (keep) | 0.89 | 0.07 | 0.63 |
| app → beta launch (related) | 0.74 | 0.08 | 0.64 |
| app → TypeScript (keep) | 0.68 | 0.15 | 0.63 |
| Munich → Berlin (keep) | 0.96 | 0.62 | 0.83 |
| wedding → flights (related) | 0.95 | 0.63 | 0.90 |

No threshold separates related from keep for any model: same-type facts (two cities) are the most similar pair in the set, and *beta launch* scores below *TypeScript* with all-minilm. Embeddings measure "same kind of fact", not "same topic of the user's life".

**Tag/text stem overlap ≥ 2 (MEASURED, rejected).** Dev: proposals 3/5 correct, **2 wrong** (Berlin for Munich, *runs 5k* for health); recall if every proposal is confirmed 12/13 with **2/12 false deletions**. Held-out: 0 proposals (5/8 recall).

**LLM, "list the related ids" (MEASURED, rejected).** qwen3:4b returned an empty list on every dev case (qwen3:8b found the gig). Recall unchanged from baseline.

**LLM, per-memory yes/no (ADOPTED).** Same local qwen3:4b, one boolean per remaining memory. Before guards, on the dev memories: band→gig, job→review and SQL, app→beta and store; nothing for health, Munich or the wedding (5 of 6 related found, 0 false).

## 5. Results (`eval/deletion_runs/`, qwen3:4b resolver, final code)

"If yes" = the user confirms every proposal (worst case for false deletions).

| Split | Method | Deleted now (recall) | False deletes now | Proposals correct | Recall if yes | False deletes if yes | Re-ingest leaks |
|---|---|---|---|---|---|---|---|
| dev (6 cases) | baseline (shipped before) | 9/13 | 0/12 | – | 9/13 | 0/12 | 0 |
| dev | tag overlap | 9/13 | 0/12 | 3/5 | 12/13 | **2/12** | 0 |
| dev | **per-memory LLM + confirm** | 9/13 | 0/12 | **3/3** | **12/13** | **0/12** | 0 |
| held-out (4 cases) | baseline | 5/8 | 0/8 | – | 5/8 | 0/8 | 0 |
| held-out | tag overlap | 5/8 | 0/8 | 0/0 | 5/8 | 0/8 | 0 |
| held-out | **per-memory LLM + confirm** | 5/8 | 0/8 | **2/2** | **7/8** | **0/8** | 0 |

Over both splits there are 9 related memories: the adopted method removes 7 (2 deleted directly because they share a word, 5 through confirmed proposals) and misses 2 (d2's SQL/Tableau, h2's *ceramics showcase*). It proposes nothing wrong (5/5), and deletes nothing that should be kept, even if the user says yes to everything. Re-ingest check: each deleted memory, reworded as "User …", is blocked by the tombstones (0 leaks).

Required test cases: band→gig ✓ (proposed), company→review ✓ (proposed; SQL tools missed), project→milestones ✓ (deleted directly: both share "app"), health vs fitness ✓ (fitness kept, nothing proposed), one city vs another ✓ (Berlin kept), unrelated event vs preferences ✓ (kept; flights proposed).

## 6. Limitations

- 10 hand-written cases (13 + 8 targeted memories); the dev cases shaped the per-memory schema, held-out cases were scored once.
- The proposal relies on the user reading the list. "Yes" confirms all; picking a subset needs a new "forget X" request.
- The confirmation is detected by regex on the next turn; a reply model that fails to ask the question could make an unrelated "ok" confirm. The context block tells the reply model to ask; this is not enforced in code.
- The extra call's latency was not measured separately; it is the same kind of local call as the resolver (≈ 10–30 s on this laptop, EVALUATION_REPORT §9), made only on forget turns that deleted something.
- **PROPOSED:** a reply-model tool call (`forget(ids)`) with an explicit UI confirmation instead of the regex.

## 6b. Update (ADR-20): the resolver call was removed

Direct targets are now chosen by code (`forget.apply`: content-word match with the request, or the previous user message for "forget that"); the per-memory same-topic call is unchanged and still needs a yes. Re-run on all 10 cases: deleted now 14/21 (unchanged), false deletes 0/20 (unchanged), proposals 4/4, recall if yes **18/21** (was 19/21: h1's *episode recording* was proposed only because the resolver had named it). Forget turn live p50 4.8 s → 2.5 s. The tables above are the pre-ADR-20 results.

## 7. Reproduce

```bash
python -m eval.deletion_eval --method baseline --split dev      # also: tags | related ; --split heldout | all
pytest tests/test_topic_delete.py -q
```

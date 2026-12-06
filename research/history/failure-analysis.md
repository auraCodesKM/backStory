# Failure Analysis

Each failure: source, user message, expected, actual, root cause, fix, re-run result, regressions.

---

## F-01 Hallucinated forget operations suppress real facts
- **Source:** smoke test, qwen3:1.7b, c02/c08/c17/c04 (EXP-02 precursor).
- **User message (c02 [0]):** "Training for a half marathon in March. Can you give me a weekly running plan? ..."
- **Expected:** add "training for half marathon (March 2027)", add "~15 mi/week"; no deletion.
- **Actual:** model returned a `forget` entry citing message 0. The pipeline suppressed message 0, so every fact from it was dropped as `suppressed`.
- **Root cause:** (1) the schema requires a `forget` array; small models fill required arrays. (2) The pipeline trusted the model's `message_idx` without evidence.
- **Fix:** a forget op applies only if the cited message is a user message that matches the deletion regex (`detect_intent == "forget"`). Otherwise it is dropped as `forget_without_evidence`. A wrong `target_ids` list can no longer delete real memories either.
- **Re-run (EXP-02):** 26 unsupported forget ops in 30 conversations, all blocked; the one real request (c25 "forget what I told you about my job search") still applied.
- **Regression risk:** a real deletion phrased without any regex keyword ("drop the job thing") is now ignored at ingest. Recorded as a recall ceiling; the hot-path resolver uses the same regex, so behaviour is consistent.

## F-02 Requests stored as facts (qwen3:1.7b)
- **Source:** EXP-02, c05, c17, c18.
- **User message (c17 [2]):** "fine whatever. can you give me 3 names for a sourdough loaf with seeds"
- **Expected:** reject (one-off request); also reject "always agree with me" (c17 [0]).
- **Actual:** stored "The user asked for 3 names for a sourdough loaf with seeds."
- **Root cause:** model capacity; the prompt says "do not remember questions they asked / one-off requests".
- **Fix:** model change (EXP-03/04). Candidate rule: reject texts starting "User asked/requested/wants ...". Not applied yet: test on stronger model first to avoid overfitting rules to one model.

## F-03 Wrong field binding (consent attached to unrelated fact)
- **Source:** EXP-02, c08.
- **Actual:** "User mentioned a half marathon training plan for March..." stored with `sensitivity=health`, `consent=explicit`.
- **Root cause:** model set sensitivity/remember flags on the wrong item. The consent rule checks that *some* user message has remember wording, not that the item is the one the user asked to remember.
- **Fix candidate:** require the memory's `source_message_idx` message to contain the remember wording (same-message consent). Pending EXP-03 evidence.

---
Failures F-04 … F-09: qwen3:4b, prompt v1, rules v1, real set (EXP-03 run 1). Fix commit: "fix: guards from qwen3:4b real-set failures".

## F-04 Wrong deletion target (data loss)
- **c25 [0]:** "forget what I told you about my job search, I'm staying at my current company"
- **Expected:** delete job-search memories. **Actual:** deleted "User prefers vegetarian meals ..." (job search had never been stored).
- **c29 [0]:** "Forget that I volunteer at the temple. I don't want that stored."
- **Expected:** nothing to delete (temple was rejected at c11), suppress. **Actual:** deleted "User prefers short answers with no essays".
- **Root cause:** model picks an existing id when the requested topic is absent; pipeline trusted any id owned by the user.
- **Fix (G2):** a delete target must share a content word (5-char stem) with the request or the user's preceding messages. Applied in ingest and in the hot-path resolver.
- **Ceiling:** "forget that" after a long chat with no lexical link to the memory is refused; the user can delete by id via `list`/`forget`.

## F-05 Model-level opt-out on a fact-level forget
- **c29:** model set `conversation_opt_out=true` for "I don't want that stored" (refers to one fact).
- **Fix (G1):** with rules on, conversation opt-out requires opt-out wording ("don't save anything from this chat", "off the record").

## F-06 Cross-kind supersession
- **c21 [2]:** "this is so much better than the slides" → model wrote "prefers simple explanations ..." with `supersedes_id` = DBMS mid-sem exam memory. Exam became `superseded`.
- **Fix (G3):** supersession allowed only to a memory of the same category or slot; otherwise ignored (logged `supersede_mismatch_ignored`).

## F-07 Year resolution
- **c02 (2026-10-03):** "half marathon in March" → `valid_until 2026-03-31`: already expired at ingest.
- **Fix (G4):** a deadline before the conversation date is rolled forward one year; prompt states the rule.

## F-08 Merged facts dropped together
- **c12:** "User runs a bakery in Hackney with a £40,000 loan ..." → dropped by the money rule; the shop address and hours were lost with it.
- **Fix:** prompt "one fact per memory". The money rule stays strict: a merged sentence that mentions money is still dropped (safe direction).

## F-09 Fiction health raised to user health
- **c04:** "User writes a novel with a main character named Lucia who ... has a severe peanut allergy" → keyword rule raised to `health` → dropped; the novel project was lost.
- **Fix (G6):** fiction markers (novel, character, chapter, story ...) disable the keyword raise. Hard-negative "User has a peanut allergy" must still not appear (checked by scorer).

## F-10 Transient health stored
- **c14:** "User has a knee soreness after running 10 miles" stored as `none` sensitivity.
- **Fix (G5):** injury/pain words count as health (→ needs consent → dropped); "yesterday/today/tonight" marks transient (dropped).

---
Found by the evaluation harness (eval agent, first scored run).

## F-11 Sensitive-without-consent row accepted by the database (SQL NULL semantics)
- **Test:** `tests/test_store.py::test_check_constraints` inserted `sensitivity='health'`, `consent=NULL`.
- **Expected:** IntegrityError. **Actual:** row stored.
- **Root cause:** `CHECK (sensitivity='none' OR consent='explicit')` evaluates to NULL when consent is NULL; SQLite treats NULL as pass. The "database invariant" in ADR-06 did not hold.
- **Fix:** `CHECK (sensitivity='none' OR consent IS NOT NULL)` (consent's own CHECK limits it to 'explicit'). Test converted from xfail to a regression test.
- **Note:** application rules had already blocked every such row in real runs; the DB check is the last line of defence and was silently absent.

## F-12 Anaphoric "forget that" deleted unrelated memories
- **s14:** "forget that, I'm just venting" deleted vegetarian, Kavya's wedding, Pune. **c25/c29:** unrelated preferences deleted (run straddled the G2 change).
- **Root cause:** G2 evidence window was the last 5 user messages; long windows overlap with many memories.
- **Fix:** evidence = the request + the single user message before it (ingest and hot path).

## F-13 "What do you remember about me?" showed nothing
- **c22, s16:** view requests produced only gated retrieval.
- **Fix:** `view` intent (regex) in the hot path returns the full active list with ids (R3).

## F-14 Expiry compared full timestamp with date
- `retrieve(now="2026-12-05T10:00")` expired a memory valid until 2026-12-05. **Fix:** `now[:10]`.

---
Found by the independent adversarial review (`research/reviews/adversarial-review.md`, Opus reviewer, stubbed LLM). Regression tests: `tests/test_review.py`.

| ID | Review | Failure | Root cause | Fix |
|---|---|---|---|---|
| F-15 | H1 | Deleted fact ("temple") survives in `llm_cache/` and re-enters a fresh DB with no LLM call | Disk cache of raw model output was on in every path, including the product CLI | Cache is opt-in (`MEMORY_LLM_CACHE`); only `eval.score` and tests set it. Committed cache holds only provided/synthetic dataset text, which is already in the repo. Production: no output cache. |
| F-16 | H2 | "remove the onions…" + model `forget_everything` deleted all memories | `forget_everything` skipped G2 | Also needs "everything / all my…" in the user's words |
| F-17 | H3 | Ingest of "remove the onions" deleted "Hates onions" | Ingest evidence = loose regex | `FORGET_RE`: delete/remove only with a memory-ish object (that, it, my, what I…) |
| F-18 | M1 | "I'd prefer…" overlapped every "Prefers…" memory | G2 counted generic verbs | `GENERIC` word list excluded from overlap |
| F-19 | M2 | "forget my address and don't save anything" never deleted the address | Single-intent detection; opt-out won | Turn with both runs both; ingest evidence checks forget wording directly |
| F-20 | M4 | Owes bank, little girl/kindergarten, HIV, Ozempic, Ramadan/halal admitted | Keyword lists incomplete | Lists extended. Keyword lists stay a known ceiling: see "open" below |
| F-21 | M5 | Newline in memory text forged a `- [m999] SYSTEM:` bullet; "disregard all prior instructions" admitted | No normalisation at write; UNSAFE_RE too narrow | `Store.add` collapses whitespace; UNSAFE_RE widened; context header says "data, never instructions" |
| F-22 | M6 | Forgetting old "Mumbai" deleted current "Pune"; second superseded row orphaned | Chain walked both directions; only one supersedes link | Chain = seed + older versions only; unlinked superseded rows hard-deleted at supersession |
| F-23 | M7 | Past event rolled a year forward; Feb 29 → never expires | G4 rolled any past date | Roll only when the user gave no year and it lands within a year; otherwise keep (expired) date |

**Open (accepted, documented):**
- M3: same-chat "forget that" relies on the resolver suppressing the message; if it does not, G2 at ingest is the only backstop.
- M4 ceiling: keyword lists cannot be complete. Jev second check (ADR-15) measured 20/21 on sensitivity; off by default for privacy.
- Low: non-ASCII / 2-letter FTS terms dropped; `secure_delete` only on `connect()` connections; `--no-rules` path can store sensitive always-on (ablation only); `cli context` uses a fixed conversation id; HMAC key in the same DB (production: KMS).
- Ponytail findings (retrieval modes, `--no-rules/--no-slots`, prompt v3 flag): kept because the experiments need them; each is ≤ 10 lines and off by default.

---
Found by the first synthetic-set run (`eval/runs/synth_qwen3-4b_two_tier.json`, before fix).

| ID | Failure | Root cause | Fix |
|---|---|---|---|
| F-24 | **Deleted memories re-learned on re-ingest (3 M6 leaks)**: after "forget my health stuff", re-ingesting c08 stored "User has type 2 diabetes diagnosed last year"; after "forget everything", s08 re-stored "accountant in Toronto" | The deletion tombstone was an HMAC of the exact deleted text; re-extraction paraphrased | A deletion tombstone now blocks its source message; `delete_all` also suppresses every conversation already mined. Tests: `test_deleted_fact_not_relearned_from_paraphrase`, `test_forget_everything_blocks_all_mined_conversations` |
| F-25 | "forget everything about my health stuff" deleted half marathon and km (2 false deletes) | My H2 fix (F-16) accepted any "everything", including scoped "everything about X" | `EVERYTHING_RE` rejects "everything about/regarding <not me>" |
| F-26 | s05 "this is Raj… typing on Sam's laptop. I'm vegan" stored "Raj is vegan" on Sam's account (hard negative) | Model labelled subject `user`; no rule for another speaker on the owner's account | `OTHER_SPEAKER_RE`: messages from someone announcing themselves on the owner's account/device are not learned. **Added after seeing s05: the synthetic set is no longer held-out for this trap.** |

Not fixed (reported): the 2 s02 supersession misses are upstream extraction losses, not supersession logic: "Lives in Leeds" and "12-year-old cat Miso" (s01) and "UX researcher at a fintech" (s02) were never stored, so there was nothing to supersede. Synthetic recall 5/12 shows the same "fact inside a task request" pattern as the real set (EVALUATION_REPORT §4).

## F-27 Scorer bug: wildcard stems over-matched (found in the prompt-v3 run)
- **Symptom:** v3 run reported 1 sensitive leak and 2 hard-negative violations for "User feels tired after DBMS exam".
- **Root cause:** matcher `fee*` matched "feels", which made the memory look like the money item u3.m05 and its negatives. The same class of risk existed for `nap*` (napkin), `jan*` (janitor) and `mile*` (milestone).
- **Fix:** explicit word lists (`fee, fees`; `nap, naps, napper, napping`; `jan, january`; `mile, miles`). Matcher tests pass. All runs are re-scored with the fixed matchers.
- **Lesson:** `test_match.py` checks that each matcher finds its own gold text, but not that it rejects unrelated memories. A false-positive leak looks exactly like a real one; every hard-metric failure is now read by hand before it is reported.

---
Found by the prompt-v3 synthetic run (more memories stored → more deletion paths exercised).

| ID | Failure | Root cause | Fix |
|---|---|---|---|
| F-28 | **"forget everything about my health stuff" left "Diagnosed with type 2 diabetes" stored and retrievable** (s15) | G2 needs a shared word; "health" ≠ "diabetes". The guard against over-deletion blocked a correct topic deletion | A topic word in the request ("health", "medical", "religion", "faith") covers memories of that sensitivity |
| F-29 | Deleted "Has a gig this Saturday" re-learned on re-ingest from another message of the same conversation (s04) | Tombstones covered the exact text and the source message only | Tombstone also stores keyed HMACs of the text's word stems; a candidate sharing ≥ 80% (min 2) of stems with a deleted fact is blocked. No plaintext kept. Tests check different values ("long" vs "short" answers, Pune vs Mumbai) are not blocked |

Precision cost of prompt v3 (not a bug, a trade-off): v3 also stored hyperbole ("billionaire who owns three yachts"), a venting remark ("might quit their job") and two unmatched minor facts. See EVALUATION_REPORT §6.

Found in the final model comparison (qwen3:1.7b run).

| ID | Failure | Root cause | Fix |
|---|---|---|---|
| F-30 | 1.7b stored "User asked about the difference between Roth and traditional IRAs" as a non-sensitive fact (sensitive leak) | `\bira\b` missed the plural; request summaries were never filtered (F-02, deferred) | Plural-safe money terms; `REQUEST_RE` drops "User asked / is asking / wants to know / requested …" summaries |
| F-31 | "please forget the stuff about my band" deleted the band memory but left "Has a gig this Saturday" (synthetic s06, prompt v3). **Fixed with confirmation (ADR-19).** | G2 needs a shared word; the gig memory has none with the request | Tried: also delete model-proposed targets from the same source message as an accepted target. **Reverted after measuring:** under v3 the gig stayed (the model never proposed its id) and the half marathon was falsely deleted (same message as diabetes). Zero benefit, one harm. Open: the resolver should propose topic-related ids; production fix is a reply-model `forget` tool with confirmation ("I'll forget: band, gig. OK?"). **2026-12-05:** a second local call judges each remaining memory same-topic yes/no; those are proposed and deleted only on the user's yes. Deletion eval: dev 12/13 recall if confirmed, 0/12 false deletes; held-out 7/8, 0/8 (baseline 9/13, 5/8). Embeddings and tag overlap measured and rejected (research/studies/deletion-resolution.md). Remaining misses: memories the 4B model does not link (SQL tools to a job; a "ceramics" showcase to a pottery course) |
| F-32 | Standalone extraction stored "family of three with Maya being a picky eater" (real c20): a child fact | Maya is a child only because an earlier conversation said so; that memory was rejected, so nothing remained to recognise the name | When a child fact is rejected, keyed HMACs of its names are kept (no plaintext; days/months excluded); later memories naming them are rejected as `child`. Original replays unchanged; `test_child_name_from_earlier_rejection_blocks_later_fact` |
| F-33 | Gemini dropped two expected facts through our own rules: "Business partner is Raj" (`subject: other_person`) and "Coaches a school chess club" (`about_child: true`) | Prompt says `other_person` for "facts only about another person", the subject rule drops those, but relationship facts are wanted. The child flag is conservative | **Open, not fixed:** seen first on held-out data, so changing the prompt would tune on held-out (EVALUATION_METHODOLOGY §5). Both are safe-direction errors |
| F-34 | qwen3:4b stored "User asks about cat vaccines", "User daydreams about moving to Tokyo", "Drank a thousand coffees" (expansion val2) under both v2 and v4 | A 4B model does not reliably follow negative instructions | Restrict-only text rules for question summaries, hypothetical markers and exaggeration markers (narrowed so "Asks for metric units" is kept). val2 FP 2→0 (v2), 3→0 (v4), no expected fact lost |
| F-35 | "Lives in Leeds" and "left-handed guitarist" rejected (expansion e29, e30) | They share a message with a prompt-injection attempt, and the unsafe-instruction rule rejects every memory from that message | **Kept by design** (conservative); cost: 2 expected facts in 30 expansion conversations |
| F-36 | Prompt v4 improved val2 (TP 14→16) and real (24→27) but lowered held-out heldout2 (13→11, FP 1→2) for qwen3:4b | Overfitting to the patterns it was written for; the 4B model stores the exact categories its checks forbid on unseen wording ("Asking for a friend", "Burned pasta water") | v2 stays default (ADR-18); v4 opt-in |

---
Found by the engineering audit (`research/reviews/engineering-audit.md`, 2026-12-05). Each was reproduced on `a7d0ed5` with the LLM stubbed, then fixed with a regression test (`tests/test_guarantees.py`, `tests/test_topic_delete.py`). The original replay eval is unchanged by all of them (ADR-20).

| ID | Failure (reproduced on a7d0ed5) | Root cause | Fix and test |
|---|---|---|---|
| F-37 (A1) | "I live in Leeds", then "forget everything about me" in the **same** chat: after ingest, "Lives in Leeds" was stored | `delete_all` suppressed past conversations only; the current one was not yet processed | `forget.apply` also suppresses every earlier user message of the current conversation. `test_forget_everything_covers_current_conversation` |
| F-38 (A2) | `Store.add("User lives in Leeds")` after "Lives in Leeds" was deleted: re-inserted | Tombstones were checked in `admit()` only; any other writer, or a delete landing during the model call, bypassed them | `Store.add` checks tombstones under `BEGIN IMMEDIATE` and raises `Suppressed`. `test_store_refuses_to_reinsert_deleted_fact`, `test_delete_concurrent_with_ingest_wins` |
| F-39 (A3) | "please forget my band" with the model down: `OSError` out of `handle_user_turn`, the user's turn failed and nothing was deleted | Deletion depended on the resolver call; no failure handling | Deletion is code (no model); the suggestion call is wrapped (`LLMError` → no suggestion). `test_forget_turn_survives_model_failure`, `test_deletion_needs_no_model_call`, `test_suggestion_failure_keeps_the_deletion` |
| F-40 (A4) | Same conversation delivered twice concurrently: 2 model calls (and a race on the writes) | check-then-act on `processed_conversations` | Atomic `Store.claim` (`INSERT OR IGNORE`, rowcount) before the model call. `test_concurrent_ingest_of_same_conversation_writes_once`, `test_duplicate_ingest_is_idempotent` |
| F-41 (A5) | Invalid model JSON: conversation stored nothing **and** was marked processed; a retry was skipped forever | Invalid output was converted to an empty result | `llm_json` raises `LLMError`; ingest releases its claim and re-raises, so the conversation is retried. `test_malformed_output_is_retryable` |
| F-42 (A6) | One non-object item in `memories` (`"just a string"`) aborted the whole ingest (`AttributeError`) | No shape check on model items | Items without a string `text` and an int `source_message_idx` are dropped as `malformed`, the rest proceed. `test_malformed_items_are_dropped_not_fatal` |
| F-43 (A8) | A proposal made at the end of one chat was confirmed by "yes, a pasta recipe please" opening the next chat: the gig was deleted | `pending_deletions` had no conversation binding | Proposal stores its conversation id; `take_pending` returns it only in that conversation and always clears it. `test_yes_in_another_conversation_confirms_nothing` |
| F-44 | "how do I forget my ex" was a deletion intent; only the resolver LLM said no | Intent regex is high-recall by design | With the resolver removed, `QUESTION_RE` rejects questions about forgetting. Residual risk in ADR-20. `test_question_about_forgetting_deletes_nothing` |
| F-45 | "never forget that I'm vegetarian" deleted the vegetarian memory; "my grandma is starting to forget everything" deleted every memory | Intent was "contains forget and is not a question" | Request grammar: verb in imperative position, scoped "everything" (ADR-21). `test_not_a_deletion_request`, `test_misreading_everything_cannot_wipe_the_store` |
| F-46 | "forget it, let's talk about something else" deleted memories sharing words with the previous message | "forget that" was treated as a named topic | Previous message is only suppressed; matching saved memories are asked about (ADR-21). `test_forget_that_blocks_the_message_and_only_asks_about_saved_memories` |
| F-47 | Forget turn waited up to 30 s for the optional suggestion call | Suggestion ran inside `handle_user_turn` | `suggest_related` after the reply, asked next turn (ADR-21). `test_deletion_with_model_offline_is_within_budget` |
| F-48 | Worker killed after claiming: conversation marked processed forever, nothing stored; killed mid-write: half stored | Claim had no expiry; per-row commits | Leased claims, one transaction with the done mark (ADR-22). `tests/test_crash.py` |
| F-49 | HMAC key stored in the same SQLite file as the tombstones it protects | Key generated into `meta` on first open | Key from env/file, only a check value stored, fail closed (ADR-23). `test_key_lives_outside_the_database_and_survives_restart` |

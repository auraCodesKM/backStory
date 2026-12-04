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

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

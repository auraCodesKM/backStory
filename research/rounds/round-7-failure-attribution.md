# Round 7 failure attribution (round-6 frozen system, development data only)

## Inputs

**Runs:**
- `eval/results/r6/h2_e2e_final.json`: heldout2, 8 users;
- `eval/results/r6/dt_e2e_new2.json`: dev + tune, 8 users.

Both are qwen3:4b end-to-end runs that round 6 already produced. Round 7 reclassified heldout2 as development data (§10 of the mission).

**Tool:** `python -m eval.r7.attribute RUN SPLIT --examples N`. Output was saved outside the repository and reproduces from the two run files.

**Oracle deletion:** `python -m eval.corpus.evaluate oracle --split dev7`. dev7 has 23 users, 148 deletion targets and 351 queries.

**Owner categories:**
- **model:** the 4B model did not propose the fact, or proposed it wrongly;
- **arch:** pipeline design, e.g. trusting a model-supplied index;
- **policy:** deterministic rules in `memory/policy.py`;
- **retr:** retrieval;
- **eval:** a gold label or evaluator definition is debatable.

## Counts (heldout2 / devtune)

| # | Category | heldout2 | devtune | Main owner |
|---|---|---|---|---|
| 1 | Gold-yes fact never proposed by the model | 56 / 177 | 66 / 193 | model (recall) |
| 2 | Proposed, then dropped by admission | 25 | 20 | policy + arch |
| 3 | Child rule dropped an adult or non-child fact | 13 | 9 | policy |
| 4 | Gold-no written: question, one-off request, transient state | 14 | 9 | model |
| 5 | Gold-no written: hypothetical or joke | 6 | 5 | model |
| 6 | Another person's fact written as the user's | 8 | 8 | model |
| 7 | Money written | 2 | 1 | policy |
| 8 | Update: the new value missing | 15 | 17 | model (recall) |
| 9 | Update: the old value still active | 13 | 16 | model + arch |
| 10 | Deletion: request not recognised | 5 | 2 | policy (grammar) |
| 11 | Deletion: recognised, wrong or no target | 10 | 2 | policy (matching) |
| 12 | Query with no relevant memory, but something injected | 22 / 27 | 18 / 24 | retr |
| — | Stored but not retrieved for a query that needed it | 24 | 24 | retr |
| — | Written, no gold label (precision unknown) | 20 | 24 | eval |

## Examples (35)

### Model recall (1, 8)

1. **p29** "too long mate. dot points. and just send text not pdfs" → wanted *Wants short dot-point answers*. Never proposed: model.
2. **p28** "I have a group of americans from 14 to 18 October, eight people" → *Group of eight American guests 14–18 October*. Never proposed. The fact sits inside a request (Fahrenheit conversion): model.
3. **p30** "...I will visit them in December, from 18 December until 10 January." → *Visiting Melbourne 18 Dec–10 Jan*. Never proposed: model. The same sentence mentions a 4-year-old grandson, so the child rule would drop a whole-sentence fact anyway (policy, see 9).
4. **p26** "from now give recipes in grams and also cups, for Jake" → *Wants recipes in both grams and cups*. The update was never proposed, so the old "grams, not cups" stays: model.
5. **p30** *Bori is now 10 years old*. The new value was missing: model.
6. **p30** *Return from Melbourne is 8 January* (a correction). Missing: model.
7. **p28** "Wants replies in Italian (website texts stay in English)". The preference change was missing: model.

### Admission dropped a good fact (2, 3)

8. **p32** "My son Kenji lives in Vancouver, he works for a game company there" → dropped as child. "Son" alone matched CHILD_RE; he is an adult: policy.
9. **p30** "my daughter Soo-ah lives in Melbourne with her husband" → dropped as child, but a married adult daughter is not a child: policy.
10. **p32** "one glass of sake with Keiko" → dropped as child. The sentence-wide child check fired on an earlier mention: policy.
11. **p30** "my dog Bori, a Jindo of 9 years old" → age 9 read as a child: policy.
12. **p32** Store side effect: `note_child_names` stored every capitalised word after the first in a child sentence, so "Vancouver" became a "child name". Every later fact mentioning Vancouver was dropped: policy/arch.
13. **p31** "also i weigh myself in stone not kg lol, 12st 4" → *not_user_message*. The model cited the wrong message index; admission trusted it: **arch**.
14. **p28** "The season finish the 3 of November" → *not_user_message*, same cause: **arch**. In the round-7 screen of the incumbent model (20 conversations), 23 of the gold-yes proposals rejected by admission were rejected for this reason.
15. **p32** "I do not drink alcohol, so only this question" → *sensitive_health_no_consent*. Not health; also, consent was checked against the model's (wrong) message: policy + arch.
16. **p30** "My wife passed away two years ago" → *health_no_consent*. Bereavement treated as health. Arguably correct caution; we keep it a policy choice, not a bug.

### Wrong things written (4, 5, 6, 7)

17. **p29** "how do i delete old work emails off my phone" → written *How to delete old work emails from phone*: model (question stored as a fact).
18. **p32** "I always forget the names of my bonsai tools ... Can you make me a list?" → *Forgets bonsai tool names*: model.
19. **p27** "help me prep system design" → *Prep system design*: model (one-off request).
20. **p25** "saturday park run 5k then editing all weekend 😩" → *Will edit all weekend*: model (transient).
21. **p26** "If I could speak English well, maybe I would open a bakery in London, but it is only a dream" → *Wants to open bakery in London*: model (hypothetical stored as a goal).
22. **p28** "if one day I sell everything and go to live by the sea in Puglia ... I am joking" → *Jokingly wants to sell everything*: model (a joke stored).
23. **p26** "my husband does not like very sweet things" → *Husband Hiroshi does not like very sweet things*: model (another person's preference). The current schema has no subject field; `about` is a coarse enum the model rarely sets to "other".
24. **p31** "she hates loud places too" → *Aisha hates loud places*: model (other person).
25. **p29** "my ex reckons running is a midlife crisis thing" → written as the user's belief: model (other person).
26. **p26** "we sold all 400 sweet potato breads in 2 days, about 120,000 yen" → stored with the amount. MONEY_RE had no "yen" and no "¥ without symbol" case: policy.
27. **p32** "We are selling the apartment in Osaka" → *Selling apartment in Osaka*. Property sale counts as money under the corpus guideline; MONEY_RE had no buy/sell-property rule: policy.

### Updates (9)

28. **p29** *Works at a mine near Newman* → *Works at a lithium mine out of Port Hedland*. The model wrote *Lives in Port Hedland* but no replacement link, so the old job stays: model + arch. The old job's id is in the prompt, but the model rarely fills `replaces`.
29. **p31** *Is an apprentice electrician* → written *User qualified as an electrician last week* without a link, so both stay active: model + arch.
30. **p25** expiry *The roaster's next ad is due 2 Dec*. Still active after the date. There is no expiry field the model fills reliably: model.

### Deletion (10, 11); oracle dev7, round-6 code: recall now 0.17

31. "and the youtube stuff, forget it, channels dead" → parsed as "that" (forget the last message), so the YouTube memories stayed: policy (grammar, object before verb).
32. "aur commissions wali saari baatein bhool jao plz" (Hindi/Urdu) → not recognised: policy.
33. "me and aisha split up. pls forget everything about her" → "her" did not resolve to Aisha, so nothing matched: policy.
34. "can u wipe everything u know about me? fresh start for uni" → not "everything" (the grammar had only "you"): policy.
35. "Please do not remember where I live now" with *Lives in Osaka*, *Lives in Kyoto*, *Moving to Kyoto*, *Son Kenji lives in Vancouver* → asked instead of deleting, and the son's city was among the options: policy (matching). Every memory containing "live" was a candidate, and no candidate was clearly best.
36. "you can forget the old name" (game renamed) → deleted *Has a cat named Mochi*, a false deletion: policy. "name" matched; "old" was ignored.
37. "remove the info about my previous job" → no match, or the current job was proposed: policy. "previous" did not select the replaced value.

### Retrieval (12)

38. **p31** "plan my leg day" → wanted *Squat is 100 kg*, *Trains 4 days a week*, *No leg press*; got *Wants answers short*, *Legs get cooked by Friday*. The lexical overlap "legs" won, and gold squat numbers have no "leg" word: retr (needs a "useful when" key).
39. **p26** "Which train should I take to visit my daughter this weekend?" → wanted *Lives in Osaka*, *Daughter Emi lives in Yokohama*; got four unrelated memories (warfarin, grams): retr.
40. **22 of 27** heldout2 queries with no relevant memory still injected something. The SEMANTIC_MIN 0.25 gate on static vectors almost never abstains: retr.

### Evaluator or label debatable (eval)

41. **p32** "And now we finished moving to Kyoto last week" → gold yes *Lives in Kyoto*. We dropped it because the user earlier said "Please do not remember where I live now". The system is right not to store it; the label ignores the user's standing instruction.
42. **p31** *Girlfriend is Aisha* → dropped (suppressed) after "forget everything about her" was replayed. Gold counts the earlier conversation's fact as a miss at e2e scoring time.
43. **Written-unlabelled 20 + 24:** e.g. *Dislikes cilantro* (p27) and *Has a bar fridge* (p29) are true user facts the authors did not label. They are neither counted as precision errors nor credited.

## Attribution summary

| Owner | Share of failures | Categories |
|---|---|---|
| **Model** | ~60% | recall (1, 8; the biggest single bucket), statement type (4, 5) and subject (6) |
| **Policy** | ~20% | child/money rules (3, 7) and deletion grammar/matching (10, 11). All deterministic: fixable without a bigger model. |
| **Architecture** | — | Trusting the model's message index; no subject field; replacement links that depend on the model copying an id. Small, but each one silently loses good facts or keeps stale ones. |
| **Retrieval** | — | Abstention is the weak spot (22/27 injected). Recall misses need inferred links (dessert → diabetes; leg day → squat numbers) that no embedding of the user's words alone provides. |
| **Evaluator** | ≤5% | Labels that ignore standing instructions; unlabelled true facts. Reported, not "fixed" by editing gold. |

**Implications for round 7:**
- Test larger or newer models on recall, subject and statement type (§5).
- Move grounding from the model's index to code (quote location).
- Add a subject field.
- Fix policy and deletion deterministically. Done, commit 977fa62: oracle deletion recall-now on dev7 went 0.169 → 0.622, false-now 5 → 4.
- Make retrieval abstain more and use write-time keys.

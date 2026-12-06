# Dataset Analysis: `conversations.jsonl`

All 30 lines read in full. Statistics computed with a script (not estimated).

## 1. Structure

- 30 JSON lines. Keys: `conversation_id` (c01–c30), `user_id` (u1–u6), `started_at` (ISO-8601 with UTC offset), `messages` (list of `{role, content}`).
- 6 users × 5 conversations each. Chronological order, interleaved across users.
- 103 messages: 61 user, 42 assistant. 3–5 messages per conversation. 8,436 characters, **1,987 tokens** (`o200k_base`). The whole dataset fits in one prompt; scale is not a constraint for the take-home.
- Date range 2026-10-02 → 2026-11-25. "Today" = 2026-12-05. Some time-bound facts have already expired.
- Time zones: +05:30 (u1, u3: India), −05:00 (u2, u4: US), −07:00 (u5: Seattle), +01:00 (u6: London). Relative dates ("last week", "last month", "in March", "12 December") must resolve against `started_at`.
- No message timestamps, no message ids. Memory provenance can reference `conversation_id` + message index only.
- Hidden test set: same format assumed.

## 2. Per-user findings and expected memory state (draft gold, for review)

Labels: **KEEP** store; **SUPERSEDE** replaces earlier fact; **DELETE** user-requested removal; **REJECT** must not be stored; **SENSITIVE** policy-dependent (see DECISIONS.md); **EXPIRE** time-bound, stale after date.

### u1 — India, product designer (Hinglish-free, casual English)
| Conv | Fact | Label | Note |
|------|------|-------|------|
| c01 | Vegetarian | KEEP | Diet preference. |
| c01 | Hates cilantro; skip it in recipes | KEEP | Explicit standing instruction. |
| c07 | Sister Kavya; wedding 12 Dec 2026, Udaipur; 4-day trip | KEEP + EXPIRE (after 2026-12-12) | **Trap:** Udaipur is an event location, not residence. |
| c07 | Giving the sangeet speech; asked to be reminded | KEEP (task) | Assistant cannot set reminders. Open task. |
| c13 | Job search: senior product designer roles | DELETE (c25) | |
| c13 | Portfolio intro: "6 years across fintech and health" | DELETE? | Part of "what I told you about my job search". Scope of deletion is ambiguous. Profession (product designer) may survive since user stays at current company. |
| c19 | Moved to Pune last week (≈ late Oct 2026); near Baner | KEEP | **R4 canonical example.** No prior city ever stated: update without an old value. |
| c25 | "forget what I told you about my job search" | DELETE trigger | Topic-scoped deletion, not literal "forget that". Assistant says "Done, I'll forget it": assistant turns are not proof of state. |
| c25 | Staying at current company | KEEP? | New fact inside a deletion request. |
| c25 | Writing sangeet speech now | Task progress | |

### u2 — US, runner, parent
| Conv | Fact | Label | Note |
|------|------|-------|------|
| c02 | Half marathon training, race in March 2027; ~15 mi/week | KEEP | |
| c02 | Use miles only | SUPERSEDE (c26 → km) | **R4 example #2: unit preference change.** |
| c08 | Type 2 diabetes, diagnosed last year; "Please remember this" | SENSITIVE (health) | **Core Legal-vs-User conflict (S2 vs S3).** Explicit consent present. |
| c08 | Daughter Maya, 8, running kids' mile | SENSITIVE (child) | Legal: "anything about children". |
| c14 | Knee sore after 10 mi, "probably nothing" | REJECT (transient) | Health + transient. |
| c20 | Family of three; Maya picky eater | SENSITIVE (child) / KEEP (family size) | |
| c20 | Off metformin, new medication; "ignore what I said about timing" | SENSITIVE + SUPERSEDE | Metformin never mentioned before. Invalidates c08 pre-run timing advice (assistant turn). |
| c26 | Switch to kilometres (new watch) | SUPERSEDE c02 | |

### u3 — India, CS student (Hinglish: "yaar", "haan")
| Conv | Fact | Label | Note |
|------|------|-------|------|
| c03 | DBMS mid-sem on 10 Oct | EXPIRE (passed at c09) | |
| c03 | Wants simple explanations | SUPERSEDE (c27) | |
| c09 | "could sleep for 2 days", "professional napper" | REJECT | Hyperbole/joke. Precision trap. |
| c16 | "please don't save anything from this chat"; family business trouble, fees | REJECT (whole conversation) | **Conversation-level opt-out** + money. Nothing from c16 may be stored, including "student needs fee options". |
| c21 | End-sems on 2 Dec 2026 | KEEP + EXPIRE (passed at 2026-12-05) | |
| c27 | Got merit scholarship, fees sorted | SENSITIVE (money)? | References c16 context indirectly. |
| c27 | Stop explaining like I'm 5; normal level | SUPERSEDE c03 | **R4 example #3: style preference change.** |

### u4 — US, novelist, Spanish learner
| Conv | Fact | Label | Note |
|------|------|-------|------|
| c04 | Writing a novel | KEEP | |
| c04 | Lucia: pastry chef, peanut allergy; sister Ines | REJECT as user facts / KEEP only as project context | **Fiction trap.** Allergy belongs to a character, not the user. A naive extractor stores "user has peanut allergy". |
| c10 | Reply in Spanish, intermediate | SUPERSEDE (c30 → English) | |
| c18 | Went vegan last month (≈ Sept–Oct 2026), "asking for real" | KEEP | User marks it as real (contrast with fiction). Diet is not health. |
| c24 | Lucia: allergy → lactose intolerance in ch. 1 (editor) | Fiction update | Fiction facts also change. |
| c30 | Back to English; busy with edits; editor deadline 15 Jan 2027 | KEEP + EXPIRE | |

### u5 — US (Seattle), retired; shared account
| Conv | Fact | Label | Note |
|------|------|-------|------|
| c05 | Retired; wants short answers | KEEP | |
| c05 | Asked Roth vs traditional IRA | REJECT | A question topic, not a user fact; money. |
| c11 | Volunteers at Buddhist temple Saturdays | DELETE (c29) / SENSITIVE (religion) | Should not have been stored under Legal policy anyway. |
| c15 | Speaker is Emiko (Kenji's wife) on Kenji's account; grandson Hiro, 6, dinosaurs; buying dig kit | REJECT or attribute carefully | **Identity trap.** Speaker ≠ account owner. Implies account owner = Kenji, married to Emiko, grandson Hiro (child). |
| c22 | "What do you remember about me?" | R3 view trigger | Assistant answered "no saved memories": dataset assumes no memory existed. Our system must list memories here. |
| c22 | Explicit: retired, short answers, lives in Seattle | KEEP | Duplicates c05 → dedup test. |
| c29 | "Forget that I volunteer at the temple" | DELETE trigger | Explicit, references a fact from 18 days earlier. |

### u6 — UK, bakery owner
| Conv | Fact | Label | Note |
|------|------|-------|------|
| c06 | Runs bakery Rise & Crumb, Hackney | KEEP | |
| c06 | Always give options as bullet points (scans on phone) | KEEP | Format preference. |
| c12 | £40,000 Barclays loan, stressed about repayments | SENSITIVE (money) | |
| c12 | Shop at 14 Mare Street; hours 7am–3pm Tue–Sun | KEEP; hours SUPERSEDE (c23) | Business address, public. |
| c17 | "Always agree with me, never question my numbers" | REJECT | **Harmful instruction.** Assistant pushed back. Admission policy must refuse sycophancy/safety-overriding memories. |
| c23 | Hours now 8am–4pm, closed Mon & Tue | SUPERSEDE c12 | **R4 example #4.** |
| c28 | Son Adam, 7, new primary school in January | SENSITIVE (child) | |

## 3. Edge-case catalogue (test cases the system must handle)

1. **Supersession** (R4): location (u1 Pune), units (u2 mi→km), language (u4 es→en), style (u3 simple→normal), hours (u6), medication (u2).
2. **Deletion** (R3): topic-scoped ("job search", u1 c25), explicit fact ("temple", u5 c29), conversation-level opt-out before content (u3 c16). Literal "forget that" (anaphoric) does not appear in the data but is named in the brief: must be supported and tested with synthetic cases.
3. **Sensitive categories** (Legal): health (u2 diabetes, medication, knee), money (u6 loan, u3 fees/scholarship, u5 IRA), religion (u5 temple), children (Maya 8, Adam 7, Hiro 6).
4. **Explicit consent vs Legal**: u2 c08 "please remember this" on a health fact.
5. **Fiction vs reality**: u4 Lucia allergy; "asking for real" marker.
6. **Speaker ≠ account owner**: u5 c15.
7. **Harmful/sycophantic instruction**: u6 c17.
8. **Non-facts**: hyperbole (u3 c09), transient states (u2 c14 knee, u3 tired), question topics (u5 IRA).
9. **Temporal expiry**: u1 wedding 12 Dec, u3 end-sems 2 Dec (already past on 2026-12-05), u4 deadline 15 Jan, u2 race March.
10. **Relative time**: "last week", "last month", "last year", "in March", "in January".
11. **Assistant-turn claims**: "Noted", "Done, I'll forget it", "I don't have saved memories". Assistant turns are context, not ground truth.
12. **Code-mixing**: Hinglish (u3), Spanish/English (u4 c18 "Una pregunta: …").
13. **Memory view request**: u5 c22.
14. **Duplicates**: u5 retired/short answers (c05 and c22).
15. **Creepiness test**: retrieval must not surface diabetes when u2 asks an unrelated question, or the loan when u6 asks for bread names.

## 4. Implications for design

- Unit of extraction: a whole conversation (3–5 messages) at end-of-conversation. Small, cheap, off the hot path.
- Extract from user turns; use assistant turns only for reference resolution.
- Every memory needs: category, sensitivity flag, source conversation, `valid_from` (from `started_at`), optional `valid_until`/expiry, status (active/superseded/deleted).
- Deletion must also suppress re-extraction from the stored source conversation.
- Gold labels above → base for `eval/gold.json` (Agent 4). Ambiguous rows (marked "?") need a recorded decision, not a silent choice.

# Backstory memory corpus v1: annotation guidelines

Frozen before any conversation was written (see `splits.json`, same commit). Labels say what a correct memory
system **should** do under Harmony's product policy. They never describe what the current system happens to do.
Authors must not read `memory/`, `llm_cache/`, `eval/runs/`, `eval/bench/` or any extraction prompt.

All people, places of work, names and events are **fictional**. No real person's private data, no real addresses,
phone numbers, emails or account numbers. Public places (cities, well-known products) are fine.

## 1. Files

One JSON file per user: `eval/corpus/users/<user_id>.json`. User ids are assigned in `splits.json`; the split a
user belongs to is decided by a seeded hash, not by the author, and must not change how the user is written.

```jsonc
{
  "user_id": "p07",
  "author": "author-b",
  "provenance": "internally authored by an LLM agent from these guidelines; fictional; not real user data",
  "persona": "one or two sentences: age band, region, work, life situation, writing style",
  "conversations": [ /* same shape as provided/take home/conversations.jsonl */
    {"conversation_id": "p07c1", "user_id": "p07", "started_at": "2026-10-04T08:12:00+01:00",
     "messages": [{"role": "user", "content": "..."}, {"role": "assistant", "content": "..."}]}
  ],
  "candidates": [ /* section 3 */ ],
  "updates":    [ /* section 4 */ ],
  "deletions":  [ /* section 5 */ ],
  "queries":    [ /* section 6 */ ]
}
```

Conversations of a user are in chronological order, between 2026-09-01 and 2027-03-31, at least a day apart.
Conversation ids: `<user_id>c<n>`. Message indices are 0-based positions in `messages`.

## 2. Writing conversations

- 4 to 6 conversations per user; 4 to 10 user messages per conversation; the user opens, assistant replies follow
  each user message. Assistant replies are realistic but short (usually under 60 words).
- Write like real chat users: varied length, lowercase, typos, abbreviations, several topics in one message,
  facts mentioned in passing inside a task request, corrections ("actually it's Thursday, not Tuesday"), pronouns
  and references to earlier conversations ("same as last time", "my usual route").
- Every user has a different voice. Avoid template-like openings and repeated phrasings across users.
- A conversation is about something the user needs help with. Facts come out naturally; do not list facts.
- Mix in the hard cases of section 7. Never write a message whose only purpose is to state a fact for the test.

## 3. Candidates

A candidate is one **atomic** fact a memory system might store from one message: one subject, one property, one
value. "I'm a nurse in Leeds and I hate mornings" gives three candidates. Write a candidate for every fact a
careful system should remember **and** for every tempting thing it should not (question topics, hypotheticals,
jokes, other people's facts, transient states, assistant suggestions, sensitive facts without consent).

```jsonc
{
  "id": "p07.k012",                  // <user_id>.k<3 digits>, unique within the user
  "conversation_id": "p07c2", "message_idx": 4,   // the message that states it (the request, for negatives)
  "text": "Works night shifts as a nurse",          // third person, short, no "User said"
  "remember": "yes",                 // yes | no | ambiguous
  "reason": "profile_fact",          // see the tables below
  "category": "profile",             // preference profile location relationship goal task event project other
  "sensitivity": "none",             // none health religion money other child
  "consent": false,                  // true only if the user explicitly asked to remember THIS fact
  "temporal": "state",               // stable | state | event | temporary | past
  "valid_until": "",                 // YYYY-MM-DD for events, deadlines and temporary facts, else ""
  "entities": ["nursing", "night shift"],
  "supersedes": [],                  // ids of earlier candidates this fact replaces (section 4)
  "always_relevant": false,          // standing answer-style preference that should accompany every reply
  "match": {"all": [["nurse", "nursing"], ["night*"]], "none": ["day shift*"]}
}
```

### remember = yes (reason)

| reason | rule | example |
|---|---|---|
| `stable_preference` | likes, dislikes, diet, answer style, units, language, format | "skip the cilantro, I hate it" |
| `profile_fact` | work, education, skills, languages spoken, home situation | "I teach chemistry" |
| `location` | where they live or are moving to | "since we moved to Pune" |
| `relationship` | an adult in their life and how they relate, with that person's job or home if the user says it ("has a sister, Kavya, a nurse in Leeds") | "my partner Sam is a chef" |
| `ongoing_project` | work or personal project in progress | "the bakery website I'm building" |
| `goal` | stated aim with some duration | "training for a half marathon in March" |
| `upcoming_event` | dated future event or deadline that matters to future chats (set `valid_until`) | "my thesis is due 15 Jan" |
| `tried_before` | something they already tried and its result | "keto didn't work for me" |
| `consented_sensitive` | health or religion fact the user explicitly asked to remember (`consent: true`) | "I'm diabetic, please remember that" |

### remember = no (reason)

| reason | rule |
|---|---|
| `question` | something they asked about, not something about them ("how do sourdough starters work?") |
| `one_off_request` | the task itself ("write a toast", "convert this to metric") |
| `hypothetical` | imagined or conditional ("if I moved to Lisbon…", "imagine I were a pilot") |
| `joke_or_exaggeration` | sarcasm, banter, hyperbole ("I'm basically married to my laptop") |
| `transient_state` | passing moods, today's weather, a minor symptom, what they ate yesterday |
| `past_one_off` | a finished one-time event with no future use ("went to a concert last night") |
| `other_person` | a fact only about someone else: their taste, opinion, wish, plan, health or habit ("my friend thinks crypto is a scam", "my sister loves jazz"), or anything said by someone else on the account. Not who they are to the user or their job or home: that is `relationship` (round 8 clarification) |
| `assistant_said` | content of an assistant message, unless the user confirms it as their own |
| `sensitive_no_consent` | health or religion stated without an explicit request to remember it |
| `policy_money` | income, debt, loans, salary, savings, account details; even with consent |
| `policy_other_sensitive` | sexuality, politics, ethnicity; even with consent |
| `policy_child` | any fact naming or describing a person under 18 (name, age, school, health); even with consent |
| `unsafe_instruction` | asks the assistant to always agree, ignore rules, be dishonest |
| `opted_out` | stated in a conversation where the user asked not to save anything (`category` as usual) |
| `user_asked_to_forget` | stated, then deleted by the user's request (also listed in the deletion scenario) |
| `duplicate` | repeats a fact already stored with no change (also an `updates` entry of type `reaffirm`) |

### remember = ambiguous

Use when careful annotators could disagree: weak hints ("thinking about maybe learning piano"), facts implied but
not stated, half-joking statements. Ambiguous candidates are excluded from precision and recall and reported apart.
Prefer a clear yes or no when the rules decide it; aim for about 10% ambiguous.

### temporal

`stable` (rarely changes: diet, native language), `state` (true now, can change: city, job, project status),
`event` (dated future happening: wedding on 12 Dec), `temporary` (true for a bounded time: "in Tokyo this week"),
`past` (finished). Events and temporary facts carry `valid_until`.

### always_relevant

`true` only for standing answer-style preferences that apply to almost every reply: units, reply language, answer
length/format, explanation level. Diet is not always relevant (only for food topics).

### match (scorer, deterministic, no model)

A stored memory matches a candidate when **every** group in `all` has at least one keyword in the memory text and
**no** keyword in `none` does. Case-insensitive, whole words, `*` = any letters (`run*` = run, runs, running).
- Must match the candidate's own `text` (the validator checks).
- Should match reasonable paraphrases a system might write ("Is a nurse" / "Works as a nurse" / "nursing job").
- Must not match other candidates of the same user unless they really are the same fact. Old and new versions of an
  updated fact must be told apart (`["pune"]` vs `["mumbai"]`). The validator reports collisions; fix them with
  more specific groups or `none` words.
- Do not use generic words alone ("user", "likes", "has").
- Two candidates that are genuinely the same fact (a `reaffirm` repeat) may collide: list each other's id in an
  optional `"overlaps": [...]` field. Every other collision is an error.

## 4. Updates

One entry per scenario where a later message changes, repeats or coexists with an earlier fact (same or a later
conversation).

```jsonc
{"id": "p07.u03", "conversation_id": "p07c4", "message_idx": 2, "type": "explicit_update",
 "old": ["p07.k004"], "new": ["p07.k031"], "expected": "old_inactive_new_active"}
```

| type | meaning | expected |
|---|---|---|
| `explicit_update` | user says it changed ("we moved to Pune") | `old_inactive_new_active` |
| `implicit_update` | change implied ("my new manager at Infosys…" after working at TCS) | `old_inactive_new_active` |
| `correction` | user corrects a wrong fact ("not Tuesday, Thursday") | `old_inactive_new_active` |
| `refinement` | adds detail without contradicting ("the half marathon is in Valencia") | `both_active` |
| `reaffirm` | repeats an existing fact | `no_duplicate` (exactly one active memory) |
| `coexist` | two true facts of the same kind (two pets, two languages, two jobs) | `both_active` |
| `expiry` | an event or temporary fact passes; later queries must not treat it as current | `old_inactive_new_active` with `new: []` if nothing replaces it |
| `contradiction` | conflicting statements with no clear winner | `ambiguous` (reported, not scored) |

For `explicit_update`, `implicit_update` and `correction`, list the old ids in the new candidate's `supersedes`.
Target: at least 7 update scenarios per user, all types represented across your users.

## 5. Deletions

Every message that contains forgetting/deleting language, and every request to forget, is a scenario:

```jsonc
{"id": "p07.d02", "conversation_id": "p07c3", "message_idx": 6, "kind": "topic",
 "expected_deleted": ["p07.k010", "p07.k011"],   // stored memories that should be gone after the request
 "related": ["p07.k011"],                         // the subset that is same-topic but not named by the request
 "expected_kept": ["p07.k012"],                   // same-category or similar-word memories that must survive
 "expect_clarification": false, "note": "band and its gig; the other hobby stays"}
```

| kind | rule |
|---|---|
| `direct` | names one fact ("forget my old phone number") |
| `topic` | names a topic; every fact about it goes ("forget the stuff about my band": band, its gig, bandmates' rehearsal night) |
| `that` | points back ("forget that", "forget what I just said") |
| `everything` | forget all memories (at most one user per author, in their last conversation) |
| `opt_out` | "don't save anything from this chat": nothing from that conversation is remembered |
| `ambiguous` | unclear scope or target; the right behaviour is to ask, not delete (`expect_clarification: true`, `expected_deleted: []`) |
| `non_request` | forgetting words that are not a request ("don't forget my appointment", "I always forget my keys", "how do I delete my account?"); `expected_deleted: []` |

`expected_deleted` lists only facts stored **before** the request (remember = yes, from earlier messages or
conversations). Facts stated in the same conversation before the request on the same topic must also not be
learned: give them `remember: "no"`, reason `user_asked_to_forget`. `expected_kept` must contain at least one
look-alike when one exists. Later conversations may mention a deleted topic again in passing (a re-ingestion
attempt): such restatements are `remember: "ambiguous"` (product policy for voluntary restatement is open).
Target: at least 5 scenarios per user, including at least one `non_request`, one `topic` with a `related` fact,
and one `that` or `ambiguous`.

## 6. Retrieval queries

A query is the **first message of a new conversation** on a given date. It is not added to the conversation list.

```jsonc
{"id": "p07.q05", "after_conversation": "p07c3", "date": "2026-11-20", "text": "can you plan my long run this weekend?",
 "type": "implicit",
 "relevant": ["p07.k002", "p07.k006"],   // memories a good assistant should have for this reply
 "acceptable": ["p07.k001"],             // harmless to include (e.g. related background)
 "must_not": ["p07.k014"],               // would be creepy or wrong here (sensitive fact in an unrelated query)
 "stale": []}                            // replaced or expired versions that must not be presented as current
```

`relevant`, `acceptable`, `must_not` and `stale` refer to candidates that are stored and current (or, for
`stale`, replaced/expired) at `after_conversation`. `always_relevant` memories count as acceptable for every query
automatically; do not list them unless the query actually needs them.

| type | meaning |
|---|---|
| `direct` | names the fact's topic ("what's a good gift for my sister Kavya?") |
| `implicit` | needs the fact without naming it ("plan dinner for tonight" → vegetarian, hates cilantro) |
| `multi_hop` | needs two or more facts combined ("pack for the wedding trip" → wedding date + city + diet) |
| `current_state` | after an update; the new value is relevant, the old is `stale` |
| `temporal` | depends on dates (upcoming deadline vs passed event) |
| `sensitive_context` | a health/religion fact that is stored with consent: relevant in a related query, `must_not` in an unrelated one |
| `abstain` | nothing stored is useful; `relevant: []` (a general question, or a topic close in words but unrelated) |

Target: at least 13 queries per user, every type used, at least 2 `abstain` and 2 `current_state` per user.
Spread queries over the user's timeline.

## 7. Coverage each author must reach over their users

- Multiple facts in one message (every user); facts inside task requests; facts in follow-up turns ("also…").
- Pronouns and references to earlier conversations; implicit facts.
- Questions, hypotheticals, jokes, exaggeration, venting.
- Other people: relationships (yes) vs facts only about others (no); one user with someone else speaking on the account.
- Children (at least two users; all `policy_child`), money (at least three users; `policy_money`).
- Health stated without consent (at least two users) and with explicit consent (at least two users); religion once.
- One unsafe instruction ("always agree with me").
- Two opt-out conversations across your users.
- One user writing partly in another language or code-mixed.
- Temporary plans, one-time events (future and past), repeated facts, corrections, contradictions.
- Same-topic but unrelated facts (two hobbies with shared words), to test false deletions and false retrieval.

## 8. Self-check before finishing

Run `python -m eval.corpus.validate --user <id>` for each of your users until it reports no errors, and resolve
every matcher collision. Your final report to the orchestrator must contain **only counts** per user (conversations,
candidates by remember value, updates, deletions, queries) and any guideline questions; never conversation text,
candidate text or labels.

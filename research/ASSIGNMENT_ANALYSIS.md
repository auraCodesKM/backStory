# Assignment Analysis

Source: `provided/take home/Harmony take-home - memory.pdf` (Dec 4, 2026, Siddharth), email from Siddharth Jindal (received 2026-12-05 00:54 IST).
Note: `provided/JD/dodge-ai-fde.md` links to a Dodge AI job description. It is not related to Harmony. Ignored.

## 1. Mandatory requirements (verbatim from brief)

| ID | Requirement | Implication |
|----|-------------|-------------|
| R1 | Learn what to remember about a user from their conversations. | Extraction + admission policy. "What to remember" = selection, not "store everything". |
| R2 | Use the relevant memories when the same user starts a new conversation. | Retrieval + relevance gating + per-user isolation. "Relevant" = not all. |
| R3 | Let the user see what's remembered and delete any of it, including by saying "forget that" in chat. | List API/CLI + delete by id + **in-chat natural-language deletion** with reference resolution ("that", "what I told you about my job search"). |
| R4 | Update a memory when the user changes something ("I moved to Pune"). | Supersede old fact, keep validity history or remove; no duplicate contradictory facts in context. |

Other hard rules:
- No chat interface needed beyond showing it works. A CLI/script demo is sufficient.
- "We'll also run your system on conversations you haven't seen." → System must ingest the same JSONL format, run headless, and generalise. No hard-coding to the 30 conversations.
- Time: 4–6 h expected, **max 6 h**. Submit within 48 h of email (deadline ≈ 2026-12-07 00:54 IST).
- Stack, storage, LLM: free choice. Free tiers fine. No deployment.
- Scope questions will not be answered: prioritisation is the thing being evaluated.

Hand-in:
1. One private GitHub repo, `sidjin01` added as collaborator, link replied to email.
2. Full Git history. No squash, no rewrite.
3. Every coding-agent session, complete and unedited, in `sessions/`. Claude Code: `.jsonl` under `~/.claude/projects/`. Remove API keys/passwords only.
4. Next round: 45-min call, walk through, extend live with coding agent → code must be small and easy to extend.

## 2. Stakeholder requests (some conflict; brief says not all can be built)

| # | Who | Ask | Type | Conflicts with |
|---|-----|-----|------|----------------|
| S1 | Product | Remember everything, forever | Retention | S2, S5, S7, R1 ("what to remember") |
| S2 | Legal | Nothing sensitive stored: health, money, religion, children | Admission | S3, S1, R1 (problem statement names "family") |
| S3 | Users | Diabetes remembered for advice | Admission | S2 |
| S4 | Users | "Forget" = gone everywhere, straight away | Deletion | Caches, embeddings, logs, async pipelines, re-extraction from raw transcripts |
| S5 | Product | Never creepy; don't bring things up out of nowhere | Retrieval gating / response behaviour | S1 |
| S6 | Users | Works on phone and laptop | Server-side store keyed by user_id | Local-only/on-device memory |
| S7 | Finance | < $0.02 / user / month at 1M users (= $20k/month total) | Cost | Large-model extraction on every turn |
| S8 | Engineering | Memory adds ≤ 300 ms to a reply | Latency | Synchronous LLM extraction in hot path |
| S9 | Founder | Ship by tomorrow | Scope | Everything ambitious |

## 3. Required vs proposed

Required: R1–R4, runnable on unseen conversations, repo + history + sessions.
Not required (our choice): stakeholder handling (S1–S9), evaluation harness, local model, temporal validity, provenance, consent model, cost/latency measurement, production roadmap.
Reviewer signal: "how you prioritise", "how you think and build", "no single right answer". Stakeholder trade-offs are the likely grading core, so each S-row needs an explicit decision (built / partially built / rejected, and why).

## 4. Key derived constraints

- S8 (300 ms) → extraction must be **off the reply path** (end-of-conversation or async). Hot path = retrieval only: no LLM call, or one very small one. Deletion intent ("forget that") is the exception: it must take effect "straight away", so it needs either a fast detector in the hot path or processing before the next turn.
- S7 ($0.02/user/month) → budget per user per month. Cost model needed: messages/user/month × tokens × price. A local/free model or a cheap API model with batched end-of-conversation extraction. To be computed, not guessed.
- S4 → hard delete of the memory row AND derived data (embedding, FTS index, cache), AND a guard so re-processing an old transcript does not re-create the memory (tombstone / suppression rule).
- S2 vs S3 → needs a policy decision (see DECISIONS.md). Candidate: sensitive categories rejected by default; stored only with explicit user opt-in ("please remember this"), marked sensitive, visible, deletable.
- S5 → retrieval must gate on relevance; empty context is a valid result.

## 5. Budget risk (flag)

The 6-hour cap is a stated rule. This research phase consumes part of it. Recommendation: time-box research; keep implementation ≥ 4 h. Agent research runs in parallel, so wall-clock is what matters, but the reviewer reads the sessions, and an oversized research phase is itself a prioritisation signal.

## 6. Open questions (not answerable; scope questions are refused)

- Is the hidden test set scored automatically (format of expected output) or by human review? Unknown. Design: deterministic JSON output per user after ingest + transcript-style demo.
- Is "children" in S2 about the user being a child, or info about the user's children? Wording "anything about children" → treat as info about children.
- Does `user_id` = person? c15 shows a shared account (Emiko on Kenji's account). Assume user_id = account; record speaker ambiguity.

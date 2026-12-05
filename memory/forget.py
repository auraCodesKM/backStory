"""Hot path for one user turn: view, opt-out, deletion, confirmation, retrieval (ADR-04, ADR-08, ADR-20).

Deletion is decided by code alone (`apply`), the same way on the live turn and at ingest, with no model
call. A normal turn makes no model call either. The only model call here is an optional suggestion of
same-topic memories after a deletion: it can only propose, the user must confirm, and if the model is
down or slow the turn goes on without it. "Done" is reported from the ids the database deleted.
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any

from memory import llm
from memory.store import STOPWORDS, Memory, RetrievalMode, Store, format_context

OPT_OUT_RE = re.compile(r"\b(don'?t|do not|please don'?t|never) (save|store|remember|keep|record) "
                        r"(anything|any of (this|it)|this|that|it)\b|\boff the record\b", re.I)
VIEW_RE = re.compile(r"\bwhat (do|did) you (remember|know|have (saved|stored))\b|\b(show|list) (me )?(my|your) memor", re.I)
# "remove the onions from that recipe" is not a memory request (review H3): delete/remove need a memory-ish object.
FORGET_RE = re.compile(r"\b(forget|erase|unsave|stop remembering|wipe|bhool\w*|olvid\w*|borra\w*)\b|"
                       r"\b(delete|remove)\s+(that|it|this|what i|everything|all|my|the (fact|memory|memories|note))\b", re.I)
# A question about forgetting is not a request to the assistant ("how do I forget my ex"). Was the resolver's job.
QUESTION_RE = re.compile(r"\bhow (do|can|could|should|would|did) (i|we|people|one|you) (ever )?"
                         r"(forget|erase|wipe|stop remembering)\b|\bhow to (forget|erase|stop remembering)\b", re.I)
# "forget that" / "delete it" points at the user's previous message; "forget that I live in Leeds" does not.
THAT_RE = re.compile(r"\b(forget|delete|erase|remove|scratch|ignore) (that|it|this|what i (just )?(said|told you|wrote))\b"
                     r"(?!\s+(i|i'?m|my|me|we|the|a|about)\b)", re.I)
# "forget everything about my health stuff" is scoped, not everything (synthetic s15).
EVERYTHING_RE = re.compile(r"\b(everything|all of it|it all|all my data|all (my |your )?memories)\b"
                           r"(?!\s+(about|regarding|related to|to do with|on|from)\s+(?!me\b))", re.I)

# Answer to "should I also forget these related memories?" (F-31). Anything else cancels the proposal.
CONFIRM_RE = re.compile(r"^\W*(yes|yeah|yep|yup|sure|ok(ay)?|please do|do it|go ahead|confirm\w*|"
                        r"(delete|forget|remove) (them|those|these|both|all( of them)?|it))\b", re.I)
DENY_RE = re.compile(r"^\W*(no|nope|nah|don'?t|keep (them|those|it))\b", re.I)

# Review M1: "I'd prefer..." overlapped every "Prefers ..." memory.
GENERIC = set("""prefer prefers preferred like likes liked want wants wanted love loves need needs user uses use
used thing things stuff told said remember forget delete remove please also really always never""".split())
# A topic word in the request covers memories of that sensitivity ("forget my health stuff" -> diabetes; s15).
TOPIC_RE = {"health": re.compile(r"\b(health\w*|medical|medic\w*|condition|illness)\b", re.I),
            "religion": re.compile(r"\b(relig\w*|faith|spiritual)\b", re.I)}


def detect_intent(text: str) -> str | None:
    if VIEW_RE.search(text):
        return "view"
    if OPT_OUT_RE.search(text):
        return "opt_out"
    if FORGET_RE.search(text) and not QUESTION_RE.search(text):
        return "forget"
    return None


def wants_forget(text: str) -> bool:
    """A deletion request, alone or with an opt-out ("forget my address and don't save anything")."""
    return detect_intent(text) in ("forget", "opt_out") and bool(FORGET_RE.search(text))


def _stems(t: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 2 and w not in STOPWORDS and w not in GENERIC}


def _overlap(m: Memory | None, evidence: str) -> bool:
    """G2: a memory is named by the evidence if they share a content-word stem, or by a category word."""
    if m is None:
        return False
    if m.sensitivity in TOPIC_RE and TOPIC_RE[m.sensitivity].search(evidence):
        return True
    return bool(_stems(m.text + " " + m.tags) & _stems(evidence))


@dataclass
class Deletion:
    deleted_ids: list[int] = field(default_factory=list)
    suppressed_idxs: list[int] = field(default_factory=list)
    gone: list[Memory] = field(default_factory=list)


def apply(store: Store, conversation_id: str, messages: list[dict[str, str]]) -> Deletion:
    """Resolve and execute the deletion request in messages[-1]. Code only: same input, same result.

    - "forget everything (about me)": every memory, every conversation already learned from, and what the
      user said earlier in this conversation.
    - "forget that" / "delete it": the user's previous message. Memories matching it are deleted and it is
      never learned from.
    - otherwise: every memory sharing a content word with the request, and every earlier user message of
      this conversation that does (not learned yet, so blocked instead).
    The request message itself is never a memory source.
    """
    text = messages[-1]["content"]
    earlier = [(i, m["content"]) for i, m in enumerate(messages[:-1]) if m["role"] == "user"]
    d = Deletion()
    if EVERYTHING_RE.search(text):
        d.deleted_ids = store.delete_all()
        d.suppressed_idxs = [i for i, _ in earlier]     # A1: not just past conversations, this one too
    else:
        if THAT_RE.search(text) and earlier:
            evidence = earlier[-1][1] + " " + text
            d.suppressed_idxs = [earlier[-1][0]]
        else:
            evidence = text
            d.suppressed_idxs = [i for i, c in earlier if _stems(c) & _stems(text)]
        # ponytail: linear scan, 18 ms p95 at 3,000 memories (eval/latency.py); FTS prefilter if stores grow 10x
        d.gone = [m for m in store.list() if _overlap(m, evidence)]
        d.deleted_ids = store.delete([m.id for m in d.gone])
    for i in d.suppressed_idxs:
        store.suppress(conversation_id, i)
    store.suppress(conversation_id, len(messages) - 1)
    return d


# Per-memory yes/no: qwen3:4b returned an empty list for "which ids are related" but judges items one by one
# (eval/deletion_eval.py, dev split; research/DELETION_RESOLUTION.md).
RELATED_SYSTEM = """The user asked to forget something and the memories under Deleted are gone. For EACH remaining memory decide: is it part of the same topic, so the user would expect it forgotten too? Same topic: an event, plan, milestone, tool or appointment of the deleted thing (a band's gig, a job's review, a project's launch, a trip's flight). Not same topic: another thing of the same kind (another city, another hobby), general preferences, facts that only share a word.
Return JSON only."""

RELATED_SCHEMA: dict[str, Any] = {
    "type": "object", "required": ["memories"],
    "properties": {"memories": {"type": "array", "items": {
        "type": "object", "required": ["id", "same_topic"],
        "properties": {"id": {"type": "integer"}, "same_topic": {"type": "boolean"}}}}}}
RELATED_TIMEOUT_S = 30   # a suggestion is not worth a longer wait on the user's turn


def related_candidates(store: Store, request: str, deleted: list[Memory], model: str) -> list[int]:
    """Memories to PROPOSE (never delete) after a topic deletion. Restrict-only guards in code."""
    remaining = {m.id: m for m in store.list()}
    if not deleted or not remaining:
        return []
    prompt = ("Request: " + request + "\nDeleted:\n" + "\n".join(f"  {m.text}" for m in deleted) +
              "\nRemaining:\n" + "\n".join(f"  id={m.id}: {m.text}" for m in remaining.values()))
    parsed, _ = llm.llm_json(RELATED_SYSTEM, prompt, RELATED_SCHEMA, model, timeout=RELATED_TIMEOUT_S)
    items = parsed.get("memories")
    same = [x.get("id") for x in items if isinstance(x, dict) and x.get("same_topic") is True] \
        if isinstance(items, list) else []
    ids = [i for i in dict.fromkeys(same) if i in remaining]   # only this user's live ids
    # A category request ("forget my health information") is resolved by category, not by topic similarity:
    # propose only memories of that category, never fitness or diet facts that sit near it.
    cats = [c for c, rx in TOPIC_RE.items() if rx.search(request)]
    return [i for i in ids if remaining[i].sensitivity in cats] if cats else ids


@dataclass
class TurnResult:
    deleted_ids: list[int] = field(default_factory=list)
    suppressed_idxs: list[int] = field(default_factory=list)
    proposed_ids: list[int] = field(default_factory=list)
    opted_out: bool = False
    retrieved: list[Memory] = field(default_factory=list)
    context: str = ""
    memory_ms: float = 0.0   # our code: SQL, regexes, deletion
    model_ms: float = 0.0    # the optional suggestion call, reported separately


def handle_user_turn(conn: sqlite3.Connection, user_id: str, conversation_id: str, messages: list[dict[str, str]],
                     *, now: str, model: str | None = None, mode: RetrievalMode = "two_tier",
                     related: bool = True) -> TurnResult:
    """`messages` = this conversation so far; the last one is the new user message."""
    t0 = time.perf_counter()
    store = Store(conn, user_id)
    text = messages[-1]["content"]
    res = TurnResult()
    pending = store.take_pending(conversation_id)
    if pending:   # the previous turn of this conversation proposed related memories; this turn answers
        if CONFIRM_RE.search(text):
            res.deleted_ids = store.delete(pending)
            res.context = f"Tell the user these memories are now deleted: {', '.join(f'm{i}' for i in res.deleted_ids)}."
            res.memory_ms = (time.perf_counter() - t0) * 1000
            return res
        if DENY_RE.search(text):
            res.context = "Tell the user the related memories were kept."
            res.memory_ms = (time.perf_counter() - t0) * 1000
            return res
    intent = detect_intent(text)
    if intent == "opt_out":
        store.suppress(conversation_id)
        res.opted_out = True
    if wants_forget(text):
        d = apply(store, conversation_id, messages)
        res.deleted_ids, res.suppressed_idxs = d.deleted_ids, d.suppressed_idxs
        if related and d.gone:   # F-31: same-topic memories are proposed, deleted only after the user confirms
            m0 = time.perf_counter()
            try:
                res.proposed_ids = related_candidates(store, text, d.gone, model or llm.DEFAULT_MODEL)
            except llm.LLMError:
                res.proposed_ids = []   # a suggestion only: a model failure never blocks or changes the deletion
            res.model_ms = (time.perf_counter() - m0) * 1000
            store.propose_deletion(res.proposed_ids, conversation_id)
    if intent == "view":   # R3: "what do you remember about me?" -> show everything, with ids
        res.retrieved = store.list()
        res.context = "The user asked what you remember. List these memories with their ids and say they can delete any:\n" + \
            "\n".join(f"- [m{m.id}] {m.text}" for m in res.retrieved) if res.retrieved else \
            "The user asked what you remember. Nothing is stored about them."
        res.memory_ms = (time.perf_counter() - t0) * 1000
        return res
    res.retrieved = store.retrieve(text, now, mode)
    res.context = format_context(res.retrieved)
    if res.proposed_ids:
        res.context += ("\nThe user asked to forget something. Tell them it is deleted, then ask whether to also forget "
                        "these related memories (yes/no):\n" +
                        "\n".join(f"- [m{m.id}] {m.text}" for m in store.list() if m.id in res.proposed_ids))
    res.memory_ms = (time.perf_counter() - t0) * 1000 - res.model_ms
    return res

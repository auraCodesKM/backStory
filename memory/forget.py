"""Hot path for one user turn: deletion intent, opt-out, retrieval (ADR-04, ADR-08).

Normal turns make no LLM call. A turn that matches the deletion regex makes one
resolver call (documented exception to the 300 ms budget). "Done" is reported
from the ids the database actually deleted, never from the model.
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any

from memory.store import Memory, RetrievalMode, Store, format_context

OPT_OUT_RE = re.compile(r"\b(don'?t|do not|please don'?t|never) (save|store|remember|keep|record) "
                        r"(anything|any of (this|it)|this|that|it)\b|\boff the record\b", re.I)
# High recall on purpose: the resolver may answer "nothing to delete".
VIEW_RE = re.compile(r"\bwhat (do|did) you (remember|know|have (saved|stored))\b|\b(show|list) (me )?(my|your) memor", re.I)
# "remove the onions from that recipe" is not a memory request (review H3): delete/remove need a memory-ish object.
FORGET_RE = re.compile(r"\b(forget|erase|unsave|stop remembering|wipe|bhool\w*|olvid\w*|borra\w*)\b|"
                       r"\b(delete|remove)\s+(that|it|this|what i|everything|all|my|the (fact|memory|memories|note))\b", re.I)
# "forget everything about my health stuff" is scoped, not everything (synthetic s15).
EVERYTHING_RE = re.compile(r"\b(everything|all of it|it all|all my data|all (my |your )?memories)\b"
                           r"(?!\s+(about|regarding|related to|to do with|on|from)\s+(?!me\b))", re.I)


# Answer to "should I also forget these related memories?" (F-31). Anything else cancels the proposal.
CONFIRM_RE = re.compile(r"^\W*(yes|yeah|yep|yup|sure|ok(ay)?|please do|do it|go ahead|confirm\w*|"
                        r"(delete|forget|remove) (them|those|these|both|all( of them)?|it))\b", re.I)
DENY_RE = re.compile(r"^\W*(no|nope|nah|don'?t|keep (them|those|it))\b", re.I)


def detect_intent(text: str) -> str | None:
    if VIEW_RE.search(text):
        return "view"
    if OPT_OUT_RE.search(text):
        return "opt_out"
    if FORGET_RE.search(text):
        return "forget"
    return None


RESOLVER_SYSTEM = """The user may be asking the assistant to forget something. Decide exactly what.
- delete_ids: ids of existing memories the request covers (all facts on that topic). Empty if none match.
- suppress_message_idxs: indexes of earlier user messages IN THIS conversation whose content the user wants forgotten (e.g. "forget that" right after stating something).
- forget_everything: true only if the user asks to forget everything about them.
- is_deletion_request: false if the words are not a request to the assistant to forget (e.g. "how do I forget my ex", "remove the onions").
Return JSON only."""

RESOLVER_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["is_deletion_request", "forget_everything", "delete_ids", "suppress_message_idxs"],
    "properties": {"is_deletion_request": {"type": "boolean"}, "forget_everything": {"type": "boolean"},
                   "delete_ids": {"type": "array", "items": {"type": "integer"}},
                   "suppress_message_idxs": {"type": "array", "items": {"type": "integer"}}},
}


# Per-memory yes/no: qwen3:4b returned an empty list for "which ids are related" but judges items one by one
# (eval/deletion_eval.py, dev split; research/DELETION_RESOLUTION.md).
RELATED_SYSTEM = """The user asked to forget something and the memories under Deleted are gone. For EACH remaining memory decide: is it part of the same topic, so the user would expect it forgotten too? Same topic: an event, plan, milestone, tool or appointment of the deleted thing (a band's gig, a job's review, a project's launch, a trip's flight). Not same topic: another thing of the same kind (another city, another hobby), general preferences, facts that only share a word.
Return JSON only."""

RELATED_SCHEMA: dict[str, Any] = {
    "type": "object", "required": ["memories"],
    "properties": {"memories": {"type": "array", "items": {
        "type": "object", "required": ["id", "same_topic"],
        "properties": {"id": {"type": "integer"}, "same_topic": {"type": "boolean"}}}}}}


def related_candidates(store: Store, request: str, deleted: list[Memory], unverified: list[int],
                       model: str) -> list[int]:
    """Memories to PROPOSE (never delete) after a topic deletion: the resolver's targets that failed the
    lexical check, plus a second local call that names same-topic memories. Restrict-only guards in code."""
    from memory.extract import TOPIC_RE, llm_json
    remaining = {m.id: m for m in store.list()}
    if not deleted or not remaining:
        return []
    prompt = ("Request: " + request + "\nDeleted:\n" + "\n".join(f"  {m.text}" for m in deleted) +
              "\nRemaining:\n" + "\n".join(f"  id={m.id}: {m.text}" for m in remaining.values()))
    parsed, _ = llm_json(RELATED_SYSTEM, prompt, RELATED_SCHEMA, model)
    same = [x.get("id") for x in parsed.get("memories", []) if isinstance(x, dict) and x.get("same_topic") is True]
    ids = [i for i in dict.fromkeys(list(unverified) + same) if i in remaining]
    # A category request ("forget my health information") is resolved by category, not by topic similarity:
    # propose only memories of that category, never fitness or diet facts that sit near it.
    cats = [c for c, rx in TOPIC_RE.items() if rx.search(request)]
    if cats:
        ids = [i for i in ids if remaining[i].sensitivity in cats]
    return ids


@dataclass
class TurnResult:
    deleted_ids: list[int] = field(default_factory=list)
    suppressed_idxs: list[int] = field(default_factory=list)
    proposed_ids: list[int] = field(default_factory=list)
    opted_out: bool = False
    retrieved: list[Memory] = field(default_factory=list)
    context: str = ""
    memory_ms: float = 0.0
    resolver_ms: float = 0.0


def handle_user_turn(conn: sqlite3.Connection, user_id: str, conversation_id: str, messages: list[dict[str, str]],
                     *, now: str, model: str | None = None, mode: RetrievalMode = "two_tier",
                     related: bool = True) -> TurnResult:
    """`messages` = this conversation so far; the last one is the new user message."""
    from memory.extract import DEFAULT_MODEL, _overlap, llm_json   # local import: extract imports this module

    t0 = time.perf_counter()
    store = Store(conn, user_id)
    text = messages[-1]["content"]
    res = TurnResult()
    pending = store.pending_deletion()
    if pending:   # the previous turn proposed related memories; this turn answers yes/no (or moves on)
        store.clear_pending()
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
    if intent == "forget" or (intent == "opt_out" and FORGET_RE.search(text)):
        active = store.list()
        prompt = ("Existing memories:\n" + ("\n".join(f"  id={m.id}: {m.text}" for m in active) or "  (none)") +
                  "\n\nConversation so far:\n" +
                  "\n".join(f"  [{i}] {m['role']}: {m['content']}" for i, m in enumerate(messages)))
        r0 = time.perf_counter()
        parsed, _ = llm_json(RESOLVER_SYSTEM, prompt, RESOLVER_SCHEMA, model or DEFAULT_MODEL)
        res.resolver_ms = (time.perf_counter() - r0) * 1000
        if parsed.get("is_deletion_request"):
            ids = {m.id for m in active}
            if parsed.get("forget_everything") and EVERYTHING_RE.search(text):
                res.deleted_ids = store.delete_all()
            else:
                # G2: a target must share a content word with the request or the user's recent messages.
                # Only the request and the user message right before it ("forget that" = the last thing said).
                # Eval: a 5-message window let "forget that, I'm just venting" delete unrelated memories.
                users = [m["content"] for m in messages if m["role"] == "user"]
                evidence = " ".join(users[-2:])
                proposed = [i for i in parsed.get("delete_ids", []) if i in ids]
                verified = [i for i in proposed if _overlap(store.get(i), evidence)]
                gone = [m for m in active if m.id in verified]
                res.deleted_ids = store.delete(verified)
                if related:   # F-31: same-topic memories are proposed, deleted only after the user confirms
                    res.proposed_ids = related_candidates(store, text, gone, [i for i in proposed if i not in verified],
                                                          model or DEFAULT_MODEL)
                    store.propose_deletion(res.proposed_ids)
            user_idxs = {i for i, m in enumerate(messages[:-1]) if m["role"] == "user"}
            for i in parsed.get("suppress_message_idxs", []):
                if i in user_idxs:
                    store.suppress(conversation_id, i)
                    res.suppressed_idxs.append(i)
            store.suppress(conversation_id, len(messages) - 1)   # the request itself is never a memory source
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
    res.memory_ms = (time.perf_counter() - t0) * 1000 - res.resolver_ms
    return res

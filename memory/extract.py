"""One model call per finished conversation: propose candidate facts about the user. Off the reply path.

Round 7 (ADR-28): evidence-grounded single pass. Each item names its subject, quotes the user's words, states its
tense and whether it changes an existing memory. Code, not the model, finds the source message: the user message
holding at least 80% of the quote's words. The model only proposes; memory.ingest applies policy.admit to every
item and writes through Store.add.
"""
from __future__ import annotations

import re
from typing import Any

from memory import llm
from memory.store import Memory

SYSTEM = """You maintain long-term memory about ONE person: the user who wrote the [user] messages. Extract facts about that user that will still help in a conversation weeks from now.

Go through the user messages one at a time, sentence by sentence. A single message often holds several facts ("retired in 2023, the boat is a 6-metre kaiki with an old outboard I service myself" -> retired in 2023; owns a 6-metre kaiki; services its outboard himself); give each its own item. Facts mentioned in passing inside a request count ("i'm a nurse so nights are hard - plan my meals" -> works as a nurse). Dated plans count ("moving day is the 24th"). A correction ("sorry, the 12th, not the 14th") is an update: write the full corrected fact.

Keep: home, work, studies, skills and tools, what they own and use, routines, schedules, likes, dislikes, diet, goals, plans with dates, how they want answers (language, units, length, format), and any change to these.
People in the user's life: one item per person saying who they are to the user, with their job or where they live if the user said it ("Has a boyfriend, Minh, a tour guide", "Has a sister, Wanjiru, in Nairobi"). Anything else about that person (their tastes, opinions, health, habits, plans) is about them, not the user: its subject is that person.
Skip: what they ask the assistant to do, questions, hypotheticals and maybes, jokes and exaggeration, moods or one-off states, and anything only the assistant said. Returning no items is correct when the conversation holds no lasting fact about the user.

For each item:
- subject: "user" if the fact is about the user (including who someone is to them); otherwise who it is about ("girlfriend Aisha", "son Kenji"); "we" if it is about a group including the user whose own part is not clear.
- fact: short third-person sentence with the subject left out for the user ("Lives in Pune", "Dislikes cilantro"); for others, name them ("Son Kenji lives in Vancouver"). Resolve relative dates with the conversation date.
- quote: the user's exact words that state it (copy 3 to 12 words from that message).
- msg: index of that user message.
- tense: "current", "past" (no longer true), "future" (a plan or scheduled event), or "uncertain" (maybe, might, if, joking).
- change: "new"; "update" if it replaces an existing memory (moved, new job, switched tool, corrected value); "ended" if it says an existing memory is no longer true without a new value.
- replaces: for update or ended, the id of the existing memory; else -1.
- attribute: what the fact is the value of, in two to four lowercase words ("home city", "distance units", "job", "diet", "half marathon date"); two facts with the same attribute cannot both be true at once.
- topic: one or two lowercase words someone would use to ask about it (job, home, diet, family, band, exam, running, language).
- child: true if it concerns anyone under 18.
- sensitive: "health", "religion", "money", "other" (sexuality, politics, ethnicity) or "none".
- forgotten: true if the user later in this conversation asked not to keep it.
- standing: true only for an instruction on how to answer.
- until: YYYY-MM-DD after which it stops being true (event date, deadline), else "".
Return JSON only."""

SCHEMA: dict[str, Any] = {"type": "object", "required": ["memories"], "properties": {"memories": {
    "type": "array", "items": {
        "type": "object",
        "required": ["subject", "fact", "quote", "msg", "tense", "change", "replaces", "attribute", "topic", "child",
                     "sensitive", "forgotten", "standing", "until"],
        "properties": {"subject": {"type": "string"}, "fact": {"type": "string"}, "quote": {"type": "string"},
                       "msg": {"type": "integer"},
                       "tense": {"type": "string", "enum": ["current", "past", "future", "uncertain"]},
                       "change": {"type": "string", "enum": ["new", "update", "ended"]},
                       "replaces": {"type": "integer"}, "attribute": {"type": "string"},
                       "topic": {"type": "string"}, "child": {"type": "boolean"},
                       "sensitive": {"type": "string", "enum": ["none", "health", "religion", "money", "other"]},
                       "forgotten": {"type": "boolean"}, "standing": {"type": "boolean"},
                       "until": {"type": "string"}}}}}}

AT_LEAST_ONE: dict[str, Any] = {**SCHEMA, "properties": {"memories": {**SCHEMA["properties"]["memories"], "minItems": 1}}}
FIRST_PERSON_RE = re.compile(r"\b(i|i'm|im|i've|ive|i'd|my|me|mine)\b", re.I)
_W = re.compile(r"\w+", re.U)
USER = {"user", "me", "i", "myself", "the user", "self"}
GROUP = {"we", "us", "our", "group", "the family", "family", "we (the user and others)"}


def prompt(conv: dict[str, Any], existing: list[Memory]) -> str:
    mems = "\n".join(f"  id={m.id}" + (f" ({m.attribute})" if m.attribute else "") + f": {m.text}"
                     for m in existing) or "  (none)"
    msgs = "\n".join(f"  [{i}] {m['role']}: {m['content']}" for i, m in enumerate(conv["messages"]))
    return f"Conversation date: {conv['started_at']}\nExisting memories for this user:\n{mems}\n\nConversation:\n{msgs}"


def locate(quote: str, msgs: list[dict[str, str]], hint: int) -> int:
    """Index of the user message the quote comes from (>= 80% of its words), else -1. The model's own index is often
    wrong (round-7 screen: 23 good facts cited an assistant message), so it only breaks ties."""
    q = _W.findall(quote.lower())
    best = max(((sum(w in set(_W.findall(m["content"].lower())) for w in q) / len(q) if q else 0.0, -abs(i - hint), i)
                for i, m in enumerate(msgs) if m["role"] == "user"), default=(0.0, 0, -1))
    return best[2] if best[0] >= 0.8 else -1


def propose(conv: dict[str, Any], existing: list[Memory], model: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Candidate items {text, topic, msg, about, child, sensitive, forgotten, standing, replaces, until, quote};
    malformed ones are dropped. about is "ungrounded" when the quote is in no user message, "other" for someone
    else's fact, "hypothetical" for an uncertain one: admit() rejects all three. Raises llm.LLMError on failure."""
    parsed, meta = llm.llm_json(SYSTEM, prompt(conv, existing), SCHEMA, model)
    if not parsed.get("memories") and any(m["role"] == "user" and FIRST_PERSON_RE.search(m["content"])
                                          for m in conv["messages"]):
        # Qwen3-4B-Instruct-2507 sometimes closes the list at once ("[]", 9 tokens) on a conversation full of facts.
        # One retry that must return an item; its items face the same grounding and admission as any other.
        parsed, meta2 = llm.llm_json(SYSTEM, prompt(conv, existing), AT_LEAST_ONE, model)
        meta = {**meta2, "latency_ms": meta["latency_ms"] + meta2["latency_ms"],
                "output_tokens": meta.get("output_tokens", 0) + meta2.get("output_tokens", 0)}
    raw = parsed.get("memories")
    items = []
    for m in raw if isinstance(raw, list) else []:
        if not (isinstance(m, dict) and isinstance(m.get("fact"), str) and type(m.get("msg")) is int):
            continue
        quote = str(m.get("quote") or "")
        idx = locate(quote, conv["messages"], m["msg"])
        subject = str(m.get("subject", "")).strip().lower()
        about = "user" if subject in USER else "group" if subject in GROUP else "other"
        about = "hypothetical" if m.get("tense") == "uncertain" else about
        text = re.sub(r"^(the )?user('s)?\s+", "", m["fact"].strip(), flags=re.I)   # "User is vegetarian"
        items.append({"text": text[:1].upper() + text[1:], "topic": str(m.get("topic") or ""), "msg": idx,
                      "about": about if idx >= 0 else "ungrounded", "quote": quote,
                      "child": m.get("child") is True, "sensitive": m.get("sensitive", "none"),
                      "forgotten": m.get("forgotten") is True, "standing": m.get("standing") is True,
                      "replaces": m["replaces"] if type(m.get("replaces")) is int and m.get("change") != "new" else -1,
                      "change": str(m.get("change") or "new"),
                      "attribute": " ".join(str(m.get("attribute") or "").lower().split())[:60],
                      "until": str(m.get("until") or "")})
    return items, meta

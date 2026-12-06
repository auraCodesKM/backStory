"""Extraction variants for round-7 screening. A0 = production memory/extract.py (round 6).

E  single pass, evidence-grounded: every item names its subject, quotes the user's words, states its tense and
   whether it changes an existing memory. Code then rejects items whose quote is not in the cited user message,
   whose subject is not the user, or whose tense is hypothetical/uncertain.
"""
from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any

from memory import extract, llm
from memory.store import Memory, stems

E_SYSTEM = """You maintain long-term memory about ONE person: the user who wrote the [user] messages. Extract facts about that user that will still help in a conversation weeks from now.

Read the user messages one at a time. A message often holds several facts; give each its own item. Facts mentioned in passing inside a request count ("i'm a nurse so nights are hard - plan my meals" -> works as a nurse).

Keep: home, work, studies, skills and tools, relationships (who the people in their life are to them), routines, schedules, likes, dislikes, diet, goals, plans with dates, how they want answers (language, units, length, format), and any change to these.
Skip: what they ask the assistant to do, questions, hypotheticals and maybes, jokes and exaggeration, moods or one-off states, and anything only the assistant said.

For each item:
- subject: "user" if the fact is about the user; otherwise who it is about ("girlfriend Aisha", "son Kenji").
- fact: short third-person sentence with the subject left out for the user ("Lives in Pune", "Dislikes cilantro"); for others, name them ("Son Kenji lives in Vancouver"). Resolve relative dates with the conversation date.
- quote: the user's exact words that state it (copy 3 to 12 words from that message).
- msg: index of that user message.
- tense: "current", "past" (no longer true), "future" (a plan or scheduled event), or "uncertain" (maybe, might, if, joking).
- change: "new"; "update" if it replaces an existing memory (moved, new job, switched tool, corrected value); "ended" if it says an existing memory is no longer true without a new value.
- replaces: for update or ended, the id of the existing memory; else -1.
- topic: 2 to 5 lowercase words for the situations where this fact matters, not only its own words ("Has type 2 diabetes" -> "health, food, dessert, restaurant"; "Squat is 100 kg" -> "gym, leg day, strength").
- child: true if it concerns anyone under 18.
- sensitive: "health", "religion", "money", "other" (sexuality, politics, ethnicity) or "none".
- forgotten: true if the user later in this conversation asked not to keep it.
- standing: true only for an instruction on how to answer.
- until: YYYY-MM-DD after which it stops being true (event date, deadline), else "".
Return JSON only."""

E_SCHEMA: dict[str, Any] = {"type": "object", "required": ["memories"], "properties": {"memories": {
    "type": "array", "items": {
        "type": "object",
        "required": ["subject", "fact", "quote", "msg", "tense", "change", "replaces", "topic", "child", "sensitive",
                     "forgotten", "standing", "until"],
        "properties": {"subject": {"type": "string"}, "fact": {"type": "string"}, "quote": {"type": "string"},
                       "msg": {"type": "integer"},
                       "tense": {"type": "string", "enum": ["current", "past", "future", "uncertain"]},
                       "change": {"type": "string", "enum": ["new", "update", "ended"]},
                       "replaces": {"type": "integer"}, "topic": {"type": "string"}, "child": {"type": "boolean"},
                       "sensitive": {"type": "string", "enum": ["none", "health", "religion", "money", "other"]},
                       "forgotten": {"type": "boolean"}, "standing": {"type": "boolean"},
                       "until": {"type": "string"}}}}}}

_W = re.compile(r"\w+", re.U)
USER = {"user", "me", "i", "myself", "the user", "self"}


def overlap(quote: str, message: str) -> float:
    q, m = _W.findall(quote.lower()), set(_W.findall(message.lower()))
    return sum(w in m for w in q) / len(q) if q else 0.0


def locate(quote: str, msgs: list[dict], hint: int) -> int:
    """Index of the user message the quote comes from (>= 80% of its words), else -1. The model's own index is often
    wrong (screen A0: 23 positives cited an assistant message), so it only breaks ties."""
    best = max(((overlap(quote, m["content"]), -abs(i - hint), i) for i, m in enumerate(msgs) if m["role"] == "user"),
               default=(0.0, 0, -1))
    return best[2] if best[0] >= 0.8 else -1


def e_propose(conv: dict[str, Any], existing: list[Memory], model: str):
    parsed, meta = llm.llm_json(E_SYSTEM, extract.prompt(conv, existing), E_SCHEMA, model)
    msgs, items = conv["messages"], []
    for m in parsed.get("memories") or []:
        if not (isinstance(m, dict) and isinstance(m.get("fact"), str) and type(m.get("msg")) is int):
            continue
        idx = locate(str(m.get("quote") or ""), msgs, m["msg"])
        subj = str(m.get("subject", "")).strip().lower()
        about = "user" if subj in USER else "other"
        if m.get("tense") == "uncertain":
            about = "hypothetical"
        it = {"text": m["fact"].strip(), "topic": str(m.get("topic") or ""), "msg": idx, "about": about,
              "child": m.get("child") is True, "sensitive": m.get("sensitive", "none"),
              "forgotten": m.get("forgotten") is True, "standing": m.get("standing") is True,
              "replaces": m.get("replaces") if type(m.get("replaces")) is int and m.get("change") != "new" else -1,
              "until": str(m.get("until") or ""), "tense": m.get("tense"), "change": m.get("change"),
              "quote": str(m.get("quote") or ""), "grounded": idx >= 0}
        if not it["grounded"]:
            it["about"] = "ungrounded"        # admit() rejects anything not "user"/"fiction"... see screen
        items.append(it)
    return items, meta


def a1_propose(conv: dict[str, Any], existing: list[Memory], model: str):
    """A0's output (same model call, same cache), but the source message is the user message sharing the most content
    words with the fact; the model's index only breaks ties."""
    items, meta = extract.propose(conv, existing, model)
    for it in items:
        f = stems(it["text"])
        cands = [(len(f & stems(m["content"])), -abs(i - it["msg"]), i)
                 for i, m in enumerate(conv["messages"]) if m["role"] == "user"]
        it["msg"] = max(cands)[2] if cands and max(cands)[0] > 0 else it["msg"]
    return items, meta


VARIANTS = {"A1": SimpleNamespace(propose=a1_propose), "E": SimpleNamespace(propose=e_propose), "prod": SimpleNamespace(propose=extract.propose)}

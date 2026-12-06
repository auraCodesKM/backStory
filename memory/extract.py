"""One model call per finished conversation: propose candidate facts about the user. Off the reply path.

The model only proposes. memory.ingest applies policy.admit to every item and writes through Store.add.
"""
from __future__ import annotations

from typing import Any

from memory import llm
from memory.store import Memory

SYSTEM = """You build long-term memory for a chat assistant. Read the conversation and list every fact about the USER that would still be useful in a future conversation weeks from now.

Go through the user messages one by one. One message often states several facts: write each as its own item. Facts can be implied ("ugh, cilantro again" means they dislike cilantro) or spread over several messages.

Include: where they live and work, job, studies, projects, skills and tools they use, people in their life and how they relate to the user, routines and schedules, likes, dislikes, habits, goals, plans and deadlines, things they already tried, how they want answers (language, units, length, format), and changes to any of these (moved, new job, switched tool).
Exclude: questions and requests to the assistant, hypotheticals, jokes and exaggeration, passing moods or one-off states ("tired today"), and things only the assistant said.

For each item:
- fact: short third-person sentence without "User" ("Lives in Pune", "Dislikes cilantro", "Exam on 2027-01-12"). Resolve relative dates with the conversation date.
- topic: one or two lowercase words for what it is about, the words someone would use to ask about it (job, home, diet, family, band, exam, running, language).
- msg: index of the user message that states it.
- about: "user"; "other" if it is only about another person (their relation to the user is "user"); "fiction" for characters in the user's creative work; "hypothetical".
- child: true if it names or describes anyone under 18.
- sensitive: "health", "religion", "money", "other" (sexuality, politics, ethnicity) or "none".
- forgotten: true if the user later in this conversation asked to forget, delete or not keep it.
- standing: true only for an instruction on how to answer (language, units, format, length).
- replaces: id of an existing memory this fact updates or contradicts, else -1.
- until: YYYY-MM-DD after which it is no longer true (event date, deadline), else "".
Return JSON only."""

SCHEMA: dict[str, Any] = {"type": "object", "required": ["memories"], "properties": {"memories": {
    "type": "array", "items": {
        "type": "object",
        "required": ["fact", "topic", "msg", "about", "child", "sensitive", "forgotten", "standing", "replaces", "until"],
        "properties": {"fact": {"type": "string"}, "topic": {"type": "string"}, "msg": {"type": "integer"},
                       "about": {"type": "string", "enum": ["user", "other", "fiction", "hypothetical"]},
                       "child": {"type": "boolean"},
                       "sensitive": {"type": "string", "enum": ["none", "health", "religion", "money", "other"]},
                       "forgotten": {"type": "boolean"}, "standing": {"type": "boolean"},
                       "replaces": {"type": "integer"}, "until": {"type": "string"}}}}}}


def prompt(conv: dict[str, Any], existing: list[Memory]) -> str:
    mems = "\n".join(f"  id={m.id}: {m.text}" for m in existing) or "  (none)"
    msgs = "\n".join(f"  [{i}] {m['role']}: {m['content']}" for i, m in enumerate(conv["messages"]))
    return f"Conversation date: {conv['started_at']}\nExisting memories for this user:\n{mems}\n\nConversation:\n{msgs}"


def propose(conv: dict[str, Any], existing: list[Memory], model: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Candidate items {text, topic, msg, about, child, sensitive, forgotten, standing, replaces, until}; malformed ones
    are dropped. Raises llm.LLMError if the model fails (the conversation is then retried later)."""
    parsed, meta = llm.llm_json(SYSTEM, prompt(conv, existing), SCHEMA, model)
    raw = parsed.get("memories")
    items = []
    for m in raw if isinstance(raw, list) else []:
        if isinstance(m, dict) and isinstance(m.get("fact"), str) and type(m.get("msg")) is int:
            items.append({"text": m["fact"].strip(), "topic": str(m.get("topic") or ""), "msg": m["msg"], "about": m.get("about", "user"),
                          "child": m.get("child") is True, "sensitive": m.get("sensitive", "none"),
                          "forgotten": m.get("forgotten") is True, "standing": m.get("standing") is True,
                          "replaces": m.get("replaces") if type(m.get("replaces")) is int else -1,
                          "until": str(m.get("until") or "")})
    return items, meta

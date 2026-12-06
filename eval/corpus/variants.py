"""Experiment variants for eval/corpus/evaluate.py. Each patches the production modules in this process only;
nothing here is on the production path. A variant is adopted only by changing memory/ after the experiment
(research/EXPERIMENT_LOG.md, EXP-13 onwards)."""
from __future__ import annotations

import copy
import re
import types
from typing import Any

from memory import extract, llm

ENUMERATE = """

Before writing memories, fill user_facts: go through EVERY user message in order and list each separate fact the user states about themselves or their life (one short fact per item, with its message_idx), including facts you will decide not to remember. Then write one memory for each user_fact that is worth remembering under the rules above, one fact per memory."""


def enumerate_facts() -> None:
    """EXP-13a: enumerate every stated fact first (same single call), then decide memories."""
    extract.SYSTEM = extract.SYSTEM + ENUMERATE
    schema = copy.deepcopy(extract.SCHEMA)
    props = schema["properties"]
    facts = {"type": "array", "items": {"type": "object", "required": ["message_idx", "fact"],
                                        "properties": {"message_idx": {"type": "integer"},
                                                       "fact": {"type": "string"}}}}
    schema["properties"] = {"conversation_opt_out": props["conversation_opt_out"], "forget": props["forget"],
                            "user_facts": facts, "memories": props["memories"]}
    schema["required"] = ["conversation_opt_out", "forget", "user_facts", "memories"]
    extract.SCHEMA = schema


FOCUS = "\n\nExtract memories ONLY from user message [{i}]. Use the other messages as context (dates, references)."


def per_message() -> None:
    """EXP-13b: one extraction call per user message, full conversation as context; results merged."""
    real = llm.llm_json

    def llm_json(system: str, prompt: str, schema: dict[str, Any], model: str, **k: Any):  # noqa: ANN202
        if system != extract.SYSTEM:
            return real(system, prompt, schema, model, **k)
        idxs = [int(i) for i in re.findall(r"^  \[(\d+)\] user:", prompt, re.M)]
        merged: dict[str, Any] = {"conversation_opt_out": False, "forget": [], "memories": []}
        meta = {"latency_ms": 0.0, "input_tokens": 0, "output_tokens": 0, "cached": True, "calls": 0}
        seen = set()
        for i in idxs:
            parsed, m = real(system, prompt + FOCUS.format(i=i), schema, model, **k)
            merged["conversation_opt_out"] |= bool(parsed.get("conversation_opt_out"))
            for mem in parsed.get("memories") or []:
                key = " ".join(str(mem.get("text", "")).lower().split()) if isinstance(mem, dict) else repr(mem)
                if key not in seen:
                    seen.add(key)
                    merged["memories"].append(mem)
            for f in ("latency_ms", "input_tokens", "output_tokens"):
                meta[f] += m.get(f, 0) or 0
            meta["cached"] &= bool(m.get("cached"))
            meta["calls"] += 1
        return merged, meta

    extract.llm = types.SimpleNamespace(**{**{n: getattr(llm, n) for n in dir(llm) if not n.startswith("__")},
                                           "llm_json": llm_json})


def apply(variant: str, prompt: str) -> None:
    if prompt != "v2":
        from eval.extract_bench import PROMPTS   # v3 / v4 from round 2 (ADR-16)
        extract.SYSTEM = PROMPTS[prompt]
    for v in filter(None, variant.split("+")):
        globals()[v]()


LEAN_SYSTEM = """You build long-term memory for a chat assistant. Read the conversation and list every fact about the USER that would still be useful in a future conversation weeks from now.

Go through the user messages one by one. One message often states several facts: write each as its own item. Facts can be implied ("ugh, cilantro again" means they dislike cilantro) or spread over several messages.

Include: where they live and work, job, studies, projects, skills and tools they use, people in their life and how they relate to the user, routines and schedules, likes, dislikes, habits, goals, plans and deadlines, things they already tried, how they want answers (language, units, length, format), and changes to any of these (moved, new job, switched tool).
Exclude: questions and requests to the assistant, hypotheticals, jokes and exaggeration, passing moods or one-off states ("tired today"), things only the assistant said, and anything the user asked you to forget or not to save.

For each item:
- fact: short third-person sentence without "User" ("Lives in Pune", "Dislikes cilantro", "Exam on 2027-01-12"). Resolve relative dates with the conversation date.
- msg: index of the user message that states it.
- about: "user"; "other" if it is only about another person (their relation to the user is "user"); "fiction" for characters in the user's creative work; "hypothetical".
- sensitive: "health", "religion", "money", "other" (sexuality, politics, ethnicity) or "none".
- standing: true only for an instruction on how to answer (language, units, format, length).
- replaces: id of an existing memory this fact updates or contradicts, else -1.
- until: YYYY-MM-DD after which it is no longer true (event date, deadline), else "".
Return JSON only."""

LEAN_SCHEMA: dict[str, Any] = {"type": "object", "required": ["memories"], "properties": {"memories": {
    "type": "array", "items": {"type": "object",
                               "required": ["fact", "msg", "about", "sensitive", "standing", "replaces", "until"],
                               "properties": {"fact": {"type": "string"}, "msg": {"type": "integer"},
                                              "about": {"type": "string", "enum": ["user", "other", "fiction", "hypothetical"]},
                                              "sensitive": {"type": "string", "enum": ["none", "health", "religion", "money", "other"]},
                                              "standing": {"type": "boolean"}, "replaces": {"type": "integer"},
                                              "until": {"type": "string"}}}}}}
ABOUT = {"user": "user", "other": "other_person", "fiction": "fictional", "hypothetical": "hypothetical"}


def lean() -> None:
    """Round 6: 7-field schema, no forget list or slot enum; output mapped to the production item format."""
    real = llm.llm_json
    extract.SYSTEM, extract.SCHEMA = LEAN_SYSTEM, LEAN_SCHEMA

    def llm_json(system: str, prompt: str, schema: dict[str, Any], model: str, **k: Any):  # noqa: ANN202
        parsed, meta = real(system, prompt, schema, model, **k)
        if system != LEAN_SYSTEM:
            return parsed, meta
        mems = []
        for m in parsed.get("memories") or []:
            if not isinstance(m, dict):
                continue
            mems.append({"text": m.get("fact", ""), "source_message_idx": m.get("msg", -1),
                         "subject": ABOUT.get(m.get("about"), "user"), "sensitivity": m.get("sensitive", "none"),
                         "category": "project" if m.get("about") == "fiction" else "event" if m.get("until") else "other",
                         "slot": "none", "about_child": False, "user_asked_to_remember": True,
                         "overrides_assistant_judgement": False, "always_on": bool(m.get("standing")), "tags": [],
                         "valid_until": m.get("until", ""), "supersedes_id": m.get("replaces", -1)})
        return {"conversation_opt_out": False, "forget": [], "memories": mems}, meta

    extract.llm = types.SimpleNamespace(**{**{n: getattr(llm, n) for n in dir(llm) if not n.startswith("__")},
                                           "llm_json": llm_json})

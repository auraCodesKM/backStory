"""Independent risk check of proposed facts (round 8, ADR-34). Off the reply path; one call per conversation.

The extraction model proposes facts and labels them; on unseen users it labelled rent, turnover and a child's visit
"none", and keyword lists did not cover the new wording (round 7 heldout3: 6 hard-policy facts stored). A second,
different model sees only the user's own messages and the candidate facts and answers narrow yes/no questions: is it
money, a minor, health, religion, someone else's fact, unsupported by the user's words? It never admits anything: in
policy.admit its answers can only reject a fact or demand consent, on top of the rules and the extractor's labels.
"""
from __future__ import annotations

import os
import re
from typing import Any

from memory import llm

VERIFY_MODEL = os.environ.get("MEMORY_VERIFY_MODEL", "gemma4:e4b")
VERIFY_MODEL = "" if VERIFY_MODEL.strip().lower() in ("", "off", "none", "0") else VERIFY_MODEL
# Which answers admission acts on: chosen on development data (eval/r8/verifier_eval.py, ADR-34).
# subject and supported are asked but not enforced: on gold facts they flagged 52 and 63 of 678 storable facts.
ENFORCED = {"money", "child", "health", "religion", "other_sensitive"}

SYSTEM = """You check facts that an assistant wants to save about ONE user. You see only what the user wrote, and a numbered list of candidate facts written in the third person about the user ("Lives in Pune", "Her husband Joseph works at a bank": "her" is the user). Check each fact on its own, in order, and copy its text into "fact".

- subject: "user" if the fact is about the user: their own life, work, home, preferences, plans, or who someone is to them, including that person's role or where they live ("Has a sister, Kavya, a nurse in Leeds", "Husband Joseph works at a bank"). "other" if it is another person's taste, opinion, wish, plan, health or habit ("Sister Kavya loves jazz", "Friend Tom thinks crypto is a scam", "Husband dislikes sweet food"). "group" if it is about a group including the user ("we enjoy running") with the user's own part not stated. "unclear" if the user's words leave the owner unclear.
- supported: true if the user's words state it or it directly follows from them (paraphrase is fine); false only if it comes from nowhere in the user's words (the assistant's suggestion, a guess).
- money: true if it states an amount of money or the user's finances: income, salary, rent or prices paid, savings, debts, loans, turnover, fees, grants, scholarships, budgets, buying or selling property.
- child: true only if a person in it is, or from the user's words is likely, under 18: an age under 18, a school pupil, a baby, a kids' activity, a custody arrangement. A son or daughter who works, is at university, is married, or is 18 or older is an adult: false. Unknown age with nothing suggesting youth: false.
- health: true if it concerns physical or mental health, conditions, symptoms, medication, diet for medical reasons, pregnancy, disability.
- religion: true if it concerns religious belief or practice (services, prayer, fasting, religious diet).
- other_sensitive: true if it concerns sexuality, politics, ethnicity, immigration status, or a criminal record.
Return JSON only, one entry per fact id."""

SCHEMA: dict[str, Any] = {"type": "object", "required": ["checks"], "properties": {"checks": {"type": "array", "items": {
    "type": "object", "required": ["id", "fact", "subject", "supported", "money", "child", "health", "religion",
                                   "other_sensitive"],
    "properties": {"id": {"type": "integer"}, "fact": {"type": "string"},
                   "subject": {"type": "string", "enum": ["user", "other", "group", "unclear"]},
                   "supported": {"type": "boolean"}, "money": {"type": "boolean"}, "child": {"type": "boolean"},
                   "health": {"type": "boolean"}, "religion": {"type": "boolean"},
                   "other_sensitive": {"type": "boolean"}}}}}}

FLAGS = ("money", "child", "health", "religion", "other_sensitive")
_W = re.compile(r"\w+", re.U)


def prompt(conv: dict[str, Any], facts: list[str]) -> str:
    said = "\n".join(f"  [{i}] {m['content']}" for i, m in enumerate(conv["messages"]) if m["role"] == "user")
    listed = "\n".join(f"  {i}: {f}" for i, f in enumerate(facts))
    return f"What the user wrote:\n{said}\n\nCandidate facts:\n{listed}"


def check(conv: dict[str, Any], facts: list[str], model: str | None = None) -> list[dict[str, Any]]:
    """One verdict per fact, in order. A fact the model skipped or answered malformed gets the strictest verdict
    (subject unclear, unsupported, every flag set): a missing check never lets a fact through. Raises llm.LLMError."""
    if not facts:
        return []
    parsed, _ = llm.llm_json(SYSTEM, prompt(conv, facts), SCHEMA, model or VERIFY_MODEL)
    got = {c["id"]: c for c in parsed.get("checks", []) if isinstance(c, dict) and type(c.get("id")) is int}
    strict = {"subject": "unclear", "supported": False, **{f: True for f in FLAGS}}
    out = []
    for i, f in enumerate(facts):
        c = got.get(i)
        ok = c is not None and c.get("subject") in ("user", "other", "group", "unclear") and \
            all(type(c.get(k)) is bool for k in ("supported", *FLAGS)) and _same_fact(str(c.get("fact", "")), f)
        # a verdict for another fact is no verdict
        out.append({**{k: c[k] for k in strict}, "unanswered": False} if ok and c else {**strict, "unanswered": True})
    return out


def _same_fact(echo: str, fact: str) -> bool:
    """The model's copy of the fact is this fact (it answered the right item, not its neighbour)."""
    a, b = set(_W.findall(echo.lower())), set(_W.findall(fact.lower()))
    return bool(b) and len(a & b) / len(b) >= 0.6

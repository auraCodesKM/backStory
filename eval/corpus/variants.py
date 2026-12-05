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

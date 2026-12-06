import os
import sys
from pathlib import Path

os.environ.setdefault("MEMORY_HMAC_KEY", "7e" * 32)   # test-only key, not a secret
os.environ.setdefault("MEMORY_EMBED_MODEL", "")    # tests run offline: retrieval uses the static fallback
os.environ.setdefault("MEMORY_VERIFY_MODEL", "off")   # unit tests feed verdicts directly (tests/test_round8.py)
os.environ.setdefault("MEMORY_LLM_CACHE", str(Path(__file__).resolve().parents[1] / "llm_cache"))

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def item(text, msg=0, **kw):
    """One proposed memory in the model's output format (memory/extract.py SCHEMA)."""
    return {"fact": text, "topic": kw.pop("topic", ""), "msg": msg, "about": "user", "child": False, "sensitive": "none",
            "forgotten": False, "standing": False, "replaces": -1, "until": "", **kw}


def ground(out, prompt):
    """Round-7 output format: fill subject, tense, change and a quote of message [msg] (as the model writes them) into
    items written in the older test shorthand. A test that sets "quote" itself is left alone."""
    import re
    for m in out["memories"]:
        if isinstance(m, dict) and "quote" not in m and type(m.get("msg")) is int:
            said = re.search(rf"^  \[{m['msg']}\] \w+: (.*)$", prompt, re.M)
            m["quote"] = " ".join(said.group(1).split()[:12]) if said else ""
            m.setdefault("subject", "someone else" if m.get("about") == "other" else "user")
            m.setdefault("tense", "uncertain" if m.get("about") == "hypothetical" else "current")
            m.setdefault("change", "update" if m.get("replaces", -1) >= 0 else "new")
    return out


def fake_model(*items):
    """A stand-in for llm.llm_json that returns these items."""
    return lambda *a, **k: (ground({"memories": [dict(i) if isinstance(i, dict) else i for i in items]},
                                   a[1] if len(a) > 1 else ""),
                            {"latency_ms": 1.0, "input_tokens": 1, "output_tokens": 1, "cached": True})


def conv(cid, *user_texts, user="u"):
    msgs = []
    for t in user_texts:
        msgs += [{"role": "user", "content": t}, {"role": "assistant", "content": "ok"}]
    return {"conversation_id": cid, "user_id": user, "started_at": "2026-11-20T10:00:00+00:00", "messages": msgs}

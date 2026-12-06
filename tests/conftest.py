import os
import sys
from pathlib import Path

os.environ.setdefault("MEMORY_HMAC_KEY", "7e" * 32)   # test-only key, not a secret
os.environ.setdefault("MEMORY_LLM_CACHE", str(Path(__file__).resolve().parents[1] / "llm_cache"))

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def item(text, msg=0, **kw):
    """One proposed memory in the model's output format (memory/extract.py SCHEMA)."""
    return {"fact": text, "topic": kw.pop("topic", ""), "msg": msg, "about": "user", "child": False, "sensitive": "none",
            "forgotten": False, "standing": False, "replaces": -1, "until": "", **kw}


def fake_model(*items):
    """A stand-in for llm.llm_json that returns these items."""
    out = {"memories": list(items)}
    return lambda *a, **k: (out, {"latency_ms": 1.0, "input_tokens": 1, "output_tokens": 1, "cached": True})


def conv(cid, *user_texts, user="u"):
    msgs = []
    for t in user_texts:
        msgs += [{"role": "user", "content": t}, {"role": "assistant", "content": "ok"}]
    return {"conversation_id": cid, "user_id": user, "started_at": "2026-11-20T10:00:00+00:00", "messages": msgs}

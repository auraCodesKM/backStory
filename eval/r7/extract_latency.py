"""Extraction latency of one model on this machine: production extract.propose, no cache, warm model.

  python -m eval.r7.extract_latency --model qwen3:4b-instruct --users p26,p27 --out X.json

Each conversation of the given development users is extracted once with the gold memories stated before it as
"existing memories" (the same inputs as eval.r7.screen). The first call loads the model and is reported apart.
VRAM is Ollama's own figure for the loaded model (/api/ps size_vram), not the whole GPU.
"""
from __future__ import annotations

import argparse
import json
import os
import time
import urllib.request
from pathlib import Path

os.environ.pop("MEMORY_LLM_CACHE", None)   # live calls only
os.environ.setdefault("MEMORY_HMAC_KEY", "e7" * 32)
os.environ["MEMORY_EMBED_MODEL"] = "off"    # gold memories need no retrieval vectors here

from eval.corpus import corpus   # noqa: E402
from eval.corpus.evaluate import build_store   # noqa: E402
from memory import extract, llm   # noqa: E402
from memory.store import Store, connect   # noqa: E402

llm.CACHE_DIR = None   # eval.corpus.evaluate turns the replay cache on when imported; every call here must be live


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(q * len(xs)))]) if xs else 0


def vram(model: str) -> int:
    with urllib.request.urlopen(f"{llm.OLLAMA_URL}/api/ps", timeout=5) as r:
        return next((m.get("size_vram", 0) // 2 ** 20 for m in json.loads(r.read())["models"] if m["name"] == model), 0)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--users", default="p26,p27")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    users = [u for u in corpus.load("dev7") if u["user_id"] in a.users.split(",")]
    t0 = time.perf_counter()
    llm.llm_json("Return JSON.", "{}", {"type": "object"}, a.model)   # load
    load_ms = (time.perf_counter() - t0) * 1000
    ms, tok_out, errors = [], [], 0
    for u in users:
        for n, conv in enumerate(u["conversations"]):
            st = Store(connect(":memory:"), u["user_id"])
            build_store(st.conn, u, (n, -1))
            t = time.perf_counter()
            try:
                _, meta = extract.propose(conv, st.list(), a.model)
                tok_out.append(meta.get("output_tokens", 0))
            except llm.LLMError:
                errors += 1
            ms.append((time.perf_counter() - t) * 1000)
    out = {"model": a.model, "users": a.users, "conversations": len(ms), "errors": errors, "load_ms": round(load_ms),
           "ms_p50": pct(ms, .5), "ms_p95": pct(ms, .95), "ms_mean": round(sum(ms) / len(ms)),
           "out_tokens_mean": round(sum(tok_out) / max(1, len(tok_out))),
           "out_tokens_per_s": round(sum(tok_out) / (sum(ms) / 1000), 1), "vram_mb": vram(a.model),
           "url": llm.OLLAMA_URL}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(json.dumps(out))


if __name__ == "__main__":
    main()

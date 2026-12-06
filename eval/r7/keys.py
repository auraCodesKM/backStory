"""Write-time key expansion for the retrieval bake-off (LongMemEval's fact-augmented keys; A-Mem's keywords).

  python -m eval.r7.keys --split dev7 --model qwen3:4b-instruct --out eval/r7/keys_dev7.json

One cached model call per user over that user's gold memory texts: for each, the situations where it would help.
In production the extraction call writes these into the memory's topic field; here gold memories get them so
retrieval is measured without extraction errors.
"""
from __future__ import annotations

import argparse
import json
from typing import Any

from eval.corpus import corpus
from memory import llm

SYSTEM = """You index one person's saved memories so an assistant finds them when they matter.
For each numbered memory, give 3 to 6 lowercase words or short phrases for the situations, requests or questions where knowing it would change the answer. Prefer words NOT already in the memory ("Has type 2 diabetes" -> "food, dessert, recipe, restaurant, sugar"; "Squat is 100 kg" -> "leg day, gym, strength, workout"; "Lives in Osaka" -> "weather, travel, train, local").
Return JSON only."""
SCHEMA: dict[str, Any] = {"type": "object", "required": ["keys"], "properties": {"keys": {"type": "array", "items": {
    "type": "object", "required": ["i", "k"], "properties": {"i": {"type": "integer"}, "k": {"type": "string"}}}}}}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev7")
    ap.add_argument("--model", default="qwen3:4b-instruct")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out: dict[str, str] = {}
    secs = 0.0
    for u in corpus.load(a.split):
        texts = list(dict.fromkeys(c["text"] for c in u["candidates"] if c["remember"] in ("yes", "ambiguous")))
        parsed, meta = llm.llm_json(SYSTEM, "\n".join(f"[{i}] {t}" for i, t in enumerate(texts)), SCHEMA, a.model)
        secs += meta.get("latency_ms", 0) / 1000
        for k in parsed.get("keys") or []:
            if isinstance(k, dict) and type(k.get("i")) is int and 0 <= k["i"] < len(texts):
                out[texts[k["i"]]] = str(k.get("k", ""))[:120]
        print(u["user_id"], len(texts), f"{meta.get('latency_ms', 0) / 1000:.0f}s", flush=True)
    json.dump(out, open(a.out, "w"), indent=0, ensure_ascii=False)
    print(f"{len(out)} memories keyed, {secs:.0f}s of model time")


if __name__ == "__main__":
    main()

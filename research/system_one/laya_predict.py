"""Laya (github.com/NandhaKishorM/laya) predictor for bench.py. Needs `pip install laya` (run bench with the laya venv python).
LAYA_MODEL env: HF repo id (default convaiinnovations/laya, English encoder) or "vega" for laya's default 0.8B-reader engine."""
import os, time
from functools import lru_cache
from bench import Q  # same question text as Jev


@lru_cache(None)
def _agent():
    import laya
    m = os.environ.get("LAYA_MODEL", "convaiinnovations/laya")
    t = time.perf_counter()
    a = laya.Agent() if m == "vega" else laya.Agent(m)
    print(f"laya load {m}: {time.perf_counter() - t:.1f}s", flush=True)
    return a


def predict(example: dict) -> dict:
    a = _agent()
    instr, crit = Q[example["task"]]
    t = time.perf_counter()
    r = a.predict(example["input"], {"q": {"type": "choice", "instructions": instr, "criteria": crit}})
    ms = (time.perf_counter() - t) * 1000
    q = r["answers"]["q"]
    return {"label": q["choice"], "confidence": q.get("answer_confidence"), "latency_ms": ms,
            "probabilities": q.get("probabilities"), "route": q.get("route"), "abstain": q.get("abstain")}

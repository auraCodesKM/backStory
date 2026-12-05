"""Latency and storage of the deterministic path, plus (opt-in) live model-call latency. ADR-20.

  python -m eval.latency                 # normal turn, forget turn, storage growth; no model calls
  python -m eval.latency --live          # + the optional same-topic suggestion call, live (Ollama, cache off)

Memories are synthetic ("Fact n about topic-n ..."), 4 tags each: only their count matters here.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MEMORY_HMAC_KEY", "e7" * 32)   # eval-only key for throwaway databases

from memory import forget, llm  # noqa: E402
from memory.store import Store, connect  # noqa: E402

NOW = "2026-12-05"
QUERIES = ["what should I cook tonight?", "any tips for my run on saturday", "help me write an email to my boss",
           "plan a weekend trip", "explain compound interest simply", "suggest a book"]


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(p * len(xs)))], 3)


def fill(store: Store, n: int) -> None:
    for i in range(n):
        store.add(text=f"Fact {i} about topic{i % 97} and thing{i % 13}", category="other", valid_from="2026-01-01",
                  source_conversation_id=f"c{i // 5}", source_message_idx=i % 5,
                  tags=[f"topic{i % 97}", f"thing{i % 13}", "word", f"t{i}"])


def turns(n_memories: int, reps: int) -> dict:
    conn = connect(os.path.join(tempfile.mkdtemp(), "m.db"))   # a file: commits pay for the disk sync
    fill(Store(conn, "u"), n_memories)
    normal, forget_ms = [], []
    for r in range(reps):   # memory_ms = all synchronous work of handle_user_turn (pending check, intents, SQL)
        q = QUERIES[r % len(QUERIES)]
        normal.append(forget.handle_user_turn(conn, "u", f"q{r}", [{"role": "user", "content": q}], now=NOW).memory_ms)
    for r in range(min(reps, n_memories)):   # deletes one memory per turn; no model (related=False)
        msgs = [{"role": "user", "content": f"please forget t{r}"}]
        forget_ms.append(forget.handle_user_turn(conn, "u", f"f{r}", msgs, now=NOW).memory_ms)
    return {"memories": n_memories, "normal_turn_ms_p50": pct(normal, .5), "normal_turn_ms_p95": pct(normal, .95),
            "forget_turn_ms_p50": pct(forget_ms, .5), "forget_turn_ms_p95": pct(forget_ms, .95), "turns": len(normal)}


def storage(n: int) -> dict:
    d = tempfile.mkdtemp()
    path = os.path.join(d, "m.db")
    conn = connect(path)
    base = os.path.getsize(path)
    s = Store(conn, "u")
    fill(s, n)
    full = os.path.getsize(path)
    s.delete([m.id for m in s.list()[: n // 2]])   # half deleted: rows gone, tombstones left
    conn.execute("VACUUM")
    after = os.path.getsize(path)
    tomb = conn.execute("SELECT count(*) FROM suppressions").fetchone()[0]
    return {"memories": n, "bytes_per_memory": round((full - base) / n), "db_bytes": full,
            "after_deleting_half_bytes": after, "tombstones": tomb}


def live_suggestion_latency(model: str) -> dict:
    os.environ.pop("MEMORY_LLM_CACHE", None)
    llm.CACHE_DIR = None
    cases = json.loads((ROOT / "eval" / "deletion_cases.json").read_text())["cases"]
    ms, total = [], []
    for c in cases:
        conn = connect(os.path.join(tempfile.mkdtemp(), "m.db"))
        st = Store(conn, "u")
        for m in c["memories"]:
            sens = m.get("sensitivity", "none")
            st.add(text=m["text"], category="other", valid_from="2026-11-01", source_conversation_id="setup",
                   source_message_idx=m["src"], tags=m["tags"].split(), sensitivity=sens,
                   consent="explicit" if sens != "none" else None)
        t0 = time.perf_counter()
        r = forget.handle_user_turn(conn, "u", "c", [{"role": "user", "content": c["request"]}], now=NOW)
        total.append((time.perf_counter() - t0) * 1000)          # everything on the reply path (wall clock)
        t1 = time.perf_counter()
        forget.suggest_related(conn, "u", "c", c["request"], r.deleted, model)
        ms.append((time.perf_counter() - t1) * 1000)            # off the reply path
    return {"model": model, "forget_turns": len(ms), "forget_turn_reply_path_ms_p50": pct(total, .5),
            "forget_turn_reply_path_ms_p95": pct(total, .95), "suggestion_off_path_ms_p50": pct(ms, .5),
            "suggestion_off_path_ms_p95": pct(ms, .95)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--model", default=llm.DEFAULT_MODEL)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    out = {"python": sys.version.split()[0],
           "turns": [turns(n, 200) for n in (30, 300, 3000)],
           "storage": [storage(n) for n in (100, 1000)]}
    if a.live:
        out["live_model_calls"] = live_suggestion_latency(a.model)
    print(json.dumps(out, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

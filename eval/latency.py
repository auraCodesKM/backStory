"""Reply-path latency and storage at 30 / 300 / 3,000 memories. ADR-20.

  python -m eval.latency                 # both retrieval paths if Ollama serves the embedding model, else fallback only

Two paths are measured separately:
  embedding  every memory has a retrieval vector; each turn embeds the query live (qwen3-embedding:0.6b, no cache)
  fallback   MEMORY_EMBED_MODEL off: BM25 + static word vectors, no model call at all
Memories are synthetic ("Fact n about topic-n ..."): only their count matters here.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MEMORY_HMAC_KEY", "e7" * 32)   # eval-only key for throwaway databases
os.environ.pop("MEMORY_LLM_CACHE", None)                # live query embeddings: a cache hit would hide the call

from memory import llm  # noqa: E402
from memory.memory import handle_turn  # noqa: E402
from memory.store import Store, connect  # noqa: E402

EMBED = llm.EMBED_MODEL

NOW = "2026-12-05"
QUERIES = ["what should I cook tonight?", "any tips for my run on saturday", "help me write an email to my boss",
           "plan a weekend trip", "explain compound interest simply", "suggest a book"]


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(p * len(xs)))], 3)


def fill(store: Store, n: int, vectors: bool = False) -> None:
    done = 0   # rows in chunks of 200, each followed by one batched embedding call (fast set-up, same stored state)
    for i in range(n):
        llm.EMBED_MODEL = ""
        store.add(text=f"Fact {i} about topic{i % 97} and thing{i % 13}", valid_from="2026-01-01",
                  source_conversation_id=f"c{i // 5}", source_message_idx=i % 5, topic=f"topic{i % 97}")
        if vectors and (i % 200 == 199 or i == n - 1):
            llm.EMBED_MODEL = EMBED
            done += store.fill_rvecs()
    assert not vectors or done == n, "embedding model did not return a vector for every memory"


def embedding_available() -> bool:
    llm.EMBED_MODEL = EMBED
    return bool(EMBED) and llm.embed(["warm-up"], query=True, timeout=30) is not None   # also loads the model


def turns(n_memories: int, reps: int, path: str) -> dict:
    conn = connect(os.path.join(tempfile.mkdtemp(), "m.db"))   # a file: commits pay for the disk sync
    fill(Store(conn, "u"), n_memories, vectors=path == "embedding")
    llm.EMBED_MODEL = EMBED if path == "embedding" else ""
    normal, forget_ms = [], []
    for r in range(reps):   # memory_ms = all synchronous work of handle_user_turn (pending check, intents, SQL)
        q = QUERIES[r % len(QUERIES)]
        normal.append(handle_turn(conn, "u", f"q{r}", [{"role": "user", "content": q}], now=NOW).memory_ms)
    for r in range(min(reps, n_memories)):   # deletes one memory per turn; no model
        msgs = [{"role": "user", "content": f"please forget t{r}"}]
        forget_ms.append(handle_turn(conn, "u", f"f{r}", msgs, now=NOW).memory_ms)
    conn.close()
    return {"path": path, "memories": n_memories, "normal_turn_ms_p50": pct(normal, .5),
            "normal_turn_ms_p95": pct(normal, .95), "normal_turn_ms_p99": pct(normal, .99),
            "forget_turn_ms_p50": pct(forget_ms, .5), "forget_turn_ms_p95": pct(forget_ms, .95), "turns": len(normal)}


def storage(n: int, vectors: bool) -> dict:
    d = tempfile.mkdtemp()
    path = os.path.join(d, "m.db")
    conn = connect(path)
    base = os.path.getsize(path)
    s = Store(conn, "u")
    fill(s, n, vectors)
    full = os.path.getsize(path)
    s.delete([m.id for m in s.list()[: n // 2]])   # half deleted: rows gone, tombstones left
    conn.execute("VACUUM")
    after = os.path.getsize(path)
    tomb = conn.execute("SELECT count(*) FROM suppressions").fetchone()[0]
    conn.close()
    return {"memories": n, "retrieval_vectors": vectors, "bytes_per_memory": round((full - base) / n),
            "db_bytes": full, "after_deleting_half_bytes": after, "tombstones": tomb}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="")
    ap.add_argument("--reps", type=int, default=200)
    a = ap.parse_args()
    paths = (["embedding"] if embedding_available() else []) + ["fallback"]
    out = {"python": sys.version.split()[0], "platform": sys.platform, "embed_model": EMBED, "paths": paths,
           "turns": [turns(n, a.reps, p) for p in paths for n in (30, 300, 3000)],
           "storage": [storage(n, v) for v in ([True] if "embedding" in paths else []) + [False] for n in (100, 1000)]}
    print(json.dumps(out, indent=1))
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

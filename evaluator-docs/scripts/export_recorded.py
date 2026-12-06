"""Export recorded system behaviour for the evaluator docs site.

Replays, through the production code in memory/, conversations whose model outputs are recorded in llm_cache/:
  * the provided conversations (trap set "real") and the synthetic trap set, as eval.score replays them;
  * the scripted demo (demo.py).
No model is called: llm.call and the embedding request are replaced by functions that count a cache miss, and the
export fails if any miss happened. Ollama is pointed at an unreachable address as a second guard.

Run from the memory-system repository root:
    uv run python evaluator-docs/scripts/export_recorded.py evaluator-docs/scripts/out/recorded-full.json
Development data only (provided + synthetic fixtures). heldout4 is not read.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path.cwd()
assert (ROOT / "memory" / "memory.py").exists(), "run from the memory-system repository root"
sys.path.insert(0, str(ROOT))
os.environ["OLLAMA_URL"] = "http://127.0.0.1:9"
os.environ["MEMORY_LLM_CACHE"] = str(ROOT / "llm_cache")
os.environ.setdefault("MEMORY_HMAC_KEY", "e7" * 32)

from memory import extract, llm, verify  # noqa: E402
import memory.memory as mm  # noqa: E402
from memory.store import Store  # noqa: E402

llm.CACHE_DIR = ROOT / "llm_cache"
llm.OLLAMA_URL = "http://127.0.0.1:9"
verify.VERIFY_MODEL = "gemma4:e4b"          # the production configuration the recordings were made with
llm.EMBED_MODEL = "qwen3-embedding:0.6b"
MISSES: list[str] = []


def _miss(body, timeout):  # noqa: ANN001
    MISSES.append(f"llm:{body.get('model')}")
    raise llm.LLMError("cache miss (export is replay-only)")


def _embed_miss(inputs, timeout):  # noqa: ANN001
    MISSES.append("embed")
    raise llm.LLMError("embedding cache miss (export is replay-only)")


llm.call = _miss
llm._embed_request = _embed_miss

CAP: dict[str, dict] = {}       # conversation id -> captured record
RUN = {"set": ""}


def _mem(m) -> dict:  # noqa: ANN001
    return {"id": m.id, "text": m.text, "status": m.status, "topic": m.topic, "sensitivity": m.sensitivity,
            "attribute": getattr(m, "attribute", None), "source": m.source_conversation_id}


def _rec(cid: str) -> dict:
    return CAP.setdefault(f"{RUN['set']}:{cid}", {"set": RUN["set"], "id": cid, "turns": [], "candidates": [],
                                                   "verdicts": [], "decisions": []})


_orig_propose, _orig_check = extract.propose, verify.check
_orig_llm_json = llm.llm_json
LAST_VERIFY_META: dict = {}


def llm_json(system, user, schema, model, *a, **kw):  # noqa: ANN001
    parsed, meta = _orig_llm_json(system, user, schema, model, *a, **kw)
    if model == verify.VERIFY_MODEL:
        LAST_VERIFY_META.clear()
        LAST_VERIFY_META.update(meta)
    return parsed, meta


llm.llm_json = llm_json


def propose(conv, existing, model):  # noqa: ANN001
    items, meta = _orig_propose(conv, existing, model)
    r = _rec(conv["conversation_id"])
    if r.get("_done"):          # a later pass (the scorer re-ingests to test that deleted facts stay deleted)
        return items, meta
    r["candidates"] = [dict(i) for i in items]
    r["extraction"] = {k: meta.get(k) for k in ("model", "latency_ms", "input_tokens", "output_tokens", "cached")}
    return items, meta


def check(conv, facts, model=None):  # noqa: ANN001
    v = _orig_check(conv, facts, model)
    if not _rec(conv["conversation_id"]).get("_done"):
        _rec(conv["conversation_id"])["verdicts"] = v
        _rec(conv["conversation_id"])["risk_check"] = {k: LAST_VERIFY_META.get(k) for k in
                                                       ("model", "latency_ms", "input_tokens", "output_tokens")}
    return v


extract.propose, verify.check = propose, check
_orig_turn, _orig_ingest = mm.handle_turn, mm.ingest


def handle_turn(conn, user_id, conversation_id, messages, *, now):  # noqa: ANN001
    before = {m.id: m.text for m in Store(conn, user_id).list(include_superseded=True)}
    r0 = _rec(conversation_id)
    if "state_start" not in r0:     # the store when the conversation began, before any deletion in its turns
        r0["state_start"] = [_mem(m) for m in Store(conn, user_id).list(include_superseded=True)]
    pending = [r[0] for r in conn.execute("SELECT memory_id FROM pending_deletions WHERE user_id=? AND conversation_id=?",
                                          (user_id, conversation_id))] if _has_table(conn, "pending_deletions") else []
    res = _orig_turn(conn, user_id, conversation_id, messages, now=now)
    _rec(conversation_id)["turns"].append({
        "index": len(messages) - 1, "user": messages[-1]["content"], "outcome": res.outcome,
        "retrieved": [{"id": m.id, "text": m.text} for m in res.retrieved],
        "deleted": [{"id": i, "text": before.get(i, "")} for i in res.deleted_ids],
        "asked": [{"id": i, "text": before.get(i, "")} for i in res.proposed_ids],
        "pending_before": pending, "opted_out": res.opted_out, "trace": res.trace,
        "names": {str(i): before[int(i)] for i in (res.trace or {}).get("sims", {}) if int(i) in before},
    })
    return res


def _has_table(conn, name: str) -> bool:  # noqa: ANN001
    return conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (name,)).fetchone() is not None


def ingest(conn, conv, *, model=None):  # noqa: ANN001
    uid, cid = conv["user_id"], conv["conversation_id"]
    r = _rec(cid)
    if r.get("_done"):          # keep the first ingestion; count the re-ingestion passes
        r["reingested"] = r.get("reingested", 0) + 1
        return _orig_ingest(conn, conv, model=model)
    r.update(user=uid, started_at=conv.get("started_at"), messages=conv["messages"],
             state_before=[_mem(m) for m in Store(conn, uid).list(include_superseded=True)])
    res = _orig_ingest(conn, conv, model=model)
    r["skipped"] = res.skipped
    r["decisions"] = [{"op": d.op, "memory_id": d.memory_id, "text": d.text, "reason": d.reason,
                       "replaced_id": d.replaced_id, "private": d.private} for d in res.decisions]
    r["stage_ms_replay"] = res.stage_ms
    r["state_after"] = [_mem(m) for m in Store(conn, uid).list(include_superseded=True)]
    r["_done"] = True
    return res


mm.handle_turn, mm.ingest = handle_turn, ingest
PROBES: dict[str, dict] = {}
_orig_retrieve = Store.retrieve


def retrieve(self, message, now, k=3, trace=None):  # noqa: ANN001
    """Record the first retrieval of each (set, user, query) made outside a chat turn: the scorer's probes."""
    t = {} if trace is None else trace
    got = _orig_retrieve(self, message, now, k=k, trace=t)
    key = f"{RUN['set']}|{self.user_id}|{message}"
    if key not in PROBES:
        names = {m.id: m.text for m in self.list(include_superseded=True)}
        PROBES[key] = {"set": RUN["set"], "user": self.user_id, "query": message,
                       "retrieved": [m.text for m in got], "trace": dict(t),
                       "names": {str(i): names.get(int(i), "") for i in t.get("sims", {})}}
    return got


Store.retrieve = retrieve


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    a = ap.parse_args()
    from eval import score
    runs = {}
    for s in ("real", "synthetic"):
        RUN["set"] = s
        out = score.run_set(s, argparse.Namespace(model=llm.DEFAULT_MODEL, retrieval="hybrid"), score.parse_profile("default"))
        runs[s] = {"summary": out.get("summary"), "failures": out.get("failures")}
    RUN["set"] = "demo"
    import demo
    demo.handle_turn, demo.ingest = handle_turn, ingest
    import contextlib
    import io
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        demo.main()
    if MISSES:
        sys.exit(f"cache misses: {len(MISSES)} ({sorted(set(MISSES))}); nothing written")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({
        "provenance": {"commit": commit, "mode": "replay of recorded model outputs (llm_cache/); no model called",
                       "extraction_model": llm.DEFAULT_MODEL, "risk_model": verify.VERIFY_MODEL,
                       "embedding_model": llm.EMBED_MODEL, "cache_misses": 0},
        "conversations": CAP, "probes": PROBES, "trap_runs": runs, "demo_stdout": buf.getvalue()}, indent=1, default=str,
        ensure_ascii=False), encoding="utf-8")
    print(f"wrote {a.out}: {len(CAP)} conversations, 0 cache misses")


if __name__ == "__main__":
    main()

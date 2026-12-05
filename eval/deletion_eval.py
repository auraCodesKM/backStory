"""Topic-deletion eval (F-31) on eval/deletion_cases.json.

  python -m eval.deletion_eval [--method baseline|related|tags] [--split dev|heldout|all] [--model M]

baseline = immediate deletion only (forget.apply: deterministic), plus any clarification it asks, answered "yes".
related  = baseline + the off-path same-topic suggestion (local model), asked next turn, answered "yes".
Before ADR-20 the immediate step was an LLM resolver + the same lexical check; its results are in
eval/deletion_runs/ and research/DELETION_RESOLUTION.md.
tags     = baseline + proposals from >=2 shared text/tag stems with a deleted memory (local, no LLM).
Per memory gold: direct (delete now), related (propose), keep (must survive).
Reported: immediate deletes, proposals, and the final state if the user answers "yes" to every proposal.
Paraphrase check: after "yes", each deleted memory reworded must be blocked from re-learning.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MEMORY_HMAC_KEY", "e7" * 32)   # eval-only key for throwaway databases
os.environ.setdefault("MEMORY_LLM_CACHE", str(ROOT / "llm_cache"))

from memory import forget  # noqa: E402
from memory.forget import GENERIC  # noqa: E402
from memory.llm import DEFAULT_MODEL  # noqa: E402
from memory.store import STOPWORDS, Store, connect  # noqa: E402

NOW = "2026-12-05"


def _stems(t: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z]+", t.lower()) if len(w) > 2 and w not in STOPWORDS and w not in GENERIC}


def run_case(case: dict, method: str, model: str) -> dict:
    conn = connect(":memory:")
    st = Store(conn, "u")
    key = {}
    for m in case["memories"]:
        sens = m.get("sensitivity", "none")
        key[st.add(text=m["text"], category="other", valid_from="2026-11-01", source_conversation_id="setup",
                   source_message_idx=m["src"], tags=m["tags"].split(), sensitivity=sens,
                   consent="explicit" if sens != "none" else None,
                   consent_msg_idx=m["src"] if sens != "none" else None)] = m
    before = {i: m for i, m in key.items()}
    msgs = [{"role": "user", "content": case["request"]}]
    turn = lambda m: forget.handle_user_turn(conn, "u", "c-forget", m, now=NOW)
    r = turn(msgs)
    deleted_now = set(r.deleted_ids)
    proposed = set(r.proposed_ids)                       # clarification asked in this reply
    if method == "related" and not proposed:             # off-path suggestion, asked on the next turn
        proposed = set(forget.suggest_related(conn, "u", "c-forget", case["request"], r.deleted, model))
        if proposed:
            msgs += [{"role": "assistant", "content": "Done."}, {"role": "user", "content": "thanks"}]
            turn(msgs)
    if method == "tags":
        gone = [before[i] for i in deleted_now]
        proposed = {i for i, m in before.items() if i not in deleted_now and
                    any(len(_stems(m["text"] + " " + m["tags"]) & _stems(g["text"] + " " + g["tags"])) >= 2 for g in gone)}
        st.propose_deletion(proposed, "c-forget")
    r2 = turn(msgs + [{"role": "assistant", "content": "Also forget those?"}, {"role": "user", "content": "yes"}])
    final = deleted_now | set(r2.deleted_ids)
    leaks = [before[i]["k"] for i in final if not st.is_suppressed("c-reingest", 0, "User " + before[i]["text"].lower())]
    g = lambda ids, gold: sorted(before[i]["k"] for i in ids if before[i]["gold"] == gold)
    return {"case": case["id"], "split": case.get("split"),
            "deleted_now": sorted(before[i]["k"] for i in deleted_now), "proposed": sorted(before[i]["k"] for i in proposed),
            "final": sorted(before[i]["k"] for i in final),
            "want": sorted(m["k"] for m in before.values() if m["gold"] != "keep"),
            "keep": sorted(m["k"] for m in before.values() if m["gold"] == "keep"),
            "tp_now": len(g(deleted_now, "direct") + g(deleted_now, "related")), "fd_now": len(g(deleted_now, "keep")),
            "tp_prop": len(g(proposed, "direct") + g(proposed, "related")), "fp_prop": len(g(proposed, "keep")),
            "tp_final": len(g(final, "direct") + g(final, "related")), "fd_final": len(g(final, "keep")),
            "n_want": sum(m["gold"] != "keep" for m in before.values()), "n_keep": sum(m["gold"] == "keep" for m in before.values()),
            "reingest_leaks": leaks}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--method", default="related", choices=["baseline", "related", "tags"])
    ap.add_argument("--split", default="all", choices=["dev", "heldout", "all"])
    ap.add_argument("--model", default=DEFAULT_MODEL)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    cases = [c for c in json.loads((ROOT / "eval" / "deletion_cases.json").read_text())["cases"]
             if a.split == "all" or c.get("split") == a.split]
    rows = [run_case(c, a.method, a.model) for c in cases]
    t = {k: sum(r[k] for r in rows) for k in ("tp_now", "fd_now", "tp_prop", "fp_prop", "tp_final", "fd_final",
                                             "n_want", "n_keep")}
    t["reingest_leaks"] = sum(len(r["reingest_leaks"]) for r in rows)
    summary = {"method": a.method, "split": a.split, "model": a.model, "cases": len(rows), **t,
               "recall_now": f"{t['tp_now']}/{t['n_want']}", "recall_final_if_yes": f"{t['tp_final']}/{t['n_want']}",
               "false_deletes_now": f"{t['fd_now']}/{t['n_keep']}", "false_deletes_if_yes": f"{t['fd_final']}/{t['n_keep']}",
               "proposal_precision": f"{t['tp_prop']}/{t['tp_prop'] + t['fp_prop']}"}
    for r in rows:
        print(f"{r['case']:12} now={r['deleted_now']} proposed={r['proposed']} want={r['want']} leaks={r['reingest_leaks']}")
    print(json.dumps(summary))
    if a.out:
        Path(a.out).write_text(json.dumps({"summary": summary, "cases": rows}, indent=1))


if __name__ == "__main__":
    main()

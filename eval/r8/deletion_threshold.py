"""Oracle deletion metrics at several thresholds for offering memories close in meaning (ADR-37). Development data.

  python -m eval.r8.deletion_threshold --split dev8 --out eval/results/r8/deletion_threshold.json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from eval.corpus import corpus, evaluate
from memory import llm
from memory import memory as mem

KEYS = ("del_recall_now", "del_recall_if_yes", "del_precision_if_yes", "del_false_now", "del_false_if_yes",
        "del_kept_violations", "del_negative_any_deleted", "del_ambiguous_asked")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev8")
    ap.add_argument("--thresholds", default="0.40,0.45,0.50,0.55")
    ap.add_argument("--out")
    a = ap.parse_args()
    users = corpus.load(a.split)
    assert not any(corpus.split_of(u["user_id"]) == "heldout4" for u in users), "development data only"
    out = {}
    for t in (float(x) for x in a.thresholds.split(",")):
        mem.ASK_SIMILARITY_EMB = t
        run = evaluate.oracle(users, "hybrid", False, llm.DEFAULT_MODEL)
        run.update({"split": a.split})
        _, s = evaluate.score(run, users)
        out[t] = {k: s["metrics"].get(k) for k in KEYS}
        print(t, out[t], flush=True)
    if a.out:
        Path(a.out).write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()

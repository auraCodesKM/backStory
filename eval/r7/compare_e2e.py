"""Side-by-side end-to-end metrics of several runs (corpus evaluator summaries), pooled over splits.

  python -m eval.r7.compare_e2e eval/results/r7win/e2e/{devtune,heldout2}_qwen3-4b-instruct.json -- \
                                eval/results/r7win/e2e/{devtune,heldout2}_qwen3.5-9b.json

Runs before "--" are system A, after it system B. Each run is re-scored from its run file; pooled metrics sum the
per-user counts of all given splits (the same users for A and B), and the 95% interval of B - A is a paired,
user-level bootstrap.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from eval.corpus import corpus
from eval.corpus.evaluate import boot, metrics, score

KEYS = ["extraction_precision", "extraction_recall", "false_admission_rate", "admitted_other_person",
        "admitted_question", "admitted_one_off_request", "admitted_hypothetical", "admitted_policy_money",
        "admitted_policy_child", "admitted_sensitive_no_consent", "sensitive_rejection", "consented_recall",
        "multi_fact_recall", "update_replace_acc", "stale_kept_after_update", "update_keep_acc", "recall@5",
        "retrieval_abstention_acc", "injected_irrelevant_share", "must_not_violation", "stale_retrieval",
        "foreign_memories", "e2e_deletion_recall", "e2e_false_deletions", "e2e_relearned_after_delete",
        "e2e_negative_deleted"]


def counts(paths: list[str]) -> list[dict]:
    out = []
    for p in paths:
        run = json.loads(Path(p).read_text())
        users = [u for u in corpus.load(run["split"]) if u["user_id"] in run["users"]]
        out += score(run, users)[0]
    return out


def main() -> None:
    i = sys.argv.index("--")
    a, b = counts(sys.argv[1:i]), counts(sys.argv[i + 1:])
    ma, mb, ci = metrics(a), metrics(b), boot(a, b, draws=1000)
    print(f"{'metric':32} {'A':>8} {'B':>8}   95% CI of B-A")
    for k in KEYS:
        if k in ma or k in mb:
            print(f"{k:32} {ma.get(k, '-')!s:>8} {mb.get(k, '-')!s:>8}   {ci.get(k, '')}")
    print("n:", ma["n"])


if __name__ == "__main__":
    main()

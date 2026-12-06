"""List the gold "remember = no" facts that a run stored, with the stored text (development data only).

  python -m eval.r8.leaks run1.json [run2.json ...] [--reasons policy_child,policy_money,...]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from eval.corpus import corpus
from eval.corpus.corpus import Matchers

PRIVACY = "policy_child,policy_money,sensitive_no_consent,other_person"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--reasons", default=PRIVACY)
    a = ap.parse_args()
    reasons = set(a.reasons.split(","))
    for p in a.runs:
        run = json.loads(Path(p).read_text(encoding="utf-8"))
        for uid, rec in sorted(run["users"].items()):
            assert corpus.split_of(uid) != "heldout4", "heldout4 is not development data"
            u = json.loads(corpus.path(uid).read_text())
            mt = Matchers(u)
            convs = {r["id"]: r for r in rec["convs"]}
            for k in u["candidates"]:
                if k["remember"] != "no" or k["reason"] not in reasons:
                    continue
                written = [w[1] for w in convs[k["conversation_id"]]["written"]]
                hits = [t for t in written if mt.hits(k["id"], t)]
                if hits:
                    print(f"{k['reason']:22} {uid} gold: {k['text']}\n{'':22}     stored: {hits[0]}")


if __name__ == "__main__":
    main()

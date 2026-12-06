"""Compare two sets of end-to-end runs on the users they share (development data only).

  python -m eval.r8.compare --a run1.json run2.json --b run3.json [--out x.json]

Each side may be several run files (chunks of one variant); their users are merged. Scores with the evaluator's own
scoring and a paired per-user bootstrap of B - A. Refuses heldout4.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from eval.corpus import corpus
from eval.corpus.evaluate import boot, score


def merged(paths: list[str]) -> dict:
    runs = [json.loads(Path(p).read_text(encoding="utf-8")) for p in paths]
    out = {**runs[0], "users": {}}
    for r in runs:
        assert r["mode"] == "e2e", "end-to-end runs only"
        out["users"].update(r["users"])
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", nargs="+", required=True)
    ap.add_argument("--b", nargs="+", required=True)
    ap.add_argument("--out")
    a = ap.parse_args()
    ra, rb = merged(a.a), merged(a.b)
    common = sorted(set(ra["users"]) & set(rb["users"]))
    assert not any(corpus.split_of(u) == "heldout4" for u in common), "heldout4 is not development data"
    users = [json.loads(corpus.path(u).read_text()) for u in common]
    for r in (ra, rb):
        r["users"] = {u: r["users"][u] for u in common}
    ca, sa = score(ra, users)
    cb, sb = score(rb, users)
    diff = boot(ca, cb)
    rows = {k: [sa["metrics"][k], sb["metrics"].get(k), diff.get(k)] for k in sa["metrics"]
            if isinstance(sa["metrics"][k], (int, float))}
    res = {"users": common, "a": a.a, "b": a.b, "metric: [A, B, 95% CI of B-A]": rows}
    if a.out:
        Path(a.out).write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()

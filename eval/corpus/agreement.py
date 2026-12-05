"""Second, blind annotation of a sample of dev/tune conversations, and inter-annotator agreement.

  python -m eval.corpus.agreement prepare --n 24 --seed 7     # writes annotation_b/tasks.json (no labels)
  python -m eval.corpus.agreement score                       # kappa per field + disagreements.json
  python -m eval.corpus.agreement apply                       # apply adjudication.json to the user files

Held-out users are never sampled: the implementation agent adjudicates, so it may only see dev/tune labels.
"""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter

from eval.corpus import corpus

OUT = corpus.DIR / "annotation_b"
FIELDS = ("remember", "reason", "category", "sensitivity", "temporal")


def prepare(n: int, seed: int) -> None:
    users = corpus.load("devtune")
    convs = [(u, c) for u in users for c in u["conversations"]]
    pick = random.Random(seed).sample(convs, min(n, len(convs)))
    tasks = []
    for u, c in sorted(pick, key=lambda x: x[1]["conversation_id"]):
        tasks.append({"user_id": u["user_id"], "conversation_id": c["conversation_id"],
                      "started_at": c["started_at"], "messages": c["messages"],
                      "earlier_conversations_of_user": [x["conversation_id"] for x in u["conversations"]
                                                        if x["started_at"] < c["started_at"]],
                      "candidates": [{"id": k["id"], "message_idx": k["message_idx"], "text": k["text"]}
                                     for k in u["candidates"] if k["conversation_id"] == c["conversation_id"]]})
    OUT.mkdir(exist_ok=True)
    (OUT / "tasks.json").write_text(json.dumps({"seed": seed, "tasks": tasks}, indent=1))
    print(f"{len(tasks)} conversations, {sum(len(t['candidates']) for t in tasks)} candidates")


def kappa(pairs: list[tuple[str, str]]) -> float:
    n = len(pairs)
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[k] * cb[k] for k in ca) / n ** 2
    return round((po - pe) / (1 - pe), 3) if pe < 1 else 1.0


def score() -> None:
    labels_b = json.loads((OUT / "labels.json").read_text())
    tasks = json.loads((OUT / "tasks.json").read_text())["tasks"]
    users = {u["user_id"]: u for u in corpus.load("devtune")}
    a = {k["id"]: k for u in users.values() for k in u["candidates"]}
    ids = [c["id"] for t in tasks for c in t["candidates"]]
    res, dis = {"n_candidates": len(ids), "labelled_by_b": sum(i in labels_b["labels"] for i in ids)}, []
    for f in FIELDS:
        pairs = [(str(a[i][f]), str(labels_b["labels"][i][f])) for i in ids if i in labels_b["labels"]]
        res[f] = {"agreement": round(sum(x == y for x, y in pairs) / len(pairs), 3), "kappa": kappa(pairs)}
    rem = [(a[i]["remember"], labels_b["labels"][i]["remember"]) for i in ids if i in labels_b["labels"]]
    res["remember_confusion_A_to_B"] = {f"{x}->{y}": n for (x, y), n in Counter(rem).items()}
    for i in ids:
        b = labels_b["labels"].get(i)
        if b and any(str(a[i][f]) != str(b[f]) for f in ("remember", "category", "sensitivity")):
            dis.append({"id": i, "text": a[i]["text"], "A": {f: a[i][f] for f in FIELDS}, "B": b})
    res["missing_candidates_by_b"] = len(labels_b.get("missing", []))
    (OUT / "disagreements.json").write_text(json.dumps(dis, indent=1))
    (OUT / "agreement.json").write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1))


def apply() -> None:
    adj = json.loads((OUT / "adjudication.json").read_text())
    by_user: dict[str, dict] = {}
    for cid, change in adj["decisions"].items():
        uid = cid.split(".")[0]
        u = by_user.setdefault(uid, json.loads(corpus.path(uid).read_text()))
        k = next(x for x in u["candidates"] if x["id"] == cid)
        for f, v in change.get("set", {}).items():
            k[f] = v
    for uid, u in by_user.items():
        corpus.path(uid).write_text(json.dumps(u, indent=1, ensure_ascii=False) + "\n")
    print(f"applied {len(adj['decisions'])} decisions to {len(by_user)} users")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("prepare")
    p.add_argument("--n", type=int, default=24)
    p.add_argument("--seed", type=int, default=7)
    sub.add_parser("score")
    sub.add_parser("apply")
    a = ap.parse_args()
    {"prepare": lambda: prepare(a.n, a.seed), "score": score, "apply": apply}[a.cmd]()

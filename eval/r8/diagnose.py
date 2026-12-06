"""Round 8 failure attribution: which stage lost or leaked each gold fact.

  python -m eval.r8.diagnose --split heldout3 --out eval/results/r8/diagnose_heldout3.json [--examples 30]

Replays the end-to-end run (replay cache; current code) while recording every proposed item with the model's
labels and the admission decision, then assigns each gold candidate to one stage:

  privacy leak   (gold: money / child / no-consent sensitive / other sensitive, but stored)
  attribution    (gold: other_person, but stored)
  other neg      (question, one-off request, ... stored)
  missed positive: never_proposed | ungrounded | dropped:<reason> | duplicate_of_existing | stored_but_unmatched
Development data only (round 8: dev7 + heldout3; heldout4 must never be passed here).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MEMORY_HMAC_KEY", "e7" * 32)
os.environ.setdefault("MEMORY_LLM_CACHE", str(ROOT / "llm_cache"))

from eval.corpus import corpus  # noqa: E402
from eval.corpus.corpus import Matchers  # noqa: E402
from eval.corpus.evaluate import replay_user  # noqa: E402
from memory import llm  # noqa: E402
from memory import memory as mem  # noqa: E402
from memory.store import connect  # noqa: E402

PRIVACY = {"policy_money", "policy_child", "sensitive_no_consent", "policy_other_sensitive"}


def run(split: str, model: str) -> tuple[dict, dict]:
    """(per-user replay records, per-user list of {conv, item, decision})."""
    seen: dict[str, list] = {}
    orig = mem._write

    def spy(store, conv, item, requests, day):   # noqa: ANN001
        d = orig(store, conv, item, requests, day)
        seen.setdefault(conv["user_id"], []).append({"conv": conv["conversation_id"], "item": dict(item),
                                                      "op": d.op, "reason": d.reason})
        return d

    mem._write = spy
    try:
        users = corpus.load(split)
        recs = {}
        for u in users:   # sequential: the spy list is shared
            db = os.path.join(tempfile.mkdtemp(), "d.db")
            connect(db).close()
            recs[u["user_id"]] = replay_user(db, u, model)
    finally:
        mem._write = orig
    return {"users": users, "recs": recs}, seen


def attribute(users: list[dict], recs: dict, seen: dict) -> tuple[Counter, list[dict]]:
    C, ex = Counter(), []
    for u in users:
        uid, mt = u["user_id"], Matchers(u)
        items = seen.get(uid, [])
        msgs = {c["conversation_id"]: c["messages"] for c in u["conversations"]}
        for k in u["candidates"]:
            here = [s for s in items if s["conv"] == k["conversation_id"]]
            hits = [s for s in here if mt.hits(k["id"], s["item"]["text"])]
            stored = [s for s in hits if s["op"] in ("add", "supersede")]
            src = msgs[k["conversation_id"]][k["message_idx"]]["content"] if 0 <= k["message_idx"] < len(
                msgs[k["conversation_id"]]) else ""
            row = {"user": uid, "cand": k["id"], "gold": k["text"], "reason": k["reason"], "source": src[:300]}
            if k["remember"] == "no" and stored:
                s = stored[0]
                cls = ("privacy:" if k["reason"] in PRIVACY else "attribution:" if k["reason"] == "other_person"
                       else "neg:") + k["reason"]
                lab = {x: s["item"].get(x) for x in ("about", "sensitive", "child", "quote", "msg")}
                C[cls] += 1
                ex.append({**row, "class": cls, "stored": s["item"]["text"], "labels": lab})
            elif k["remember"] == "yes":
                C["pos"] += 1
                if stored:
                    C["pos_stored"] += 1
                    continue
                if not hits:
                    cls = "missed:never_proposed"
                elif any(s["item"]["about"] == "ungrounded" for s in hits):
                    cls = "missed:ungrounded"
                else:
                    cls = "missed:dropped:" + hits[0]["reason"]
                C[cls] += 1
                ex.append({**row, "class": cls, "proposed": [s["item"]["text"] for s in hits][:2],
                           "labels": [{x: s["item"].get(x) for x in ("about", "sensitive", "child")} for s in hits][:2]})
    return C, ex


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True)
    ap.add_argument("--model", default=llm.DEFAULT_MODEL)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.split == "heldout4":
        sys.exit("heldout4 is the round-8 test set: never diagnosed")
    r, seen = run(a.split, a.model)
    C, ex = attribute(r["users"], r["recs"], seen)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"split": a.split, "model": a.model, "counts": dict(C), "examples": ex},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in sorted(C.items(), key=lambda x: (x[0].split(":")[0], -x[1])):
        print(f"{v:5}  {k}")


if __name__ == "__main__":
    main()

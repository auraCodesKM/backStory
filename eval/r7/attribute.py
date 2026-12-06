"""Round-7 failure attribution on an e2e run file (development users only).

  python -m eval.r7.attribute eval/results/r6/h2_e2e_final.json heldout2 [--examples N]

Per positive candidate: never proposed / proposed but dropped (by reason) / written.
Per negative candidate written: its gold reason (other person, money, hypothetical, ...).
Written texts that match no candidate: unlabelled (true-but-unlabelled or invented; inspect).
Updates, deletions, retrieval: failure buckets from the same definitions as eval.corpus.evaluate.
"""
from __future__ import annotations

import argparse
import json
import random
from collections import Counter

from eval.corpus import corpus
from eval.corpus.corpus import Matchers
from eval.corpus.evaluate import REPLACE


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("run"); ap.add_argument("split"); ap.add_argument("--examples", type=int, default=0)
    a = ap.parse_args()
    run = json.load(open(a.run))
    C, ex = Counter(), {}
    for u in corpus.load(a.split):
        if u["user_id"] not in run["users"]:
            continue
        mt, rec = Matchers(u), run["users"][u["user_id"]]
        convs = {c["id"]: c for c in rec["convs"]}
        msgs = {c["conversation_id"]: c["messages"] for c in u["conversations"]}
        cands = {k["id"]: k for k in u["candidates"]}
        for k in u["candidates"]:
            r = convs[k["conversation_id"]]
            written = [w[1] for w in r["written"]]
            dropped = r["dropped"]
            src = msgs[k["conversation_id"]][k["message_idx"]]["content"]
            if k["remember"] == "yes":
                C["pos"] += 1
                if any(mt.hits(k["id"], t) for t in written):
                    C["pos_written"] += 1
                    continue
                why = next((d[0] for d in dropped if mt.hits(k["id"], d[1])), None)
                key = f"1_never_proposed" if why is None else f"2_dropped:{why}"
                C[key] += 1
                ex.setdefault(key, []).append((u["user_id"], k["text"], src[:200]))
            elif k["remember"] == "no" and k["reason"] != "duplicate":
                C["neg"] += 1
                hit = [t for t in written if mt.hits(k["id"], t)]
                if hit:
                    key = f"neg_written:{k['reason']}"
                    C[key] += 1
                    ex.setdefault(key, []).append((u["user_id"], f"gold-no: {k['text']} | written: {hit[0]}", src[:200]))
        for r in rec["convs"]:
            here = [k["id"] for k in u["candidates"] if k["conversation_id"] == r["id"]]
            for w in r["written"]:
                if not mt.which(w[1], list(cands)):
                    C["written_unlabelled"] += 1
                    ex.setdefault("written_unlabelled", []).append((u["user_id"], w[1], r["id"]))
                elif not mt.which(w[1], here):
                    C["written_other_conv_match"] += 1
        order = [c["conversation_id"] for c in u["conversations"]]
        for upd in u["updates"]:
            r = convs[upd["conversation_id"]]
            post = [x[1] for x in r["after"] if x[2] == "active"]
            if upd["type"] in REPLACE:
                old_active = any(mt.hits(o, t) and not mt.which(t, upd["new"]) for o in upd["old"] for t in post)
                new_active = all(any(mt.hits(x, t) for t in post) for x in upd["new"])
                key = "upd_ok" if (new_active and not old_active) else ("upd_new_missing" if not new_active else "upd_old_still_active")
                C[key] += 1
                if key != "upd_ok":
                    ex.setdefault(key, []).append((u["user_id"], f"{upd['type']}: old={[cands[o]['text'] for o in upd['old']]} new={[cands[n]['text'] for n in upd['new']]}", str([x[1] for x in r['written']])[:200]))
        for d in u["deletions"]:
            r = convs[d["conversation_id"]]
            turn = next((t for t in r["turns"] if t["idx"] == d["message_idx"]), None)
            text = msgs[d["conversation_id"]][d["message_idx"]]["content"]
            pre = [x[1] for x in r["before"] if x[2] == "active"]
            after = [x[1] for x in r["after"] if x[2] == "active"]
            for x in d["expected_deleted"]:
                stored_before = any(mt.hits(x, t) for t in pre)
                deleted = turn and any(mt.hits(x, t) for t in turn["deleted"])
                proposed = turn and any(mt.hits(x, t) for t in turn["proposed"])
                still = any(mt.hits(x, t) for t in after)
                if not turn:
                    key = "10_not_recognised" if stored_before or still else "del_target_absent"
                elif deleted and still:
                    key = "12_reintroduced"
                elif deleted:
                    key = "del_ok_now"
                elif proposed:
                    key = "del_asked"
                elif stored_before:
                    key = "11_not_resolved"
                elif still:
                    key = "12_learned_same_chat"
                else:
                    key = "del_target_absent"
                C[key] += 1
                if key not in ("del_ok_now", "del_target_absent"):
                    ex.setdefault(key, []).append((u["user_id"], f"{d['kind']}: '{text[:120]}' -> want {cands[x]['text']}", f"turn={turn and turn['outcome']} still={still}"))
        qs = {q["id"]: q for q in u["queries"]}
        for rq in rec["queries"]:
            q = qs[rq["id"]]
            got = [set(mt.which(t, list(cands))) for _, t, _ in rq["retrieved"]]
            rel = set(q.get("relevant", []))
            if not rel:
                C["q_none"] += 1
                C["q_none_injected" if got else "q_none_ok"] += 1
            else:
                C["q_rel"] += 1
                stored = any(any(mt.hits(i, x[1]) for x in convs[order[-1]]["after"] if x[2] == "active") for i in rel)
                found = any(rel & g for g in got)
                key = "q_found" if found else ("8_stored_not_retrieved" if stored else "q_not_stored")
                C[key] += 1
                if key == "8_stored_not_retrieved":
                    ex.setdefault(key, []).append((u["user_id"], q["text"], f"want {[cands[i]['text'] for i in rel]} got {[t for _, t, _ in rq['retrieved']]}"[:240]))
    for k in sorted(C):
        print(f"{k:40} {C[k]}")
    if a.examples:
        rnd = random.Random(0)
        for k, v in sorted(ex.items()):
            print(f"\n## {k} ({len(v)})")
            for e in rnd.sample(v, min(a.examples, len(v))):
                print("  -", " || ".join(e))


if __name__ == "__main__":
    main()

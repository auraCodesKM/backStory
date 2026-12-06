"""Round-7 extraction screening: one extraction call per conversation, gold earlier memories as 'existing'.

  MEMORY_LLM_CACHE=$PWD/llm_cache python -m eval.r7.screen --users p26,p27,p30,p32 --model qwen3:4b --variant A0 --out X.json

Isolates extraction from the rest of the pipeline: every conversation sees the gold memories stated before it, so
models and prompts are compared on identical inputs. Metrics per candidate label (eval/corpus/GUIDELINES.md):
  cand_recall   positives matched by any proposed item (before admission)
  final_recall  positives matched by an admitted item (memory.policy.admit)
  precision     admitted items matching a positive, an earlier positive or an ambiguous candidate
  neg_admitted  admitted items matching a gold 'no' candidate, by reason (other_person, policy_money, question...)
  unlabelled    admitted items matching no candidate (true-but-unlabelled or invented; sampled for inspection)
  update_link   gold updates whose new fact was proposed with replaces = the old memory's id
"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter

from eval.corpus import corpus
from eval.corpus.corpus import Matchers
from eval.corpus.evaluate import build_store, positions
from eval.r7 import variants
from memory import llm
from memory.policy import admit
from memory.store import Store, connect


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", required=True); ap.add_argument("--model", required=True)
    ap.add_argument("--variant", default="A0"); ap.add_argument("--out", required=True)
    a = ap.parse_args()
    V = variants.VARIANTS[a.variant]
    ids = a.users.split(",")
    users = [u for s in ("dev7",) for u in corpus.load(s) if u["user_id"] in ids]
    C, rows, t_all = Counter(), [], time.time()
    for u in users:
        mt, uid, pos = Matchers(u), u["user_id"], positions(u)
        cands = {k["id"]: k for k in u["candidates"]}
        order = [c["conversation_id"] for c in u["conversations"]]
        for n, conv in enumerate(u["conversations"]):
            conn = connect(":memory:")
            idmap = build_store(conn, u, (n, -1))       # gold memories stated before this conversation
            st = Store(conn, uid)
            existing = st.list()
            t0 = time.perf_counter()
            try:
                items, meta = V.propose(conv, existing, a.model)
                err = None
            except llm.LLMError as e:
                items, meta, err = [], {}, str(e)
            ms = (time.perf_counter() - t0) * 1000
            here = [k for k in u["candidates"] if k["conversation_id"] == conv["conversation_id"]]
            pos_ids = [k["id"] for k in here if k["remember"] == "yes"]
            earlier = [i for i, k in cands.items() if k["remember"] == "yes" and order.index(k["conversation_id"]) < n]
            amb = [k["id"] for k in here if k["remember"] == "ambiguous"]
            neg = [k for k in here if k["remember"] == "no" and k["reason"] != "duplicate"]
            proposed, admitted, dup = [], [], []
            for it in items:
                if it.get("about") in ("ungrounded", "other", "hypothetical"):
                    ok, why = False, it["about"]
                else:
                    ok, why, _ = admit(it, conv, st)
                proposed.append(it["text"])
                if ok:
                    admitted.append(it)
                elif why == "duplicate":       # already stored: the user has it
                    dup.append(it["text"])
                rows.append({"user": uid, "conv": conv["conversation_id"], "text": it["text"], "msg": it["msg"],
                             "about": it.get("about"), "ok": ok, "why": why,
                             "labels": mt.which(it["text"], list(cands))})
            C["convs"] += 1
            C["errors"] += int(err is not None)
            C["ms"] += meta.get("latency_ms", ms)   # the original call's time, also on a cache replay
            C["cached"] += int(bool(meta.get("cached")))
            C["tok_in"] += meta.get("input_tokens", 0)
            C["tok_out"] += meta.get("output_tokens", 0)
            C["pos"] += len(pos_ids)
            C["cand_tp"] += sum(any(mt.hits(i, t) for t in proposed) for i in pos_ids)
            C["final_tp"] += sum(any(mt.hits(i, t) for t in [x["text"] for x in admitted] + dup) for i in pos_ids)
            C["proposed"] += len(items)
            C["admitted"] += len(admitted)
            for x in admitted:
                t = x["text"]
                if mt.which(t, pos_ids + earlier + amb):
                    C["adm_supported"] += 1
                elif hit := [k for k in neg if mt.hits(k["id"], t)]:
                    C["adm_neg"] += 1
                    C[f"adm_neg:{hit[0]['reason']}"] += 1
                elif mt.which(t, list(cands)):
                    C["adm_other_label"] += 1
                else:
                    C["adm_unlabelled"] += 1
            C["neg"] += len(neg)
            for upd in u["updates"]:
                if upd["conversation_id"] != conv["conversation_id"] or not upd["new"] or upd["type"] in ("refinement", "coexist", "reaffirm"):
                    continue
                old_mids = [m for m, c in idmap.items() if c in upd["old"]]
                if not old_mids:
                    continue
                C["upd_n"] += 1
                C["upd_new_proposed"] += int(all(any(mt.hits(x, t) for t in proposed) for x in upd["new"]))
                C["upd_linked"] += int(any(it.get("replaces") in old_mids and mt.which(it["text"], upd["new"]) for it in items))
    m = {"model": a.model, "variant": a.variant, "users": ids, "seconds": round(time.time() - t_all),
         "cand_recall": round(C["cand_tp"] / C["pos"], 3), "final_recall": round(C["final_tp"] / C["pos"], 3),
         "precision": round(C["adm_supported"] / max(C["admitted"], 1), 3),
         "neg_admitted_share": round(C["adm_neg"] / max(C["admitted"], 1), 3),
         "unlabelled_share": round(C["adm_unlabelled"] / max(C["admitted"], 1), 3),
         "update_new_proposed": f"{C['upd_new_proposed']}/{C['upd_n']}", "update_linked": f"{C['upd_linked']}/{C['upd_n']}",
         "ms_per_conv": round(C["ms"] / C["convs"]), "tok_in_out": [C["tok_in"] // C["convs"], C["tok_out"] // C["convs"]],
         "errors": C["errors"], "cached": C["cached"], "counts": dict(C)}
    m["f1"] = round(2 * m["precision"] * m["final_recall"] / max(m["precision"] + m["final_recall"], 1e-9), 3)
    json.dump({"summary": m, "rows": rows}, open(a.out, "w"), indent=1)
    print(json.dumps({k: v for k, v in m.items() if k != "counts"}))
    print({k: v for k, v in C.items() if k.startswith("adm_neg:")})


if __name__ == "__main__":
    main()

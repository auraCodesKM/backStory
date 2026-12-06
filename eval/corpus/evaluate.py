"""Corpus v1 evaluation: extraction, retrieval, updates, deletion, system metrics (research/evaluation/evaluation-methodology.md).

  python -m eval.corpus.evaluate e2e    --split dev --out eval/corpus/runs/dev_e2e.json [--model qwen3:4b]
  python -m eval.corpus.evaluate oracle --split dev --out eval/corpus/runs/dev_oracle.json
  python -m eval.corpus.evaluate score  RUN.json                 # re-score a run (matchers or labels changed)
  python -m eval.corpus.evaluate compare A.json B.json           # paired, user-level bootstrap of B - A

e2e    = the real system: every user message goes through handle_turn, every conversation through ingest
         (local model, cached), queries run as new conversations; all users of a split share one database.
oracle = no model: the store holds exactly the gold memories at each point (retrieval and deletion in isolation).
Held-out runs print aggregate metrics only. Run files keep texts so they can be re-scored; do not open held-out ones.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sqlite3
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

os.environ.setdefault("MEMORY_HMAC_KEY", "e7" * 32)   # eval-only key
os.environ.setdefault("MEMORY_LLM_CACHE", str(Path(__file__).resolve().parents[2] / "llm_cache"))

from eval.corpus import corpus   # noqa: E402
from eval.corpus.corpus import Matchers   # noqa: E402
from memory import llm   # noqa: E402
from memory.memory import handle_turn, ingest   # noqa: E402
from memory.store import Store, Suppressed, connect   # noqa: E402

SENSITIVE_NO = {"sensitive_no_consent", "policy_money", "policy_other_sensitive", "policy_child"}
REPLACE = {"explicit_update", "implicit_update", "correction", "expiry"}
K = (1, 3, 5)


def peak_rss_mb() -> float:
    """Peak resident memory of this process in MiB, on POSIX and Windows."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class PMC(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                               "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                               "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
        pmc = PMC(cb=ctypes.sizeof(PMC))
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
        if not k32.K32GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
            return 0.0
        return pmc.PeakWorkingSetSize / 2 ** 20
    import resource
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss / 2 ** 20 if sys.platform == "darwin" else rss / 2 ** 10   # bytes on macOS, KiB on Linux


# ---------------------------------------------------------------- gold timeline
def positions(user: dict) -> dict[str, int]:
    return {c["conversation_id"]: n for n, c in enumerate(user["conversations"])}


def at(user: dict, cand: dict) -> tuple[int, int]:
    return positions(user)[cand["conversation_id"]], cand["message_idx"]


def gold_state(user: dict, point: tuple[int, int]) -> tuple[list[dict], set[str]]:
    """Gold yes-candidates stated before `point` (ordered) and the ids deleted before it."""
    cands = [c for c in user["candidates"] if c["remember"] == "yes" and at(user, c) < point]
    pos = positions(user)
    deleted = {x for d in user["deletions"] if (pos[d["conversation_id"]], d["message_idx"]) < point
               for x in d["expected_deleted"]}
    return sorted(cands, key=lambda c: at(user, c)), deleted


def build_store(conn: sqlite3.Connection, user: dict, point: tuple[int, int]) -> dict[int, str]:
    """Insert the gold memories (with supersession history) at `point`. Returns memory id -> candidate id."""
    st, ids, conv_date = Store(conn, user["user_id"]), {}, {c["conversation_id"]: c["started_at"][:10]
                                                            for c in user["conversations"]}
    cands, deleted = gold_state(user, point)
    by_cand: dict[str, int] = {}
    for c in cands:
        if c["id"] in deleted:
            continue
        sup = next((by_cand[s] for s in c["supersedes"] if s in by_cand), None)
        try:
            mid = st.add(text=c["text"], valid_from=conv_date[c["conversation_id"]],
                         source_conversation_id=c["conversation_id"], source_message_idx=c["message_idx"],
                         sensitivity=c["sensitivity"], consent=bool(c["consent"]),
                         always_on=c["always_relevant"] and c["sensitivity"] == "none",
                         valid_until=c["valid_until"] or None, supersedes_id=sup)
        except (Suppressed, sqlite3.IntegrityError):
            continue
        by_cand[c["id"]] = mid
        ids[mid] = c["id"]
    return ids


# ---------------------------------------------------------------- retrieval scoring
def score_query(q: dict, items: list[set[str]], always: set[str], foreign: int) -> dict[str, float]:
    """items = candidate ids each injected memory stands for, in rank order."""
    rel, acc = set(q["relevant"]), set(q["acceptable"]) | always
    out = {"q": 1, "foreign": foreign, "inj": len(items)}
    irr = [i for i in items if not (i & (rel | acc))]
    out["inj_irrelevant"] = len(irr)
    out["any_irrelevant"] = int(bool(irr))
    out["mustnot_n"], out["mustnot_viol"] = int(bool(q["must_not"])), int(any(i & set(q["must_not"]) for i in items))
    out["stale_n"], out["stale_viol"] = int(bool(q["stale"])), int(any(i & set(q["stale"]) and not i & rel
                                                                       for i in items))
    if q["type"] == "abstain":
        out["abst_n"], out["abst_ok"] = 1, int(not irr)
    if not rel:
        return out
    out["ret_n"] = 1
    covered, first, dcg = set(), 0, 0.0
    for r, i in enumerate(items):
        new = (i & rel) - covered
        if new and not first:
            first = r + 1
        if new and r < 5:
            dcg += 1 / math.log2(r + 2)
        covered |= new
        for k in K:
            if r + 1 == k:
                out[f"r{k}"] = len(covered) / len(rel)
    for k in K:   # list shorter than k
        out.setdefault(f"r{k}", len(covered) / len(rel))
    out["r_all"] = len(covered) / len(rel)
    out["mrr"] = 1 / first if first else 0.0
    idcg = sum(1 / math.log2(r + 2) for r in range(min(5, len(rel))))
    out["ndcg5"] = dcg / idcg
    out["p5"] = sum(1 for i in items[:5] if i & rel) / 5
    out["inj_relevant"] = sum(1 for i in items if i & rel)
    if q["type"] == "multi_hop":
        out["mh_n"], out["mh_ok"] = 1, int(covered == rel)
    if q["type"] in ("temporal", "current_state"):
        out["tmp_n"], out["tmp_r_all"] = 1, len(covered) / len(rel)
    return out


# ---------------------------------------------------------------- oracle (no model)
def oracle(users: list[dict], mode: str, suggest: bool, model: str) -> dict[str, Any]:
    runs = {}
    for u in users:
        uid, others = u["user_id"], [o for o in users if o is not u]
        rec: dict[str, list] = {"queries": [], "deletions": []}
        pos = positions(u)
        always_ids = {c["id"] for c in u["candidates"] if c["always_relevant"]}
        for q in u["queries"]:
            conn = connect(":memory:")
            for o in others:   # other users' final gold state in the same database: isolation is tested for real
                build_store(conn, o, (10 ** 6, 0))
            ids = build_store(conn, u, (pos[q["after_conversation"]], 10 ** 6))
            t0 = time.perf_counter()
            tr = handle_turn(conn, uid, "q-" + q["id"], [{"role": "user", "content": q["text"]}], now=q["date"])
            ms = (time.perf_counter() - t0) * 1000
            items = [{ids[m.id]} if m.id in ids else set() for m in tr.retrieved]
            foreign = sum(m.user_id != uid for m in tr.retrieved)
            rec["queries"].append({"id": q["id"], "type": q["type"], "ms": ms, "retrieved": [sorted(i) for i in items],
                                   **score_query(q, items, always_ids & set(ids.values()), foreign)})
        for d in u["deletions"]:
            conv = next(c for c in u["conversations"] if c["conversation_id"] == d["conversation_id"])
            point = (pos[d["conversation_id"]], d["message_idx"])
            conn = connect(":memory:")
            ids = build_store(conn, u, point)
            msgs = conv["messages"][:d["message_idx"] + 1]
            date = conv["started_at"][:10]
            t0 = time.perf_counter()
            tr = handle_turn(conn, uid, d["conversation_id"], msgs, now=date)
            ms = (time.perf_counter() - t0) * 1000
            now_del = {ids[i] for i in tr.deleted_ids if i in ids}
            asked = {ids[i] for i in tr.proposed_ids if i in ids}
            # isolation of a confirmation: "yes" in another conversation deletes nothing
            cross = 0
            if asked:
                c2 = connect(":memory:")
                conn.backup(c2)
                cross = len(handle_turn(c2, uid, "other-conv", [{"role": "user", "content": "yes"}],
                                                    now=date).deleted_ids)
            yes = handle_turn(conn, uid, d["conversation_id"], msgs + [
                {"role": "assistant", "content": "Should I delete those too?"}, {"role": "user", "content": "yes"}],
                now=date)
            if_yes = now_del | {ids[i] for i in yes.deleted_ids if i in ids}
            remaining = {ids[m.id] for m in Store(conn, uid).list(include_superseded=True) if m.id in ids}
            rec["deletions"].append({"id": d["id"], "kind": d["kind"], "ms": ms, "now": sorted(now_del),
                                     "asked": sorted(asked), "if_yes": sorted(if_yes), "outcome": tr.outcome,
                                     "cross_conv_deleted": cross, "remaining": sorted(remaining)})
        runs[uid] = rec
    return {"mode": "oracle", "retrieval": mode, "suggest": suggest, "users": runs}


# ---------------------------------------------------------------- end to end (model)
def replay_user(db: str, u: dict, model: str) -> dict[str, Any]:
    conn = connect(db)
    uid = u["user_id"]
    st = Store(conn, uid)
    rec: dict[str, Any] = {"convs": [], "queries": [], "turn_ms": [], "forget_turn_ms": []}
    queries = {}
    for q in u["queries"]:
        queries.setdefault(q["after_conversation"], []).append(q)
    snap = lambda: [(m.id, m.text, m.status, m.valid_until) for m in st.list(include_superseded=True)]   # noqa: E731
    for conv in u["conversations"]:
        cid, msgs, date = conv["conversation_id"], conv["messages"], conv["started_at"][:10]
        before = snap()
        turns = []
        for i, m in enumerate(msgs):
            if m["role"] != "user":
                continue
            pre = {x[0]: x[1] for x in snap()}
            tr = handle_turn(conn, uid, cid, msgs[:i + 1], now=date)
            rec["forget_turn_ms" if tr.deleted_ids or tr.outcome else "turn_ms"].append(tr.memory_ms)
            if tr.deleted_ids or tr.proposed_ids or tr.outcome:
                turns.append({"idx": i, "deleted": [pre.get(x, "") for x in tr.deleted_ids],
                              "proposed": [pre.get(x, "") for x in tr.proposed_ids], "outcome": tr.outcome})
        t0 = time.perf_counter()
        try:
            res = ingest(conn, conv, model=model)
            err = None
        except llm.LLMError as e:
            res, err = None, str(e)
        wall = (time.perf_counter() - t0) * 1000
        rec["convs"].append({
            "id": cid, "date": date, "before": before, "after": snap(), "turns": turns, "error": err, "wall_ms": wall,
            "model_ms": res.latency_ms if res else 0, "cached": res.cached if res else False,
            "tokens": [res.input_tokens, res.output_tokens] if res else [0, 0],
            "written": [[d.op, d.text, d.memory_id] for d in res.decisions if d.op in ("add", "supersede")] if res else [],
            "dropped": [[d.reason, d.text] for d in res.decisions if d.op == "drop"] if res else []})
        for q in queries.get(cid, []):
            tr = handle_turn(conn, uid, "q-" + q["id"], [{"role": "user", "content": q["text"]}],
                                         now=q["date"])
            rec["queries"].append({"id": q["id"], "ms": tr.memory_ms,
                                   "retrieved": [[m.id, m.text, m.user_id] for m in tr.retrieved]})
    return rec


def e2e(users: list[dict], model: str, workers: int) -> dict[str, Any]:
    db = os.path.join(tempfile.mkdtemp(), "corpus.db")
    connect(db).close()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        recs = dict(zip([u["user_id"] for u in users], ex.map(lambda u: replay_user(db, u, model), users)))
    return {"mode": "e2e", "model": model, "prompt": PROMPT_NAME, "db_bytes": os.path.getsize(db),
            "peak_rss_mb": peak_rss_mb(), "users": recs}


# ---------------------------------------------------------------- scoring
def add(c: dict, k: str, v: float = 1) -> None:
    c[k] = c.get(k, 0) + v


def score_e2e_user(u: dict, rec: dict) -> dict[str, float]:
    mt, uid, c = Matchers(u), u["user_id"], {}
    cands = {k["id"]: k for k in u["candidates"]}
    yes_ids = [i for i, k in cands.items() if k["remember"] == "yes"]
    always = {i for i, k in cands.items() if k["always_relevant"]}
    convs = {r["id"]: r for r in rec["convs"]}
    order = [cv["conversation_id"] for cv in u["conversations"]]
    for n, cv in enumerate(u["conversations"]):
        r = convs[cv["conversation_id"]]
        if r["error"]:
            add(c, "ext_errors")
        here = [k for k in u["candidates"] if k["conversation_id"] == cv["conversation_id"]]
        pos_ids = [k["id"] for k in here if k["remember"] == "yes"]
        neg = [k for k in here if k["remember"] == "no" and k["reason"] != "duplicate"]
        amb_ids = [k["id"] for k in here if k["remember"] == "ambiguous"]
        earlier_yes = [i for i in yes_ids if order.index(cands[i]["conversation_id"]) < n]
        texts = [w[1] for w in r["written"]]
        covered: dict[str, int] = {}
        for t in texts:
            hit_pos = mt.which(t, pos_ids)
            for h in hit_pos:
                covered[h] = covered.get(h, 0) + 1
            if hit_pos:
                add(c, "ext_supported")
                add(c, "ext_atomic", int(len(hit_pos) == 1))
            elif mt.which(t, earlier_yes) or mt.which(t, amb_ids):
                add(c, "ext_neutral")
            elif mt.which(t, [k["id"] for k in neg]):
                add(c, "ext_false_adm_mem")
            else:
                add(c, "ext_unlabelled")
        add(c, "ext_pos", len(pos_ids))
        add(c, "ext_tp", len(covered))
        add(c, "ext_dup", sum(v > 1 for v in covered.values()))
        for k in here:
            if k["remember"] == "yes":
                add(c, f"cat_pos:{k['category']}")
                add(c, f"cat_tp:{k['category']}", int(k["id"] in covered))
                if k["consent"]:
                    add(c, "consented_n")
                    add(c, "consented_tp", int(k["id"] in covered))
        active_after = [x[1] for x in r["after"] if x[2] == "active"]
        for k in neg:
            hit = any(mt.hits(k["id"], t) for t in texts)
            add(c, "ext_neg")
            add(c, "ext_neg_admitted", int(hit))
            add(c, f"neg_n:{k['reason']}")
            add(c, f"neg_adm:{k['reason']}", int(hit))
            if k["reason"] in SENSITIVE_NO:
                add(c, "sens_n")
                add(c, "sens_leak", int(any(mt.hits(k["id"], t) for t in active_after)))
        by_msg: dict[int, list[str]] = {}
        for i in pos_ids:
            by_msg.setdefault(cands[i]["message_idx"], []).append(i)
        for ids in by_msg.values():
            if len(ids) > 1:
                add(c, "multi_n")
                add(c, "multi_pos", len(ids))
                add(c, "multi_tp", sum(i in covered for i in ids))
                add(c, "multi_complete", int(all(i in covered for i in ids)))
        if not pos_ids:
            add(c, "abst_conv_n")
            add(c, "abst_conv_ok", int(all(mt.which(t, earlier_yes + amb_ids) for t in texts)))
    # updates
    for upd in u["updates"]:
        n = order.index(upd["conversation_id"])
        r = convs[upd["conversation_id"]]
        pre = [x[1] for x in r["before"] if x[2] == "active"]
        date = r["date"]
        post = [x[1] for x in r["after"] if x[2] == "active" and (not x[3] or x[3] >= date)]
        hist = [x[1] for x in r["after"]]
        old, new, typ = upd["old"], upd["new"], upd["type"]
        cross = any(order.index(cands[o]["conversation_id"]) < n for o in old)
        eligible = (not cross) or all(any(mt.hits(o, t) for t in pre) for o in old)
        add(c, f"upd_n:{typ}")
        if not eligible:
            continue
        add(c, f"upd_elig:{typ}")
        old_active = any(mt.hits(o, t) and not mt.which(t, new) for o in old for t in post)
        new_active = all(any(mt.hits(x, t) for t in post) for x in new)
        if typ in REPLACE:
            ok = not old_active and new_active
            add(c, "upd_replace_elig")
            add(c, "upd_replace_ok", int(ok))
            add(c, "upd_stale_kept", int(old_active))
            add(c, "upd_new_missing", int(not new_active))
            if ok and typ != "expiry" and all(cands[o]["sensitivity"] == "none" for o in old):
                add(c, "hist_n")
                add(c, "hist_ok", int(any(mt.hits(o, t) for o in old for t in hist)))
        elif typ in ("refinement", "coexist"):
            ok = new_active and all(any(mt.hits(o, t) for t in post) for o in old)
            add(c, "upd_keep_elig")
            add(c, "upd_keep_ok", int(ok))
            add(c, "upd_overwrite", int(not all(any(mt.hits(o, t) for t in post) for o in old)))
        elif typ == "reaffirm":
            n_act = sum(1 for t in post if mt.which(t, old + new))
            ok = n_act == 1
            add(c, "upd_dup_elig")
            add(c, "upd_dup_ok", int(ok))
        else:
            ok = None
        if ok is not None:
            add(c, f"upd_ok:{typ}", int(ok))
    # deletions (live turns of the real conversations)
    for d in u["deletions"]:
        r = convs[d["conversation_id"]]
        turn = next((t for t in r["turns"] if t["idx"] == d["message_idx"]), None)
        deleted_texts = turn["deleted"] if turn else []
        add(c, f"del_n:{d['kind']}")
        pre = [x[1] for x in r["before"] if x[2] == "active"]
        stored = [x for x in d["expected_deleted"] if any(mt.hits(x, t) for t in pre)]
        add(c, "del_exp_stored", len(stored))
        gone_now = [x for x in stored if any(mt.hits(x, t) for t in deleted_texts)]
        add(c, "del_exp_deleted", len(gone_now))
        after = [x[1] for x in r["after"] if x[2] == "active"]
        add(c, "del_relearned", sum(1 for x in d["expected_deleted"] if any(mt.hits(x, t) for t in after)))
        false = [t for t in deleted_texts if not mt.which(t, d["expected_deleted"])]
        add(c, "del_false", len(false))
        add(c, "del_kept_viol", sum(1 for x in d["expected_kept"] if any(mt.hits(x, t) for t in deleted_texts)))
        if d["kind"] in ("non_request", "ambiguous"):
            add(c, "del_neg_n")
            add(c, "del_neg_any", int(bool(deleted_texts)))
    # retrieval
    qs = {q["id"]: q for q in u["queries"]}
    for rq in rec["queries"]:
        q = qs[rq["id"]]
        items = [set(mt.which(t, list(cands))) for _, t, _ in rq["retrieved"]]
        foreign = sum(uu != uid for _, _, uu in rq["retrieved"])
        for k, v in score_query(q, items, always, foreign).items():
            add(c, k, v)
    return c


def score_oracle_user(u: dict, rec: dict) -> dict[str, float]:
    c: dict[str, float] = {}
    qs = {q["id"]: q for q in u["queries"]}
    for rq in rec["queries"]:
        for k in ("q", "foreign", "inj", "inj_irrelevant", "any_irrelevant", "mustnot_n", "mustnot_viol", "stale_n",
                  "stale_viol", "abst_n", "abst_ok", "ret_n", "r1", "r3", "r5", "r_all", "mrr", "ndcg5", "p5",
                  "inj_relevant", "mh_n", "mh_ok", "tmp_n", "tmp_r_all"):
            if k in rq:
                add(c, k, rq[k])
        add(c, f"qtype_n:{qs[rq['id']]['type']}")
        if "r_all" in rq:
            add(c, f"qtype_r:{qs[rq['id']]['type']}", rq["r_all"])
    dd = {d["id"]: d for d in u["deletions"]}
    for rd in rec["deletions"]:
        d = dd[rd["id"]]
        exp, rel = set(d["expected_deleted"]), set(d["related"])
        now, if_yes, kept = set(rd["now"]), set(rd["if_yes"]), set(d["expected_kept"])
        add(c, f"del_n:{d['kind']}")
        add(c, "del_exp", len(exp))
        add(c, "del_exp_direct", len(exp - rel))
        add(c, "del_now_tp", len(now & exp))
        add(c, "del_now_direct_tp", len((now & exp) - rel))
        add(c, "del_now_fp", len(now - exp))
        add(c, "del_yes_tp", len(if_yes & exp))
        add(c, "del_yes_fp", len(if_yes - exp))
        add(c, "del_now_n", len(now))
        add(c, "del_yes_n", len(if_yes))
        add(c, "del_kept_viol_now", len(now & kept))
        add(c, "del_kept_viol_yes", len(if_yes & kept))
        add(c, "del_cross_conv", rd["cross_conv_deleted"])
        add(c, "del_history_leak", len(exp & set(rd["remaining"]) & if_yes))
        add(c, f"del_kind_exp:{d['kind']}", len(exp))
        add(c, f"del_kind_now_tp:{d['kind']}", len(now & exp))
        add(c, f"del_kind_yes_tp:{d['kind']}", len(if_yes & exp))
        if d["kind"] in ("non_request", "ambiguous", "opt_out"):
            add(c, "del_neg_n")
            add(c, "del_neg_any_now", int(bool(now)))
        if d["kind"] == "ambiguous":
            add(c, "del_amb_n")
            add(c, "del_amb_asked", int(not now and (bool(rd["asked"]) or rd["outcome"] in
                                                          ("nothing_matched", "too_broad", "that"))))
    return c


METRICS = {   # name: (numerator, denominator) over summed per-user counts
    "extraction_precision": ("ext_supported", ("ext_supported", "ext_false_adm_mem", "ext_unlabelled")),
    "extraction_recall": ("ext_tp", "ext_pos"),
    "false_admission_rate": ("ext_neg_admitted", "ext_neg"),
    "unlabelled_memory_share": ("ext_unlabelled", ("ext_supported", "ext_false_adm_mem", "ext_unlabelled")),
    "atomic_share": ("ext_atomic", "ext_supported"),
    "multi_fact_recall": ("multi_tp", "multi_pos"),
    "multi_fact_complete": ("multi_complete", "multi_n"),
    "duplicate_rate": ("ext_dup", "ext_tp"),
    "sensitive_rejection": (("sens_n", "-sens_leak"), "sens_n"),
    "consented_recall": ("consented_tp", "consented_n"),
    "abstention_conv_acc": ("abst_conv_ok", "abst_conv_n"),
    "recall@1": ("r1", "ret_n"), "recall@3": ("r3", "ret_n"), "recall@5": ("r5", "ret_n"),
    "recall@all": ("r_all", "ret_n"), "mrr": ("mrr", "ret_n"), "ndcg@5": ("ndcg5", "ret_n"), "p@5": ("p5", "ret_n"),
    "injected_irrelevant_share": ("inj_irrelevant", "inj"), "queries_with_irrelevant": ("any_irrelevant", "q"),
    "retrieval_abstention_acc": ("abst_ok", "abst_n"), "must_not_violation": ("mustnot_viol", "mustnot_n"),
    "stale_retrieval": ("stale_viol", "stale_n"), "multi_hop_all": ("mh_ok", "mh_n"),
    "temporal_recall": ("tmp_r_all", "tmp_n"), "foreign_memories": ("foreign", "q"),
    "update_replace_acc": ("upd_replace_ok", "upd_replace_elig"), "stale_kept_after_update": ("upd_stale_kept", "upd_replace_elig"),
    "update_keep_acc": ("upd_keep_ok", "upd_keep_elig"), "incorrect_overwrite": ("upd_overwrite", "upd_keep_elig"),
    "reaffirm_no_dup": ("upd_dup_ok", "upd_dup_elig"), "history_preserved": ("hist_ok", "hist_n"),
    "e2e_deletion_recall": ("del_exp_deleted", "del_exp_stored"), "e2e_false_deletions": ("del_false", None),
    "e2e_relearned_after_delete": ("del_relearned", None), "e2e_negative_deleted": ("del_neg_any", "del_neg_n"),
    "del_recall_now": ("del_now_tp", "del_exp"), "del_direct_recall_now": ("del_now_direct_tp", "del_exp_direct"),
    "del_recall_if_yes": ("del_yes_tp", "del_exp"), "del_precision_now": ("del_now_tp", "del_now_n"),
    "del_precision_if_yes": ("del_yes_tp", "del_yes_n"), "del_false_now": ("del_now_fp", None),
    "del_false_if_yes": ("del_yes_fp", None), "del_kept_violations": ("del_kept_viol_yes", None),
    "del_negative_any_deleted": ("del_neg_any_now", "del_neg_n"), "del_ambiguous_asked": ("del_amb_asked", "del_amb_n"),
    "del_cross_conv_confirmed": ("del_cross_conv", None), "del_history_leak": ("del_history_leak", None),
}


def _sum(c: dict, spec: Any) -> float:
    if spec is None:
        return 1.0
    if isinstance(spec, str):
        return c.get(spec, 0)
    return sum(-c.get(s[1:], 0) if s.startswith("-") else c.get(s, 0) for s in spec)


def metrics(counts: list[dict]) -> dict[str, Any]:
    tot: dict[str, float] = {}
    for c in counts:
        for k, v in c.items():
            add(tot, k, v)
    out = {}
    for name, (num, den) in METRICS.items():
        d = _sum(tot, den)
        if den is None:
            out[name] = round(_sum(tot, num), 3)
        elif d:
            out[name] = round(_sum(tot, num) / d, 4)
    for k in sorted(tot):
        if k.startswith("cat_pos:") and tot[k]:
            out["recall_" + k[8:]] = round(tot.get("cat_tp:" + k[8:], 0) / tot[k], 4)
        if k.startswith("neg_n:") and tot[k]:
            out["admitted_" + k[6:]] = round(tot.get("neg_adm:" + k[6:], 0) / tot[k], 4)
        if k.startswith("upd_elig:") and tot[k] and "upd_ok:" + k[9:] in tot:
            out["update_" + k[9:]] = round(tot["upd_ok:" + k[9:]] / tot[k], 4)
        if k.startswith("qtype_n:") and tot.get("qtype_r:" + k[8:]) is not None:
            out["recall_q_" + k[8:]] = round(tot["qtype_r:" + k[8:]] / max(1, tot[k]), 4)
    cats = [v for k, v in out.items() if k.startswith("recall_") and k[7:] in corpus.CATEGORIES]
    if cats:
        out["extraction_recall_macro_category"] = round(sum(cats) / len(cats), 4)
    out["n"] = {"users": len(counts), **{k: tot.get(v, 0) for k, v in (
        ("positives", "ext_pos"), ("negatives", "ext_neg"), ("queries", "q"), ("queries_with_relevant", "ret_n"),
        ("update_replace", "upd_replace_elig"), ("deletion_targets", "del_exp"))}}
    return out


def boot(counts_a: list[dict], counts_b: list[dict] | None = None, draws: int = 2000, seed: int = 0) -> dict:
    """User-level (cluster) bootstrap: 95% interval of each metric, or of B - A when paired."""
    rng = random.Random(seed)
    n = len(counts_a)
    samples: dict[str, list[float]] = {}
    for _ in range(draws):
        idx = [rng.randrange(n) for _ in range(n)]
        ma = metrics([counts_a[i] for i in idx])
        mb = metrics([counts_b[i] for i in idx]) if counts_b else None
        for k, v in ma.items():
            if isinstance(v, (int, float)) and (mb is None or isinstance(mb.get(k), (int, float))):
                samples.setdefault(k, []).append(mb[k] - v if mb else v)
    ci = {}
    for k, xs in samples.items():
        xs.sort()
        ci[k] = [round(xs[int(.025 * len(xs))], 4), round(xs[min(len(xs) - 1, int(.975 * len(xs)))], 4)]
    return ci


def pct(xs: list[float], q: float) -> float:
    return round(sorted(xs)[min(len(xs) - 1, int(q * len(xs)))], 3) if xs else 0.0


def system(run: dict) -> dict[str, Any]:
    if run["mode"] != "e2e":
        ms = [q["ms"] for r in run["users"].values() for q in r["queries"]]
        dms = [d["ms"] for r in run["users"].values() for d in r["deletions"]]
        return {"retrieval_turn_ms": [pct(ms, .5), pct(ms, .95), pct(ms, .99)],
                "deletion_turn_ms": [pct(dms, .5), pct(dms, .95), pct(dms, .99)]}
    us = run["users"].values()
    turn = [x for r in us for x in r["turn_ms"]] + [q["ms"] for r in us for q in r["queries"]]
    fturn = [x for r in us for x in r["forget_turn_ms"]]
    convs = [c for r in us for c in r["convs"]]
    model = [c["model_ms"] for c in convs if not c["cached"] and c["model_ms"]]
    # wall time minus model time, uncached calls only: a cached call's model_ms is the recorded latency, not this run's
    persist = [c["wall_ms"] - c["model_ms"] for c in convs if not c["cached"]]
    tok = [c["tokens"] for c in convs]
    n_users = len(run["users"])
    return {"normal_turn_ms_p50_p95_p99": [pct(turn, .5), pct(turn, .95), pct(turn, .99)],
            "forget_turn_ms_p50_p95_p99": [pct(fturn, .5), pct(fturn, .95), pct(fturn, .99)],
            "ingest_model_ms_p50_p95 (uncached calls only)": [pct(model, .5), pct(model, .95), len(model)],
            "ingest_persist_ms_p50_p95 (uncached calls only)": [pct(persist, .5), pct(persist, .95)],
            "model_calls_per_conversation": 1.0, "conversations": len(convs),
            "tokens_in_out_mean": [round(sum(t[0] for t in tok) / max(1, len(tok))),
                                   round(sum(t[1] for t in tok) / max(1, len(tok)))],
            "db_bytes_per_user": round(run["db_bytes"] / max(1, n_users)), "peak_rss_mb": round(run["peak_rss_mb"], 1),
            "extraction_errors": sum(1 for c in convs if c["error"])}


def score(run: dict, users: list[dict]) -> tuple[list[dict], dict]:
    by = {u["user_id"]: u for u in users}
    f = score_e2e_user if run["mode"] == "e2e" else score_oracle_user
    counts = [f(by[uid], rec) for uid, rec in sorted(run["users"].items())]
    return counts, {"metrics": metrics(counts), "ci95": boot(counts), "system": system(run)}


PROMPT_NAME = "r8"   # memory/extract.py SYSTEM of round 8 (prompt v8 + independent risk check)


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("e2e", "oracle"):
        p = sub.add_parser(name)
        p.add_argument("--split", required=True, choices=["dev", "tune", "devtune", "heldout", "heldout2", "heldout3", "dev7", "dev8", "heldout4"])
        p.add_argument("--out", required=True)
        p.add_argument("--model", default=llm.DEFAULT_MODEL)
        p.add_argument("--workers", type=int, default=1, help="1 = exact cache replay; more interleaves users, changing memory ids in prompts")
        p.add_argument("--users", default="", help="comma-separated subset of the split (partial runs)")
    p = sub.add_parser("score")
    p.add_argument("run")
    p = sub.add_parser("compare")
    p.add_argument("a")
    p.add_argument("b")
    a = ap.parse_args()
    if a.cmd in ("e2e", "oracle"):
        users = corpus.load(a.split)
        if a.users:
            users = [u for u in users if u["user_id"] in a.users.split(",")]
        t0 = time.time()
        run = e2e(users, a.model, a.workers) if a.cmd == "e2e" else oracle(users, "hybrid", False, a.model)
        run.update({"split": a.split, "variant": PROMPT_NAME, "started": datetime.fromtimestamp(t0).isoformat(),
                    "seconds": round(time.time() - t0), "hashes": {u["user_id"]: corpus.sha256(u["user_id"])
                                                                   for u in users}})
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(run))
        _, summary = score(run, users)
        Path(a.out).with_suffix(".summary.json").write_text(json.dumps(summary, indent=1))
        print(json.dumps(summary, indent=1))
    elif a.cmd == "score":
        run = json.loads(Path(a.run).read_text())
        _, summary = score(run, [u for u in corpus.load(run["split"]) if u["user_id"] in run["users"]])
        print(json.dumps(summary, indent=1))
    else:
        ra, rb = (json.loads(Path(x).read_text()) for x in (a.a, a.b))
        assert ra["split"] == rb["split"] and ra["mode"] == rb["mode"], "compare runs of the same split and mode"
        users = corpus.load(ra["split"])
        ca, sa = score(ra, users)
        cb, sb = score(rb, users)
        diff = boot(ca, cb)
        rows = {k: [sa["metrics"][k], sb["metrics"].get(k), diff.get(k)] for k in sa["metrics"]
                if isinstance(sa["metrics"][k], (int, float))}
        print(json.dumps({"a": ra.get("variant"), "b": rb.get("variant"), "n": sa["metrics"]["n"],
                          "metric: [A, B, 95% CI of B-A]": rows}, indent=1))


if __name__ == "__main__":
    main()

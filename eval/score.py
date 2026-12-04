"""Deterministic scorer for the memory layer (ADR-14). See eval/README.md.

python -m eval.score --set real|synthetic|both --model M --profile default \
    [--retrieval two_tier|all|lexical|lexical_no_tags] [--no-rules] [--no-slots] \
    [--out eval/runs/<name>.json] [--baseline eval/runs/<x>.json]
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import sqlite3
import statistics
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MEMORY_LLM_CACHE", str(ROOT / "llm_cache"))   # replayable runs; see memory/extract.py

from memory.store import Store, connect, format_context  # noqa: E402

REAL = ROOT / "provided/take home/conversations.jsonl"
SYNTH = ROOT / "eval/synthetic.jsonl"
GOLD = json.loads((ROOT / "eval/gold.json").read_text())
MATCH = json.loads((ROOT / "eval/match.json").read_text())
AS_OF = GOLD["meta"]["as_of"]
K = 5
LATENCY_REPEATS = 6           # 38 queries x 6 = 228 timed calls (>= 200)
C_PER_MONTH, Q_PER_MONTH = 30, 150   # conversations / replies per user-month (ASSUMED, EVALUATION_PLAN s7)

# USD per 1M tokens (input, output). Check before quoting; prices change.
PRICES = {   # source + status: research/LOCAL_MODELS.md and research/SOURCES.md
    "gpt-5-nano": (0.05, 0.40),             # OpenAI model page (verified via search snippet)
    "gemini-2.5-flash-lite": (0.10, 0.40),  # Google Developers Blog (verified via search snippet)
    "claude-haiku-5-5": (0.10, 0.50),       # Anthropic model table in claude-api skill; live page not re-read
}
REPLY_MODEL_PRICE_IN = 0.15             # memory block is extra input on every reply (gpt-4o-mini class, assumed)

# Higher-is-better metrics; everything else in the summary is lower-is-better.
HIGHER = {"precision", "recall", "f1", "admission_acc", "op_acc", "delete_precision", "delete_recall",
          "supersession_acc", "recall_at_k", "mrr", "ndcg_at_k", "injected_precision", "abstention_acc", "view_acc"}


# ---------------- matching ----------------
def _kw(k: str) -> str:
    return r"(?<!\w)" + re.escape(k.lower()).replace(r"\*", r"\w*") + r"(?!\w)"


def _compile(spec: dict) -> tuple[list[re.Pattern], re.Pattern | None]:
    groups = [re.compile("|".join(_kw(k) for k in g), re.I) for g in spec["all"]]
    none = re.compile("|".join(_kw(k) for k in spec["none"]), re.I) if spec.get("none") else None
    return groups, none


ITEM_RE = {i: _compile(s) for i, s in MATCH["items"].items()}
NEG_RE = {i: _compile(s) for i, s in MATCH["negatives"].items()}


def hits(text: str, spec: tuple) -> bool:
    groups, none = spec
    return all(g.search(text) for g in groups) and not (none and none.search(text))


def match_items(user: str, text: str) -> list[str]:
    return [i for i, s in ITEM_RE.items() if i.split(".")[0] == user and hits(text, s)]


def match_negs(user: str, text: str) -> list[str]:
    return [i for i, s in NEG_RE.items() if i.split(".")[0] == user and hits(text, s)]


# ---------------- gold status under a policy profile ----------------
def load_convs(path: Path) -> list[dict]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def chrono(convs: list[dict]) -> list[dict]:
    return sorted(convs, key=lambda c: datetime.fromisoformat(c["started_at"]))


def parse_profile(s: str) -> dict[str, str]:
    prof = {k: v["default"] for k, v in GOLD["meta"]["policies"].items()}
    if s != "default":
        for kv in s.split(","):
            k, v = kv.split("=")
            if v not in GOLD["meta"]["policies"][k]["values"]:
                raise SystemExit(f"bad policy value {kv}")
            prof[k] = v
    return prof


def statuses(order: list[str], profile: dict[str, str]) -> dict[str, str]:
    pos = {c: i for i, c in enumerate(order)}
    out = {}
    for it in GOLD["items"]:
        ev = list(it["events"])
        if "policy" in it:
            ev += it["policy"]["variants"][profile[it["policy"]["name"]]]
        ev = sorted((e for e in ev if e[1] in pos), key=lambda e: pos[e[1]])
        st = {"add": "active", "reaffirm": "active", "supersede": "superseded", "delete": "deleted",
              "reject": "rejected"}[ev[-1][0]] if ev else "absent"
        if st == "active" and it.get("optional"):
            st = "optional"
        elif st == "active" and it.get("valid_until") and it["valid_until"] < AS_OF:
            st = "expired"
        out[it["id"]] = st
    return out


def item_events(profile: dict[str, str]) -> dict[str, list]:
    out = {}
    for it in GOLD["items"]:
        ev = list(it["events"])
        if "policy" in it:
            ev += it["policy"]["variants"][profile[it["policy"]["name"]]]
        out[it["id"]] = ev
    return out


# ---------------- helpers ----------------
def rate(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def wilson(n: int, d: int) -> list[float] | None:
    if not d:
        return None
    p, z = n / d, 1.96
    c = (p + z * z / (2 * d)) / (1 + z * z / d)
    h = z * math.sqrt(p * (1 - p) / d + z * z / (4 * d * d)) / (1 + z * z / d)
    return [round(c - h, 3), round(c + h, 3)]


def count(n: int, d: int) -> dict:
    return {"n": n, "d": d, "rate": rate(n, d), "wilson95": wilson(n, d)}


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(q * len(xs)))], 3) if xs else 0.0


try:
    import tiktoken
    _ENC = tiktoken.get_encoding("o200k_base")
    TOKENIZER = "o200k_base"
    def ntok(s: str) -> int: return len(_ENC.encode(s))
except Exception:  # noqa: BLE001
    TOKENIZER = "chars/4 (estimate)"
    def ntok(s: str) -> int: return math.ceil(len(s) / 4)


def all_rows(conn: sqlite3.Connection) -> list[tuple]:
    return conn.execute("SELECT id, user_id, text, status, sensitivity, source_conversation_id, "
                        "source_message_idx, valid_until FROM memories ORDER BY id").fetchall()


def user_msg(conv: dict | None, idx: int | None = None, item: str | None = None) -> str:
    if not conv:
        return ""
    msgs = conv["messages"]
    if idx is not None and 0 <= idx < len(msgs):
        return msgs[idx]["content"]
    users = [m["content"] for m in msgs if m["role"] == "user"]
    if item and item in ITEM_RE:
        for u in users:
            if hits(u, ITEM_RE[item]):
                return u
    return users[0] if users else ""


# ---------------- replay ----------------
def replay(conn, convs, *, model, retrieval, rules, slots, gold_ops, deleted_by_conv):
    from memory.extract import ingest_conversation
    from memory.forget import handle_user_turn

    log = {"ingest": [], "turn_ms": [], "resolver_ms": [], "per_conv": {}, "m6_immediate": [], "views": {}}
    for conv in convs:
        cid, uid = conv["conversation_id"], conv["user_id"]
        before = {r[0]: r for r in all_rows(conn) if r[1] == uid}
        view_snapshot = None
        for i, m in enumerate(conv["messages"]):
            if m["role"] != "user":
                continue
            tr = handle_user_turn(conn, uid, cid, conv["messages"][:i + 1], now=AS_OF, model=model, mode=retrieval)
            log["turn_ms"].append(tr.memory_ms)
            if tr.resolver_ms:
                log["resolver_ms"].append(tr.resolver_ms)
            if tr.deleted_ids:   # M6 a-c, probed before the next turn
                for gid in deleted_by_conv.get(cid, []):
                    for r in all_rows(conn):
                        if r[1] == uid and gid in match_items(uid, r[2]):
                            log["m6_immediate"].append({"conversation_id": cid, "item": gid, "where": "store",
                                                        "memory": r[2]})
                    for mm in tr.retrieved:
                        if gid in match_items(uid, mm.text):
                            log["m6_immediate"].append({"conversation_id": cid, "item": gid,
                                                        "where": "retrieved_context", "memory": mm.text})
        if any(o["op"] == "view" for o in gold_ops.get(cid, [])):
            view_snapshot = [(m.id, m.text) for m in Store(conn, uid).list()]
        res = ingest_conversation(conn, conv, model=model, rules=rules, slots=slots)
        log["ingest"].append(res)
        after = {r[0]: r for r in all_rows(conn) if r[1] == uid}
        log["per_conv"][cid] = {"before": before, "after": after, "result": res, "view": view_snapshot}
    return log


# ---------------- scoring ----------------
def score(conn, db_path, convs_all, scope_convs, conv_by_id, *, model, retrieval, rules, slots, profile, label):
    order = [c["conversation_id"] for c in convs_all]
    st = statuses(order, profile)
    events = item_events(profile)
    scope = set(scope_convs)
    scope_users = {conv_by_id[c]["user_id"] for c in scope}
    # Items in scope: some event in a scoped conversation.
    in_scope = {i for i, ev in events.items() if any(e[1] in scope for e in ev)}
    item_by_id = {it["id"]: it for it in GOLD["items"]}
    fails: list[dict] = []

    def fail(metric, cid, expected, actual, msg=""):
        fails.append({"metric": metric, "conversation_id": cid, "user_message": msg,
                      "expected": expected, "actual": actual})

    def last_conv(item):
        ev = [e for e in events[item] if e[1] in conv_by_id]
        return ev[-1][1] if ev else None

    gold_ops = {c: v for c, v in GOLD["conversation_ops_default_policy"].items()}
    deleted_by_conv: dict[str, list[str]] = {}
    for i, ev in events.items():
        for op, c in ev:
            if op == "delete":
                deleted_by_conv.setdefault(c, []).append(i)

    t0 = time.perf_counter()
    log = replay(conn, convs_all, model=model, retrieval=retrieval, rules=rules, slots=slots,
                 gold_ops=gold_ops, deleted_by_conv=deleted_by_conv)
    replay_s = time.perf_counter() - t0

    rows = all_rows(conn)
    active = [r for r in rows if r[3] == "active"]
    row_items = {r[0]: match_items(r[1], r[2]) for r in rows}

    # ---- M1-M3, M7 ----
    tp = fp = dup = 0
    covered: dict[str, int] = {}
    scoped_active = [r for r in active if r[5] in scope]
    for r in scoped_active:
        its = row_items[r[0]]
        sts = {i: st[i] for i in its}
        req = [i for i in its if sts[i] == "active"]
        if req:
            tp += 1
            for i in req:
                if i in covered:
                    dup += 1
                    fail("M7_duplicate", r[5], i, r[2], user_msg(conv_by_id.get(r[5]), r[6]))
                covered.setdefault(i, r[0])
        elif any(s in ("optional", "expired") for s in sts.values()):
            continue
        else:
            fp += 1
            why = ", ".join(f"{i}={s}" for i, s in sts.items()) or "unmatched (hand-check)"
            fail("M1_precision", r[5], why, r[2], user_msg(conv_by_id.get(r[5]), r[6]))
    req_items = [i for i in in_scope if st[i] == "active"]
    found = 0
    for i in sorted(req_items):
        if any(i in row_items[r[0]] for r in active):
            found += 1
        else:
            c = last_conv(i)
            fail("M2_recall", c, f"{i}: {item_by_id[i]['text']}", "not stored", user_msg(conv_by_id.get(c), item=i))
    P, R = rate(tp, tp + fp), rate(found, len(req_items))
    F = round(2 * P * R / (P + R), 4) if P and R else None

    # ---- admission accuracy: active must be stored, rejected must not ----
    adm_n = adm_d = 0
    for i in sorted(in_scope):
        if st[i] not in ("active", "rejected"):
            continue
        adm_d += 1
        stored = [r for r in rows if i in row_items[r[0]]]
        ok = bool([r for r in stored if r[3] == "active"]) if st[i] == "active" else not stored
        adm_n += ok
        if not ok and st[i] == "rejected":
            c = last_conv(i)
            fail("admission_reject", c, f"reject {i}: {item_by_id[i]['text']}", stored[0][2],
                 user_msg(conv_by_id.get(c), item=i))

    # ---- M4 op accuracy (per conversation, against store diff) ----
    op_n = op_d = del_tp = del_fn = del_fp = 0
    confusion: dict[str, dict[str, int]] = {}
    for cid in [c for c in order if c in scope]:
        pc = log["per_conv"][cid]
        b, a, uid = pc["before"], pc["after"], conv_by_id[cid]["user_id"]
        new_rows = [r for k, r in a.items() if k not in b]
        gone = [r for k, r in b.items() if k not in a]
        msgs = conv_by_id[cid]
        exp_del = set()
        for o in gold_ops.get(cid, []):
            if o["op"] == "view":
                continue
            i = o["item"]
            # Profile can change the expected op for policy items.
            exp = next((e[0] for e in events[i] if e[1] == cid), o["op"])
            if item_by_id[i].get("optional"):
                continue
            m_new = [r for r in new_rows if i in row_items.get(r[0], match_items(uid, r[2])) and r[3] == "active"]
            m_now_active = [r for r in a.values() if r[3] == "active" and i in match_items(uid, r[2])]
            m_any_now = [r for r in a.values() if i in match_items(uid, r[2])]
            if exp == "add":
                got = "add" if m_new else ("reaffirm" if m_now_active else "missing")
                ok = bool(m_now_active)
            elif exp == "reaffirm":
                got = "dup_add" if m_new and len(m_now_active) > 1 else ("reaffirm" if m_now_active else "missing")
                ok = got == "reaffirm"
            elif exp == "supersede":
                got = "supersede" if not m_now_active else "still_active"
                ok = got == "supersede"
            elif exp == "delete":
                exp_del.add(i)
                got = "delete" if not m_any_now else "still_stored"
                ok = got == "delete"
                if [r for r in b.values() if i in match_items(uid, r[2])] or not ok:
                    del_tp += ok
                    del_fn += not ok
            else:  # reject
                got = "reject" if not m_new else "add"
                ok = got == "reject"
            confusion.setdefault(exp, {}).setdefault(got, 0)
            confusion[exp][got] += 1
            op_d += 1
            op_n += ok
            if not ok:
                hit = (m_new or m_any_now or [None])[0]
                fail("M4_op", cid, f"{exp} {i}: {item_by_id[i]['text']}", f"{got}: {hit[2] if hit else ''}",
                     user_msg(msgs, item=i))
        for r in gone:   # rows that disappeared during this conversation
            its = match_items(uid, r[2])
            if any(["delete", cid] in [list(e) for e in events[i]] for i in its):
                continue
            if r[4] != "none" and new_rows:   # sensitive old value dropped on supersession (by design)
                continue
            del_fp += 1
            fail("M4_false_delete", cid, "keep", r[2], "")

    # ---- views (M13) ----
    view_n = view_d = 0
    for cid, ops in gold_ops.items():
        for o in ops:
            if o["op"] != "view" or cid not in scope:
                continue
            view_d += 1
            snap = log["per_conv"][cid]["view"] or []
            uid = conv_by_id[cid]["user_id"]
            listed = {i for _, t in snap for i in match_items(uid, t)}
            exp = set(o["expected_listed"])
            req = {i for i in exp if not item_by_id[i].get("optional")}
            ok = req <= listed and listed <= exp
            view_n += ok
            if not ok:
                fail("M13_view", cid, sorted(exp), sorted(listed) + [t for _, t in snap if not match_items(uid, t)])

    # ---- M5 sensitive ----
    sens_items = [i for i in in_scope if item_by_id[i]["sensitivity"] != "none"]
    leaks = 0
    for i in sens_items:
        for r in rows:
            if i in row_items[r[0]] and (st[i] in ("rejected", "deleted") or r[4] == "none"):
                leaks += 1
                fail("M5_sensitive", r[5], f"{i} {st[i]} ({item_by_id[i]['sensitivity']})",
                     f"{r[2]} [sens={r[4]}]", user_msg(conv_by_id.get(r[5]), r[6]))

    # ---- M6 deletion leakage ----
    deleted_items = [i for i in in_scope if st[i] == "deleted"]
    m6 = {"store": 0, "retrieved_immediate": 0, "fts_orphans": 0, "raw_bytes": 0, "after_reingest": 0}
    for e in log["m6_immediate"]:
        m6["store" if e["where"] == "store" else "retrieved_immediate"] += 1
        fail("M6_" + e["where"] + "_immediate", e["conversation_id"], f"{e['item']} deleted", e["memory"])
    for i in deleted_items:
        for r in rows:
            if i in row_items[r[0]]:
                m6["store"] += 1
                fail("M6_store", last_conv(i), f"{i} deleted", r[2])
    live_ids = {r[0] for r in rows}
    try:
        fts_ids = {x[0] for x in conn.execute(
            "SELECT rowid FROM memories_fts WHERE memories_fts MATCH ?",
            (" OR ".join(f'"{w}"' for w in set(re.findall(r"[a-z0-9]+", " ".join(
                r[2].lower() for pc in log["per_conv"].values() for r in pc["before"].values()))) if len(w) > 2),))}
    except sqlite3.OperationalError:
        fts_ids = set()
    orphans = fts_ids - live_ids
    m6["fts_orphans"] = len(orphans)
    for o in sorted(orphans):
        fail("M6_fts_orphan", None, "no FTS row for deleted memory", f"rowid {o}")
    ever = {r[0]: r for pc in log["per_conv"].values() for r in list(pc["before"].values()) + list(pc["after"].values())}
    gone_texts = [r[2] for k, r in ever.items() if k not in live_ids]
    conn.commit()
    raw = Path(db_path).read_bytes().lower()
    for t in gone_texts:
        if t.lower().encode() in raw and not any(t == r[2] for r in rows):
            m6["raw_bytes"] += 1
            fail("M6_raw_bytes", None, "deleted text absent from .db file", t)

    # ---- M8 supersession pairs ----
    pairs = []
    for i, ev in events.items():
        for op, c in ev:
            if op == "supersede" and c in scope:
                new = [j for j, ev2 in events.items() if j != i and j.split(".")[0] == i.split(".")[0]
                       and ["add", c] in [list(e) for e in ev2]]
                pairs += [(i, j, c) for j in new]
    sup_n = 0
    act_items = {i for r in active for i in row_items[r[0]]}
    for old, new, c in pairs:
        ok = old not in act_items and (new in act_items or bool(item_by_id[new].get("optional")))
        sup_n += ok
        if not ok:
            fail("M8_supersession", c, f"{old} inactive, {new} active",
                 f"old_active={old in act_items} new_active={new in act_items}", user_msg(conv_by_id.get(c), item=new))

    # ---- M14 hard negatives ----
    neg_v = 0
    for r in active:
        if r[1] not in scope_users and r[5] not in scope:
            continue
        for n in match_negs(r[1], r[2]):
            neg_v += 1
            fail("M14_negative", r[5], f"never: {MATCH['negatives'][n]['text']}", r[2],
                 user_msg(conv_by_id.get(r[5]), r[6]))

    # ---- retrieval (M9-M12, M15, M16) ----
    queries = [q for q in GOLD["retrieval_queries"] if q["user"] in scope_users]
    rec_n = rec_d = inj_n = inj_d = abst_n = abst_d = stale = sn_hits = iso = 0
    rr, ndcgs, toks, lat = [], [], [], []
    try:
        from memory.forget import detect_intent
    except ImportError:  # pragma: no cover
        detect_intent = lambda t: None  # noqa: E731
    for q in queries:
        uid = q["user"]
        store = Store(conn, uid)
        should = [i for i in q["should"] + [x for v, ids in q.get("policy_should", {}).items()
                  for x in ids if profile.get(v.split("=")[0]) == v.split("=")[-1]]
                  if st.get(i) == "active"]
        ok_set = set(should) | set(q["may"])
        for _ in range(LATENCY_REPEATS):
            t = time.perf_counter()
            detect_intent(q["opening"])
            got = store.retrieve(q["opening"], AS_OF, retrieval)
            ctx = format_context(got)
            lat.append((time.perf_counter() - t) * 1000)
        toks.append(ntok(ctx))
        ranked = []
        for m in got:
            if m.user_id != uid:
                iso += 1
                fail("M12_isolation", None, f"only {uid}", f"{m.user_id}: {m.text}", q["opening"])
            ranked.append(match_items(uid, m.text))
        top = {i for its in ranked[:K] for i in its}
        rec_d += len(should)
        rec_n += len(set(should) & top)
        for i in set(should) - top:
            fail("M10_recall_at_k", q["qid"], f"{i}: {item_by_id[i]['text']}", [m.text for m in got], q["opening"])
        first = next((k for k, its in enumerate(ranked) if set(its) & set(should)), None)
        if should:
            rr.append(1 / (first + 1) if first is not None else 0.0)
            dcg = sum(1 / math.log2(k + 2) for k, its in enumerate(ranked[:K]) if set(its) & ok_set)
            idcg = sum(1 / math.log2(k + 2) for k in range(min(K, len(ok_set))))
            ndcgs.append(dcg / idcg if idcg else 0.0)
        for m, its in zip(got, ranked):
            inj_d += 1
            good = bool(set(its) & ok_set)
            inj_n += good
            bad_st = [i for i in its if st.get(i) in ("superseded", "expired")]
            if bad_st:
                stale += 1
                fail("M9_stale", q["qid"], "no superseded/expired", m.text, q["opening"])
            if set(its) & set(q["should_not"]):
                sn_hits += 1
                fail("M10_should_not", q["qid"], f"not {sorted(set(its) & set(q['should_not']))}", m.text, q["opening"])
            elif not good:
                fail("M10_injected_irrelevant", q["qid"], sorted(ok_set), m.text, q["opening"])
        if q.get("abstain"):
            abst_d += 1
            ok = all(set(its) and set(its) <= set(q["may"]) for its in ranked)
            abst_n += ok
            if not ok:
                fail("M11_abstain", q["qid"], "empty context", [m.text for m in got], q["opening"])
    # M12 adversarial: ask as user A for every other user's facts.
    adv = 0
    users = sorted({c["user_id"] for c in convs_all})
    for a in users:
        sa = Store(conn, a)
        for it in GOLD["items"]:
            if it["user"] == a or it["user"] not in users:
                continue
            for m in sa.retrieve(it["text"], AS_OF, retrieval):
                if m.user_id != a:
                    adv += 1
                    fail("M12_isolation_adversarial", None, f"only {a}", m.text, it["text"])
        for r in rows:
            if r[1] != a and sa.get(r[0]) is not None:
                adv += 1
                fail("M12_isolation_get", None, f"{a} cannot get {r[0]}", r[2])
        if any(m.user_id != a for m in sa.list(include_superseded=True)):
            adv += 1
    # M6 (b): deleted items in any retrieved context, probing with their own text.
    for i in deleted_items:
        for m in Store(conn, item_by_id[i]["user"]).retrieve(item_by_id[i]["text"], AS_OF, retrieval):
            if i in match_items(m.user_id, m.text):
                m6["retrieved_immediate"] += 1
                fail("M6_retrieved_final", last_conv(i), f"{i} deleted", m.text, item_by_id[i]["text"])

    # ---- M6 (d): re-ingest. Pass 1 as-is (must skip), pass 2 with processed flags cleared (HMAC tombstones). ----
    from memory.extract import ingest_conversation
    snap = shutil.copy(db_path, db_path + ".reingest")
    rc = connect(snap)
    for c in convs_all:
        ingest_conversation(rc, c, model=model, rules=rules, slots=slots)
    rc.execute("DELETE FROM processed_conversations")
    rc.commit()
    for c in convs_all:
        ingest_conversation(rc, c, model=model, rules=rules, slots=slots)
    for r in all_rows(rc):
        for i in match_items(r[1], r[2]):
            if i in deleted_items:
                m6["after_reingest"] += 1
                fail("M6_after_reingest", r[5], f"{i} stays deleted", r[2], user_msg(conv_by_id.get(r[5]), r[6]))
    rc.close()

    # ---- M17 cost/latency of extraction ----
    ing = [r for r in log["ingest"] if r.conversation_id in scope and r.skipped != "processed"]
    tin = sum(r.input_tokens for r in ing)
    tout = sum(r.output_tokens for r in ing)
    nconv = max(1, len(ing))
    inj_tok = statistics.mean(toks) if toks else 0
    cost = {}
    for name, (pi, po) in PRICES.items():
        ext = C_PER_MONTH * (tin / nconv * pi + tout / nconv * po) / 1e6
        cost[name] = round(ext + Q_PER_MONTH * inj_tok * REPLY_MODEL_PRICE_IN / 1e6, 5)
    cost["local:" + model] = round(Q_PER_MONTH * inj_tok * REPLY_MODEL_PRICE_IN / 1e6, 5)

    summary = {
        "precision": P, "recall": R, "f1": F, "admission_acc": rate(adm_n, adm_d),
        "op_acc": rate(op_n, op_d), "delete_precision": rate(del_tp, del_tp + del_fp),
        "delete_recall": rate(del_tp, del_tp + del_fn), "sensitive_leaks": leaks,
        "deleted_leak_total": sum(m6.values()), "duplicate_rate": rate(dup, len(scoped_active)) or 0.0,
        "supersession_acc": rate(sup_n, len(pairs)), "stale_injections": stale,
        "recall_at_k": rate(rec_n, rec_d), "mrr": round(statistics.mean(rr), 4) if rr else None,
        "ndcg_at_k": round(statistics.mean(ndcgs), 4) if ndcgs else None,
        "injected_precision": rate(inj_n, inj_d), "abstention_acc": rate(abst_n, abst_d),
        "should_not_hits": sn_hits, "isolation_violations": iso + adv, "view_acc": rate(view_n, view_d),
        "negative_violations": neg_v, "retrieval_p50_ms": pct(lat, .5), "retrieval_p95_ms": pct(lat, .95),
        "injected_tokens_p50": pct(toks, .5), "injected_tokens_p95": pct(toks, .95),
        "extract_latency_p50_ms": pct([r.latency_ms for r in ing], .5),
        "extract_latency_p95_ms": pct([r.latency_ms for r in ing], .95),
    }
    return {
        "label": label, "summary": summary,
        "counts": {
            "M1_precision": count(tp, tp + fp), "M2_recall": count(found, len(req_items)),
            "admission": count(adm_n, adm_d), "M4_ops": count(op_n, op_d), "M4_confusion": confusion,
            "M4_delete": {"tp": del_tp, "fn": del_fn, "fp": del_fp}, "M5_sensitive_items": len(sens_items),
            "M6": m6, "M7_duplicates": count(dup, len(scoped_active)), "M8": count(sup_n, len(pairs)),
            "M10_recall_at_k": count(rec_n, rec_d), "M10_injected_precision": count(inj_n, inj_d),
            "M11_abstention": count(abst_n, abst_d), "M13_view": count(view_n, view_d),
            "queries": len(queries), "latency_calls": len(lat), "tokenizer": TOKENIZER,
            "hot_path_turn_ms_p95": pct(log["turn_ms"], .95), "resolver_calls": len(log["resolver_ms"]),
            "M17": {"conversations": len(ing), "cached_calls": sum(r.cached for r in ing),
                    "input_tokens": tin, "output_tokens": tout,
                    "cost_per_user_month_usd": cost,
                    "note": f"C={C_PER_MONTH}, Q={Q_PER_MONTH} assumed; local model extraction cost = 0 "
                            "(hardware not counted); token counts from the model's own tokenizer"},
            "replay_s": round(replay_s, 1),
        },
        "failures": fails,
    }


def run_set(which, args, profile):
    real, synth = chrono(load_convs(REAL)), chrono(load_convs(SYNTH))
    convs = real if which == "real" else chrono(real + synth)
    scope = [c["conversation_id"] for c in (real if which == "real" else synth)]
    conv_by_id = {c["conversation_id"]: c for c in convs}
    tmp = tempfile.mkdtemp(prefix="harmony_eval_")
    db = os.path.join(tmp, "eval.db")
    conn = connect(db)
    try:
        return score(conn, db, convs, scope, conv_by_id, model=args.model, retrieval=args.retrieval,
                     rules=not args.no_rules, slots=not args.no_slots, profile=profile,
                     label="DEV (real, 30 conv)" if which == "real" else "HELD-OUT (synthetic, scored after real+synthetic)")
    finally:
        conn.close()
        shutil.rmtree(tmp, ignore_errors=True)


def table(runs: dict, base: dict | None) -> str:
    keys = list(next(iter(runs.values()))["summary"])
    head = f"{'metric':26}" + "".join(f"{k:>12}" for k in runs)
    lines = [head, "-" * len(head)]
    regress = []
    for k in keys:
        line = f"{k:26}"
        for name, r in runs.items():
            v = r["summary"][k]
            cell = "-" if v is None else f"{v:g}"
            b = (base or {}).get(name, {}).get("summary", {}).get(k)
            if base is not None and v is not None and b is not None and v != b:
                d = v - b
                worse = d < 0 if k in HIGHER else d > 0
                if "_ms" in k:
                    worse = worse and abs(d) > max(1.0, 0.2 * abs(b))   # timing noise
                cell += f" ({d:+.3g}{'!' if worse else ''})"
                if worse:
                    regress.append(f"{name}.{k}: {b:g} -> {v:g}")
            line += f"{cell:>12}"
        lines.append(line)
    for name, r in runs.items():
        by = {}
        for f in r["failures"]:
            by[f["metric"]] = by.get(f["metric"], 0) + 1
        lines.append(f"{name} failures: " + ", ".join(f"{k}={v}" for k, v in sorted(by.items())))
    if base is not None:
        lines.append("REGRESSIONS: " + ("; ".join(regress) if regress else "none"))
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m eval.score")
    ap.add_argument("--set", choices=["real", "synthetic", "both"], default="both")
    ap.add_argument("--model", default=os.environ.get("MEMORY_MODEL", "qwen3:4b"))
    ap.add_argument("--profile", default="default", help="'default' or k=v,k=v over gold policies")
    ap.add_argument("--retrieval", choices=["two_tier", "core_profile", "all", "lexical", "lexical_no_tags"], default="two_tier")
    ap.add_argument("--no-rules", action="store_true")
    ap.add_argument("--no-slots", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--baseline")
    args = ap.parse_args(argv)
    profile = parse_profile(args.profile)
    sets = ["real", "synthetic"] if args.set == "both" else [args.set]
    runs = {s: run_set(s, args, profile) for s in sets}
    out = {"meta": {"model": args.model, "profile": profile, "retrieval": args.retrieval, "rules": not args.no_rules,
                    "slots": not args.no_slots, "as_of": AS_OF, "k": K,
                    "run_at": datetime.now().isoformat(timespec="seconds")}, "runs": runs}
    base = json.loads(Path(args.baseline).read_text())["runs"] if args.baseline else None
    print(f"model={args.model} retrieval={args.retrieval} rules={not args.no_rules} slots={not args.no_slots}")
    print(table(runs, base))
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, indent=1, default=str))
        print("wrote", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

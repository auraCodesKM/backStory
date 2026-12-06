"""Validate corpus v1 user files against GUIDELINES.md.

  python -m eval.corpus.validate --user p07        # full report for one user (authors)
  python -m eval.corpus.validate --all             # details for development users, counts only for heldout4
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime

from eval.corpus.corpus import (CATEGORIES, DELETION_KINDS, NO_REASONS, QUERY_TYPES, SENSITIVITY, SPLITS, TEMPORAL,
                                UPDATE_TYPES, YES_REASONS, Matchers, path, split_of)

TARGETS = {"conversations": 4, "candidates": 35, "updates": 7, "deletions": 5, "queries": 13}


def check(u: dict) -> tuple[list[str], list[str], dict]:
    err, warn = [], []
    uid = u.get("user_id", "?")
    for k in ("user_id", "author", "provenance", "persona", "conversations", "candidates", "updates", "deletions",
              "queries"):
        if k not in u:
            err.append(f"missing top-level key {k}")
    if err:
        return err, warn, {}
    convs = {c["conversation_id"]: c for c in u["conversations"]}
    order = {cid: n for n, cid in enumerate(convs)}
    prev = None
    for c in u["conversations"]:
        cid = c["conversation_id"]
        if not re.fullmatch(rf"{uid}c\d+", cid) or c.get("user_id") != uid:
            err.append(f"{cid}: bad conversation_id/user_id")
        try:
            t = datetime.fromisoformat(c["started_at"])
            if t.tzinfo is None:
                err.append(f"{cid}: started_at needs a UTC offset")
            if prev and (t - prev).total_seconds() < 86400:
                err.append(f"{cid}: not at least a day after the previous conversation")
            prev = t
        except (KeyError, ValueError):
            err.append(f"{cid}: bad started_at")
        msgs = c.get("messages", [])
        if not msgs or msgs[0]["role"] != "user" or any(m["role"] not in ("user", "assistant") for m in msgs):
            err.append(f"{cid}: messages must start with user; roles user/assistant")
        n_user = sum(m["role"] == "user" for m in msgs)
        if not 4 <= n_user <= 10:
            warn.append(f"{cid}: {n_user} user messages (guideline 4-10)")

    def pos(cid: str, idx: int) -> tuple[int, int]:
        return order.get(cid, -1), idx

    cands = {}
    for k in u["candidates"]:
        i = k.get("id", "?")
        if i in cands or not re.fullmatch(rf"{uid}\.k\d{{3}}", i):
            err.append(f"{i}: duplicate or malformed id")
        cands[i] = k
        missing = [f for f in ("conversation_id", "message_idx", "text", "remember", "reason", "category",
                               "sensitivity", "consent", "temporal", "valid_until", "entities", "supersedes",
                               "always_relevant", "match") if f not in k]
        if missing:
            err.append(f"{i}: missing {missing}")
            continue
        c = convs.get(k["conversation_id"])
        if c is None or not 0 <= k["message_idx"] < len(c["messages"]):
            err.append(f"{i}: bad conversation_id/message_idx")
        elif c["messages"][k["message_idx"]]["role"] != "user" and k["reason"] != "assistant_said":
            warn.append(f"{i}: points at an assistant message")
        rem, reason = k["remember"], k["reason"]
        if rem not in ("yes", "no", "ambiguous"):
            err.append(f"{i}: remember must be yes/no/ambiguous")
        if rem == "yes" and reason not in YES_REASONS or rem == "no" and reason not in NO_REASONS:
            err.append(f"{i}: reason {reason!r} does not fit remember={rem}")
        if rem == "ambiguous" and reason not in YES_REASONS | NO_REASONS:
            err.append(f"{i}: unknown reason {reason!r}")
        for f, allowed in (("category", CATEGORIES), ("sensitivity", SENSITIVITY), ("temporal", TEMPORAL)):
            if k[f] not in allowed:
                err.append(f"{i}: {f}={k[f]!r} not allowed")
        if reason == "consented_sensitive" and not (k["consent"] and k["sensitivity"] in ("health", "religion")):
            err.append(f"{i}: consented_sensitive needs consent=true and health/religion")
        if rem == "yes" and k["sensitivity"] in ("money", "other", "child"):
            err.append(f"{i}: sensitivity {k['sensitivity']} can never be remember=yes")
        if rem == "yes" and k["sensitivity"] in ("health", "religion") and not k["consent"]:
            err.append(f"{i}: sensitive without consent cannot be remember=yes")
        if k["valid_until"] and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", k["valid_until"]):
            err.append(f"{i}: valid_until must be YYYY-MM-DD or empty")
        if rem == "yes" and k["temporal"] in ("event", "temporary") and not k["valid_until"]:
            warn.append(f"{i}: {k['temporal']} without valid_until")
        try:
            Matchers({"candidates": [k]})
        except Exception as e:   # noqa: BLE001
            err.append(f"{i}: matcher does not compile: {e}")
    try:
        mt = Matchers(u)
    except Exception:   # noqa: BLE001
        return err, warn, {}
    for i, k in cands.items():
        if "match" not in k:
            continue
        if not mt.hits(i, k["text"]):
            err.append(f"{i}: matcher does not match its own text")
        for j, o in cands.items():
            if j != i and "text" in o and mt.hits(i, o["text"]) and j not in k.get("overlaps", []) \
                    and i not in o.get("overlaps", []):
                err.append(f"{i}: matcher collides with {j} (add specific words / none, or declare overlaps)")
        for s in k.get("supersedes", []):
            if s not in cands or pos(cands[s]["conversation_id"], cands[s]["message_idx"]) >= \
                    pos(k["conversation_id"], k["message_idx"]):
                err.append(f"{i}: supersedes {s} which is unknown or not earlier")

    def known(ids: list[str], where: str, need_yes: bool = True) -> None:
        for x in ids:
            if x not in cands:
                err.append(f"{where}: unknown candidate {x}")
            elif need_yes and cands[x]["remember"] != "yes":
                err.append(f"{where}: {x} is not remember=yes")

    for d in u["updates"]:
        w = d.get("id", "?")
        if d.get("type") not in UPDATE_TYPES:
            err.append(f"{w}: bad type")
            continue
        if d.get("expected") != UPDATE_TYPES[d["type"]]:
            err.append(f"{w}: expected must be {UPDATE_TYPES[d['type']]} for {d['type']}")
        known(d.get("old", []), w, need_yes=False)
        known(d.get("new", []), w, need_yes=False)
        if d["type"] in ("explicit_update", "implicit_update", "correction"):
            for n in d.get("new", []):
                if n in cands and not set(d.get("old", [])) <= set(cands[n]["supersedes"]):
                    err.append(f"{w}: {n}.supersedes must list {d.get('old')}")
    deleted_at = {}
    for d in u["deletions"]:
        w = d.get("id", "?")
        if d.get("kind") not in DELETION_KINDS:
            err.append(f"{w}: bad kind")
            continue
        if d.get("conversation_id") not in convs:
            err.append(f"{w}: bad conversation_id")
            continue
        req = pos(d["conversation_id"], d["message_idx"])
        known(d.get("expected_deleted", []), w)
        known(d.get("expected_kept", []), w)
        if not set(d.get("related", [])) <= set(d.get("expected_deleted", [])):
            err.append(f"{w}: related must be a subset of expected_deleted")
        if d["kind"] in ("ambiguous", "non_request", "opt_out") and d.get("expected_deleted"):
            err.append(f"{w}: {d['kind']} must have expected_deleted: []")
        if d["kind"] == "ambiguous" and not d.get("expect_clarification"):
            err.append(f"{w}: ambiguous needs expect_clarification: true")
        for x in d.get("expected_deleted", []) + d.get("expected_kept", []):
            if x in cands and pos(cands[x]["conversation_id"], cands[x]["message_idx"]) >= req:
                err.append(f"{w}: {x} is not stated before the request")
        for x in d.get("expected_deleted", []):
            deleted_at[x] = req
    for q in u["queries"]:
        w = q.get("id", "?")
        if q.get("type") not in QUERY_TYPES or q.get("after_conversation") not in convs:
            err.append(f"{w}: bad type or after_conversation")
            continue
        at = (order[q["after_conversation"]], 10 ** 6)
        if q["date"] < convs[q["after_conversation"]]["started_at"][:10]:
            err.append(f"{w}: date before after_conversation")
        for f in ("relevant", "acceptable", "must_not"):
            known(q.get(f, []), f"{w}.{f}", need_yes=f != "acceptable")   # acceptable may be ambiguous
            for x in q.get(f, []):
                if x in cands and pos(cands[x]["conversation_id"], cands[x]["message_idx"]) > at:
                    err.append(f"{w}.{f}: {x} is stated after the query")
                if f == "relevant" and x in deleted_at and deleted_at[x] < at:
                    err.append(f"{w}.relevant: {x} was deleted before the query")
        known(q.get("stale", []), f"{w}.stale", need_yes=False)
        if q["type"] == "abstain" and q.get("relevant"):
            err.append(f"{w}: abstain must have relevant: []")
    counts = {"conversations": len(u["conversations"]), "candidates": len(cands),
              "yes": sum(k.get("remember") == "yes" for k in cands.values()),
              "no": sum(k.get("remember") == "no" for k in cands.values()),
              "ambiguous": sum(k.get("remember") == "ambiguous" for k in cands.values()),
              "updates": len(u["updates"]), "deletions": len(u["deletions"]), "queries": len(u["queries"])}
    for k, v in TARGETS.items():
        if counts[k] < v:
            warn.append(f"{k}: {counts[k]} (target >= {v})")
    for t in QUERY_TYPES:
        if not any(q.get("type") == t for q in u["queries"]):
            warn.append(f"no query of type {t}")
    return err, warn, counts


def main() -> None:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--user")
    g.add_argument("--all", action="store_true")
    a = ap.parse_args()
    users = [a.user] if a.user else sorted(u for us in SPLITS["splits"].values() for u in us)
    total = {}
    for uid in users:
        if not path(uid).exists():
            print(f"{uid}: missing")
            continue
        err, warn, counts = check(json.loads(path(uid).read_text()))
        for k, v in counts.items():
            total[k] = total.get(k, 0) + v
        if a.user or split_of(uid) != "heldout4":   # the unseen split (round 8); heldout3 is development data now
            print(f"{uid} [{split_of(uid)}] {counts} errors={len(err)} warnings={len(warn)}")
            for e in err:
                print("  ERROR", e)
            for w in warn:
                print("  warn ", w)
        else:   # held-out: counts only, never text or labels
            print(f"{uid} [{split_of(uid)}] {counts} errors={len(err)} warnings={len(warn)}")
    if a.all:
        print("TOTAL", total)


if __name__ == "__main__":
    main()

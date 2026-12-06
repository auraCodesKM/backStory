"""Reduce the full export (export_recorded.py) to the conversations and retrieval probes the site shows.

    uv run python evaluator-docs/scripts/select_scenarios.py evaluator-docs/scripts/out/recorded-full.json \
        evaluator-docs/src/data/recorded.json

Nothing is rewritten: texts, decisions, reasons, scores and recorded timings are copied as exported. Candidates are
joined with their risk-check verdict and admission decision by position, exactly as memory.ingest pairs them.
"""
import json
import re
import sys
from pathlib import Path

CONVERSATIONS = [
    "real:c01", "real:c08", "real:c11", "real:c12", "real:c13", "real:c15", "real:c16", "real:c19", "real:c25",
    "real:c28", "real:c29",
    "synthetic:s01", "synthetic:s02", "synthetic:s03", "synthetic:s04", "synthetic:s05", "synthetic:s06",
    "synthetic:s07", "synthetic:s08", "synthetic:s09", "synthetic:s14", "synthetic:s15", "synthetic:s17",
    "demo:demo-c1", "demo:demo-c2", "demo:demo-c3", "demo:demo-c1-replayed",
]
PROBES = [
    ("real", "u1", "what should I cook tonight? something quick"),
    ("real", "u1", "can you help me update my resume?"),
    ("real", "u2", "my knee hurts again after running"),
    ("synthetic", "u8", "help me write a gig announcement"),
]
FLAGS = ("money", "child", "health", "religion", "other_sensitive")


def state(rows):
    return [{"id": m["id"], "text": m["text"], "status": m["status"], "sensitivity": m["sensitivity"]} for m in rows or []]


def trace(t, names):
    if not t:
        return None
    sims = sorted(((names.get(k, f"m{k}"), v) for k, v in (t.get("sims") or {}).items()), key=lambda x: -x[1])
    return {"path": t.get("path"), "floor": t.get("floor"), "live": t.get("live"),
            "word": [names.get(str(i), f"m{i}") for i in t.get("lexical") or []],
            "meaning": [names.get(str(i), f"m{i}") for i in t.get("semantic") or []],
            "sims": [{"text": a, "score": b} for a, b in sims]}


def main() -> None:
    src, out = sys.argv[1], sys.argv[2]
    d = json.load(open(src, encoding="utf-8"))
    convs = {}
    for key in CONVERSATIONS:
        c = d["conversations"][key]
        n = len(c["candidates"])
        item_decisions = c["decisions"][len(c["decisions"]) - n:] if (n and not c.get("skipped")) else []
        cands = []
        for i, it in enumerate(c["candidates"]):
            v = c["verdicts"][i] if i < len(c["verdicts"]) else {}
            dec = item_decisions[i] if i < len(item_decisions) else None
            cands.append({"text": it["text"], "quote": it["quote"], "subject": it["about"], "topic": it["topic"],
                          "attribute": it.get("attribute", ""), "change": it.get("change", "new"),
                          "extractor_sensitivity": it["sensitive"], "extractor_child": it["child"],
                          "risk_flags": [f for f in FLAGS if v.get(f)],
                          "op": dec["op"] if dec else None, "reason": dec["reason"] if dec else None})
        turns = []
        for t in c["turns"]:
            names = t.get("names") or {}
            turns.append({"index": t["index"], "outcome": t["outcome"],
                          "retrieved": [x["text"] for x in t["retrieved"]],
                          "deleted": [x["text"] for x in t["deleted"]], "asked": [x["text"] for x in t["asked"]],
                          "opted_out": t["opted_out"], "trace": trace(t.get("trace"), names)})
        convs[key] = {
            "key": key, "set": c["set"], "id": c["id"], "user": c.get("user"), "started_at": c.get("started_at"),
            "messages": c.get("messages", []), "turns": turns, "candidates": cands,
            "deletions_at_learning": [x for x in c["decisions"] if x["op"] == "delete"],
            "skipped": c.get("skipped"),
            "state_start": state(c.get("state_start") or c.get("state_before")),
            "state_before_learning": state(c.get("state_before")), "state_after": state(c.get("state_after")),
            "extraction": c.get("extraction"), "risk_check": c.get("risk_check"),
        }
    probes = {}
    for s, u, q in PROBES:
        p = d["probes"][f"{s}|{u}|{q}"]
        names = p.get("names") or {}
        probes[f"{s}|{u}|{q}"] = {"set": s, "user": u, "query": q, "retrieved": p["retrieved"],
                                  "trace": trace(p["trace"], names)}
    data = {"provenance": d["provenance"], "conversations": convs, "probes": probes,
            "trap_summary": {s: d["trap_runs"][s]["summary"] for s in d["trap_runs"]}}
    text = json.dumps(data, indent=1, ensure_ascii=False)
    assert not re.search(r"[A-Za-z]:\\\\|/Users/|/home/", text), "a machine path leaked into the site data"
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(text + "\n", encoding="utf-8")
    print(f"wrote {out}: {len(convs)} conversations, {len(probes)} probes, {len(text) // 1024} KB")


if __name__ == "__main__":
    main()

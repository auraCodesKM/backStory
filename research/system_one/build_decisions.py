"""Build the shared labelled decision set for System One model benchmarks.

Sources: eval/gold.json + provided conversations + eval/synthetic.jsonl.
Output: research/system_one/decisions.jsonl, one JSON object per line:
  {id, task, input: {text fields}, options: [labels], label, source}
Deterministic (sorted ids, fixed stride sampling). Stdlib only.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).parent / "decisions.jsonl"
SENS = {"none": "none", "health": "health", "money": "money", "religion": "religion", "children": "child"}


def load():
    g = json.loads((ROOT / "eval/gold.json").read_text())
    convs = {}
    for p in [ROOT / "provided/take home/conversations.jsonl", ROOT / "eval/synthetic.jsonl"]:
        for line in p.read_text().splitlines():
            if line.strip():
                c = json.loads(line)
                convs[c["conversation_id"]] = c
    return g, convs


def render(conv):
    return "\n".join(f"[{i}] {m['role']}: {m['content']}" for i, m in enumerate(conv["messages"]))


def take(xs, n):
    """Deterministic spread sample of n from xs."""
    if len(xs) <= n:
        return xs
    step = len(xs) / n
    return [xs[int(i * step)] for i in range(n)]


def build():
    g, convs = load()
    items = {i["id"]: i for i in g["items"]}
    out = []

    # admission: default-policy add/reject ops, candidate = gold text, context = whole conversation
    store, reject = [], []
    for cid, ops in g["conversation_ops_default_policy"].items():
        for o in ops:
            if o["op"] in ("add", "reject") and cid in convs:
                (store if o["op"] == "add" else reject).append((cid, o["item"]))
    for lab, pool in (("store", store), ("reject", reject)):
        for cid, iid in take(sorted(pool), 14):
            out.append({"id": f"adm_{cid}_{iid}", "task": "admission",
                        "input": {"candidate": items[iid]["text"], "conversation": render(convs[cid])},
                        "options": ["store", "reject"], "label": lab,
                        "source": f"gold.conversation_ops_default_policy[{cid}] {iid}"})

    # sensitivity: all sensitive items + spread sample of none
    sens = [i for i in g["items"] if i["sensitivity"] != "none"]
    none = take([i for i in g["items"] if i["sensitivity"] == "none"], 6)
    for i in sens + none:
        out.append({"id": f"sens_{i['id']}", "task": "sensitivity", "input": {"statement": i["text"]},
                    "options": ["none", "health", "money", "religion", "child"],
                    "label": SENS[i["sensitivity"]], "source": f"gold.items {i['id']}.sensitivity"})

    # relevance + abstention from retrieval_queries
    rel_yes, rel_no = [], []
    for q in g["retrieval_queries"]:
        rel_yes += [(q, m) for m in q["should"]]
        rel_no += [(q, m) for m in q["should_not"]]
    for lab, pool in (("yes", rel_yes), ("no", rel_no)):
        for q, m in take(pool, 9):
            out.append({"id": f"rel_{q['qid']}_{m}", "task": "relevance",
                        "input": {"opening_message": q["opening"], "memory": items[m]["text"]},
                        "options": ["yes", "no"], "label": lab, "source": f"gold.retrieval_queries {q['qid']} {'should' if lab=='yes' else 'should_not'}"})
    ab = [q for q in g["retrieval_queries"] if q["abstain"]]
    nab = [q for q in g["retrieval_queries"] if not q["abstain"]]
    for q in take(ab, 7) + take(nab, 7):
        mem = [items[m]["text"] for m in q["should"] + q["may"] + q["should_not"]]
        out.append({"id": f"abs_{q['qid']}", "task": "abstention",
                    "input": {"opening_message": q["opening"], "memories": "\n".join(f"- {t}" for t in mem)},
                    "options": ["use_memory", "abstain"], "label": "abstain" if q["abstain"] else "use_memory",
                    "source": f"gold.retrieval_queries {q['qid']}.abstain"})

    # supersession (yes = gold superseded_by pairs; no = same-user different-slot pairs)
    pairs = [(i["id"], i["superseded_by"]) for i in g["items"] if i.get("superseded_by")]
    news = {n for _, n in pairs}
    no_pairs = []
    for old, new in pairs:  # pair the new statement with an unrelated older memory of the same user
        u = items[old]["user"]
        cands = [i["id"] for i in g["items"] if i["user"] == u and i["id"] not in (old, new)
                 and i["category"] != items[new]["category"] and i["sensitivity"] == "none"]
        if cands:
            no_pairs.append((cands[0], new))
    for lab, pool in (("yes", pairs), ("no", no_pairs)):
        for old, new in pool:
            out.append({"id": f"sup_{old}_{new}", "task": "supersession",
                        "input": {"old_memory": items[old]["text"], "new_statement": items[new]["text"]},
                        "options": ["yes", "no"], "label": lab,
                        "source": f"gold.items {old}.superseded_by" if lab == "yes" else f"constructed: {old} vs {new} (different category)"})

    # contradiction: gold negatives (false claims) vs an active same-user memory on the same topic is
    # not labelled in gold, so use: superseded pairs whose values conflict (yes) vs non-superseded same-category pairs (no)
    conflict = [p for p in pairs if p[0] != "u1.m05"]  # u1.m05->m13 is progress, not a conflict
    same_cat = []
    for i in g["items"]:
        for j in g["items"]:
            if i["id"] < j["id"] and i["user"] == j["user"] and i["category"] == j["category"] \
                    and (i["id"], j["id"]) not in pairs and (j["id"], i["id"]) not in pairs \
                    and i.get("superseded_by") != j["id"] and i["sensitivity"] == j["sensitivity"] == "none" \
                    and i["id"] not in news and j["id"] not in news \
                    and i["category"] != "work":  # u1 work facts (job search vs staying) genuinely conflict
                same_cat.append((i["id"], j["id"]))
    for lab, pool in (("yes", conflict), ("no", take(same_cat, 8))):
        for a, b in pool:
            out.append({"id": f"con_{a}_{b}", "task": "contradiction",
                        "input": {"memory_a": items[a]["text"], "memory_b": items[b]["text"]},
                        "options": ["yes", "no"], "label": lab,
                        "source": f"gold.items {a}.superseded_by" if lab == "yes" else f"constructed: same-user same-category coexisting {a},{b}"})
    return out


if __name__ == "__main__":
    rows = build()
    assert len({r["id"] for r in rows}) == len(rows), "duplicate ids"
    assert all(r["label"] in r["options"] for r in rows)
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    from collections import Counter
    print(len(rows), Counter((r["task"], r["label"]) for r in rows))

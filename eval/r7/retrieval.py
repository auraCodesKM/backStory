"""Round-7 retrieval bake-off on gold memories (oracle: no extraction model). Development users only.

  python -m eval.r7.retrieval --split dev7 --emb nomic-embed-text,qwen3-embedding:0.6b

For every query: the user's gold memories at that point (deletions and supersession applied, other users in the same
database), ranked by each method; injected = standing instructions + the method's selection. Scored with the
corpus evaluator's score_query. Contextual embeddings come from Ollama /api/embed, cached in eval/r7/emb_cache/.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
import time
import urllib.request
from pathlib import Path

import numpy as np

from eval.corpus import corpus
from eval.corpus.evaluate import build_store, positions, score_query
from memory.llm import OLLAMA_URL
from memory.store import STOPWORDS, Store, connect, embed

CACHE = Path(__file__).parent / "emb_cache"
PREFIX = {   # (query, document) prefixes from each model card
    "nomic-embed-text": ("search_query: ", "search_document: "),
    "qwen3-embedding:0.6b": ("Instruct: Given a chat message, retrieve facts about the user that would help answer it\nQuery: ", ""),
    "embeddinggemma": ("task: search result | query: ", "title: none | text: "),
    "all-minilm": ("", ""),
}


def ollama_embed(model: str, texts: list[str], kind: str) -> dict[str, np.ndarray]:
    pre = PREFIX[model][0 if kind == "q" else 1]
    path = CACHE / f"{model.replace(':', '_')}.json"
    cache = json.loads(path.read_text()) if path.exists() else {}
    key = lambda t: hashlib.sha256((pre + t).encode()).hexdigest()[:20]   # noqa: E731
    todo = [t for t in dict.fromkeys(texts) if key(t) not in cache]
    for i in range(0, len(todo), 64):
        batch = todo[i:i + 64]
        body = json.dumps({"model": model, "input": [pre + t for t in batch]}).encode()
        req = urllib.request.Request(f"{OLLAMA_URL}/api/embed", data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            for t, v in zip(batch, json.loads(r.read())["embeddings"]):
                cache[key(t)] = v
    if todo:
        CACHE.mkdir(exist_ok=True)
        path.write_text(json.dumps(cache))
    out = {}
    for t in texts:
        v = np.asarray(cache[key(t)], dtype=np.float32)
        out[t] = v / (np.linalg.norm(v) or 1)
    return out


def bm25_rank(conn, uid: str, live_ids: set[int], message: str) -> list[int]:
    words = [w for w in re.findall(r"[a-z0-9]+", message.lower()) if len(w) > 2 and w not in STOPWORDS]
    if not words:
        return []
    return [r[0] for r in conn.execute(
        "SELECT f.rowid FROM memories_fts f JOIN memories m ON m.id = f.rowid WHERE memories_fts MATCH ?"
        " AND m.user_id=? ORDER BY bm25(memories_fts)", (" OR ".join(f'"{w}"' for w in dict.fromkeys(words)), uid))
        if r[0] in live_ids]


def rekey(conn, keys: dict[str, str]) -> None:
    """Index each memory's text plus its keys (the topic column of FTS); static vector of text + keys."""
    for mid, text, topic in conn.execute("SELECT id, text, topic FROM memories").fetchall():
        if keys.get(text):
            conn.execute("INSERT INTO memories_fts(memories_fts, rowid, text, topic) VALUES ('delete', ?, ?, ?)",
                         (mid, text, topic))
            conn.execute("INSERT INTO memories_fts(rowid, text, topic) VALUES (?, ?, ?)", (mid, text, keys[text]))
            conn.execute("UPDATE memories SET embedding=? WHERE id=?",
                         (embed(text + ". " + keys[text]).astype(np.float32).tobytes(), mid))


def collect(split: str, keys: dict[str, str] | None = None) -> list[dict]:
    """One record per query: live gold memories (text, cand id, always_on), lexical ranking, query text."""
    users, recs = corpus.load(split), []
    for u in users:
        uid, others, pos = u["user_id"], [o for o in users if o is not u], positions(u)
        always_ids = {c["id"] for c in u["candidates"] if c["always_relevant"]}
        for q in u["queries"]:
            conn = connect(":memory:")
            for o in others:
                build_store(conn, o, (10 ** 6, 0))
            ids = build_store(conn, u, (pos[q["after_conversation"]], 10 ** 6))
            if keys:
                rekey(conn, keys)
            live = Store(conn, uid).live(q["date"])
            mems = [{"id": m.id, "text": m.text, "cand": ids.get(m.id), "always": m.always_on, "static": v}
                    for m, v in live]
            recs.append({"user": uid, "q": q, "mems": mems, "always_ids": always_ids & set(ids.values()),
                         "bm25": bm25_rank(conn, uid, {m["id"] for m in mems}, q["text"])})
    return recs


def run(recs: list[dict], select) -> dict:
    """select(rec) -> ranked list of memory ids to inject (standing ones are added in front)."""
    per_user: dict[str, list[dict]] = {}
    for r in recs:
        top = select(r)
        by = {m["id"]: m for m in r["mems"]}
        inj = [m["id"] for m in r["mems"] if m["always"] and m["id"] not in top] + top
        items = [{by[i]["cand"]} if by[i]["cand"] else set() for i in inj]
        per_user.setdefault(r["user"], []).append(score_query(r["q"], items, r["always_ids"], 0))
    tot: dict[str, float] = {}
    for qs in per_user.values():
        for s in qs:
            for k, v in s.items():
                tot[k] = tot.get(k, 0) + v
    m = {k: round(tot.get(k, 0) / tot[n], 3) for k, n in
         [("r1", "ret_n"), ("r3", "ret_n"), ("r5", "ret_n"), ("mrr", "ret_n"), ("ndcg5", "ret_n"), ("p5", "ret_n"),
          ("abst_ok", "abst_n"), ("mustnot_viol", "mustnot_n"), ("stale_viol", "stale_n")] if tot.get(n)}
    m["irr_share"] = round(tot["inj_irrelevant"] / max(tot["inj"], 1), 3)
    m["inj_per_q"] = round(tot["inj"] / tot["q"], 2)
    ur5 = [sum(s.get("r5", 0) for s in qs) / max(sum(s.get("ret_n", 0) for s in qs), 1) for qs in per_user.values()]
    m["r5_user_sd"] = round(statistics.pstdev(ur5), 3)
    return m


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev7")
    ap.add_argument("--emb", default="")
    ap.add_argument("--keys", default="", help="json {memory text: keys} from eval.r7.keys")
    a = ap.parse_args()
    t0 = time.time()
    keys = json.loads(Path(a.keys).read_text()) if a.keys else None
    recs = collect(a.split, keys)
    print(f"{len(recs)} queries, {len({r['user'] for r in recs})} users, collected in {time.time() - t0:.0f}s")
    for r in recs:
        qv = embed(r["q"]["text"])
        r["sim"] = {"static": {m["id"]: float(m["static"] @ qv) for m in r["mems"]}}
    for model in [e for e in a.emb.split(",") if e]:
        doc = (lambda t: t + ". " + keys[t] if keys and keys.get(t) else t)   # noqa: E731
        docs = ollama_embed(model, [doc(m["text"]) for r in recs for m in r["mems"]], "d")
        qs = ollama_embed(model, [r["q"]["text"] for r in recs], "q")
        for r in recs:
            r["sim"][model] = {m["id"]: float(docs[doc(m["text"])] @ qs[r["q"]["text"]]) for m in r["mems"]}

    def dense(name, tau, k):
        return lambda r: sorted((i for i, s in r["sim"][name].items() if s >= tau), key=lambda i: -r["sim"][name][i])[:k]

    def hybrid(name, tau, k, lex_tau=None):
        def f(r):
            sem = dense(name, tau, k)(r)
            lex = r["bm25"][:k]
            if lex_tau is not None:   # a lexical hit also needs some meaning overlap
                lex = [i for i in lex if r["sim"][name][i] >= lex_tau]
            sc: dict[int, float] = {}
            for ranked in (lex, sem):
                for n, i in enumerate(ranked):
                    sc[i] = sc.get(i, 0) + 1 / (60 + n)
            return sorted(sc, key=lambda i: -sc[i])[:k]
        return f

    rows = [("bm25 k3", lambda r: r["bm25"][:3]), ("bm25 k5", lambda r: r["bm25"][:5]),
            ("r6: bm25+static .25 k3", hybrid("static", .25, 3))]
    for name in ["static"] + [e for e in a.emb.split(",") if e]:
        sims = [s for r in recs for s in r["sim"][name].values()]
        qs = np.percentile(sims, [50, 75, 85, 90, 95])
        for tau in qs:
            for k in (3, 5):
                rows.append((f"{name} dense >={tau:.3f} k{k}", dense(name, tau, k)))
                rows.append((f"{name} hybrid >={tau:.3f} k{k}", hybrid(name, tau, k)))
                rows.append((f"{name} hybrid-gated >={tau:.3f} k{k}", hybrid(name, tau, k, lex_tau=qs[0])))
    for label, f in rows:
        print(f"{label:45}", run(recs, f))


if __name__ == "__main__":
    main()

"""Oracle retrieval bake-off (round 6): gold memories, same queries and scorer as `evaluate.py oracle`; only
Store.retrieve is swapped. Dev/tune only.

    python -m eval.corpus.retrieval_exp --split devtune
"""
from __future__ import annotations

import argparse
import functools
import json
import urllib.request

import numpy as np

from eval.corpus import corpus, evaluate
from memory import store as store_mod

ORIGINAL = store_mod.Store.retrieve


@functools.cache
def _static():
    from model2vec import StaticModel
    return StaticModel.from_pretrained("minishlab/potion-base-8M")


@functools.cache
def embed(model: str, text: str) -> np.ndarray:
    if model == "static":
        v = _static().encode([text])[0]
    else:
        req = urllib.request.Request("http://localhost:11434/api/embed", json.dumps({"model": model, "input": text}).encode(),
                                     {"Content-Type": "application/json"})
        v = np.array(json.loads(urllib.request.urlopen(req).read())["embeddings"][0])
    return v / (np.linalg.norm(v) or 1)


def make(method: str, model: str, thr: float, k: int = 5):
    def retrieve(self, message, now, mode="two_tier", k_=8):  # noqa: ANN001, ANN202
        live = ORIGINAL(self, message, now, "all")
        lexical = ORIGINAL(self, message, now, "two_tier")
        if method == "fts" or not live:
            return lexical
        q = embed(model, message)
        sims = {m.id: float(embed(model, m.text + (" " + m.tags if m.tags else "")) @ q) for m in live}
        sem = sorted((m for m in live if sims[m.id] >= thr), key=lambda m: -sims[m.id])[:k]
        if method == "emb":
            return sem
        # hybrid: reciprocal-rank fusion of lexical and semantic lists (semantic list already thresholded)
        score: dict[int, float] = {}
        for lst in (lexical, sem):
            for r, m in enumerate(lst):
                score[m.id] = score.get(m.id, 0) + 1 / (60 + r)
        by = {m.id: m for m in live}
        return [by[i] for i in sorted(score, key=lambda i: -score[i])][:k]
    return retrieve


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="devtune", choices=["dev", "tune", "devtune"])
    ap.add_argument("--configs", default="fts;emb:static:0.2;emb:static:0.3;hybrid:static:0.3;emb:nomic-embed-text:0.5;"
                    "emb:nomic-embed-text:0.6;hybrid:nomic-embed-text:0.6;emb:all-minilm:0.3;hybrid:all-minilm:0.35")
    a = ap.parse_args()
    users = corpus.load(a.split)
    keys = ["recall@1", "recall@3", "recall@5", "mrr", "p@5", "injected_irrelevant_share", "retrieval_abstention_acc",
            "must_not_violation", "stale_retrieval", "foreign_memories", "recall_q_implicit", "recall_q_direct"]
    print("config".ljust(28), *[k[:10].rjust(10) for k in keys])
    for cfg in a.configs.split(";"):
        method, model, thr = (cfg.split(":") + ["", "0"])[:3]
        store_mod.Store.retrieve = make(method, model, float(thr))
        run = evaluate.oracle(users, "two_tier", False, "none")
        _, s = evaluate.score(run, users)
        print(cfg.ljust(28), *[str(s["metrics"].get(k))[:10].rjust(10) for k in keys], flush=True)
    store_mod.Store.retrieve = ORIGINAL


if __name__ == "__main__":
    main()

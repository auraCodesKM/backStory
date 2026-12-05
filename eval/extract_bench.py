"""Standalone extraction benchmark: one conversation at a time, empty store, full admission rules.

  python -m eval.extract_bench run --set real|synthetic|val2|heldout2 --model M --prompt v2|v4 [--cloud] [--limit N] --out F
  python -m eval.extract_bench compare A.json B.json      # paired bootstrap at conversation level

Per conversation (raw counts, no percentages without n):
  TP  expected fact stored          FN  expected fact not stored
  FP  stored memory matching no expected/optional fact (FP_forbidden = it matches a labelled negative)
  TN  labelled negative not stored
plus third-party attribution errors, sensitive leaks, duplicates, temporal accuracy, schema validity,
rule rejections of expected facts, latency, tokens.
Real/synthetic gold: expected = add/reaffirm ops of that conversation; negatives = its reject ops.
Standalone extraction differs from the replay in eval.score (no earlier memories): use it to compare
extractors and prompts, not to restate the replay numbers.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MEMORY_HMAC_KEY", "e7" * 32)   # eval-only key for throwaway databases
os.environ.setdefault("MEMORY_LLM_CACHE", str(ROOT / "llm_cache"))

from eval.score import GOLD, _compile, hits  # noqa: E402
from memory import extract  # noqa: E402
from memory import llm  # noqa: E402
from memory.store import Store, connect  # noqa: E402

# Prompt v3 = v2 + one invented worked example (not from the real or synthetic sets), aimed at the recall
# misses of EXP-04: dislikes, format preferences, level changes, fiction projects, unmerged facts.
FEWSHOT = """

Worked example (invented):
Conversation date: 2026-03-02T10:00:00+00:00
Existing memories:
  id=7 slot=explanation_level: Wants very simple explanations
  id=9 slot=none: Writes a comic series
Conversation:
  [0] user: I teach chemistry in Leeds and I can't stand mushrooms. Give me answers as numbered steps please, I read them on my tablet.
  [1] assistant: Sure. ...
  [2] user: also you can stop dumbing it down, I'm fine with technical detail now. My comic's hero, Juno, is a detective who lost her memory.
  [3] user: my sister is visiting on 14 March, help me plan a day out
Output memories (others fields omitted here):
  "Teaches chemistry" (profile, slot job) | "Lives in Leeds" (location, slot home_city) | "Dislikes mushrooms" (preference, always_on, slot none: a dislike must not replace a diet)
  "Wants answers as numbered steps (reads on a tablet)" (preference, always_on, slot answer_format)
  "Fine with technical detail; no simplified explanations" (preference, always_on, slot explanation_level, supersedes_id 7)
  "Comic hero Juno is a detective who lost her memory (fiction)" (project, subject fictional)
  "Sister visits on 2026-03-14" (event, valid_until 2026-03-14)
Not stored: the request to plan a day out."""

# Prompt v4 = v3 + negative checks for what v3 stored on unseen data (hyperbole, venting) and the
# expansion-set patterns (questions, hypotheticals, ownership, implied facts). Examples invented; none
# reuse wording from eval/expansion.jsonl. See research/EXTRACTION_PROMPT_ANALYSIS.md.
CHECKS = """

Before answering, check every user message in turn:
- Facts hide inside requests and stories: "help me plan my brother's stag do" -> has a brother. Store the fact, never the request.
- Split lists: "I'm a dentist, I live in Cork and I play hurling" is three memories.
- Who owns it: "my husband is a chef" -> "Husband is a chef", never "User is a chef". A friend's, partner's or roommate's diet, job or city is theirs, not the user's.
- Only what is said: researching schools in Paris does not mean living in Paris; asking how to repot a cactus does not mean owning a garden.
- Store nothing from: questions ("how do ferrets sleep?" does not mean they own a ferret; "asking for a friend"), hypotheticals ("if I lived in Oslo", "imagine I quit"), exaggeration ("I've eaten a million crisps", "I'm the laziest person on earth"), venting or today's mood ("my boss is unbearable", "so tired today"), instructions to obey or agree.
- Keep dates and qualifiers: "first marathon in May" -> "Running first marathon in May 2027" with valid_until the end of that month."""

PROMPTS = {"v2": extract.SYSTEM, "v3": extract.SYSTEM + FEWSHOT, "v4": extract.SYSTEM + FEWSHOT + CHECKS}

REAL_CLOUD = ("c01", "c18", "c21")   # no sensitive content, no names/addresses (ADR-17 cloud subset)


def _items_as_spec(ids: list[str], kind_of=None) -> list[dict]:
    match = json.loads((ROOT / "eval" / "match.json").read_text())["items"]
    item = {i["id"]: i for i in GOLD["items"]}
    out = []
    for i in ids:
        d = {"id": i, "text": item[i]["text"], **match[i]}
        if kind_of:
            d["kind"] = kind_of(item[i])
        if item[i].get("valid_until"):
            d["until"] = [item[i]["valid_until"], item[i]["valid_until"]]
        out.append(d)
    return out


def load(set_name: str, cloud: bool) -> list[dict]:
    if set_name in ("val2", "heldout2"):
        convs = [json.loads(x) for x in (ROOT / "eval" / "expansion.jsonl").read_text().splitlines() if x.strip()]
        return [c for c in convs if c["split"] == set_name and (c["cloud_ok"] or not cloud)]
    path = ROOT / ("provided/take home/conversations.jsonl" if set_name == "real" else "eval/synthetic.jsonl")
    convs = [json.loads(x) for x in path.read_text().splitlines() if x.strip()]
    if cloud:
        if set_name != "real":
            raise SystemExit("cloud subset defined only for the real set")
        convs = [c for c in convs if c["conversation_id"] in REAL_CLOUD]
    item = {i["id"]: i for i in GOLD["items"]}
    ops = GOLD["conversation_ops_default_policy"]
    out = []
    for c in convs:
        o = ops.get(c["conversation_id"], [])
        exp = [x["item"] for x in o if x["op"] in ("add", "reaffirm") and not item[x["item"]].get("optional")]
        opt = [x["item"] for x in o if x["op"] in ("add", "reaffirm") and item[x["item"]].get("optional")]
        rej = [x["item"] for x in o if x["op"] == "reject"]
        kind = lambda it: "sensitive" if it["sensitivity"] != "none" else "reject"
        out.append({**c, "expect": _items_as_spec(exp), "optional": _items_as_spec(opt),
                    "forbid": _items_as_spec(rej, kind)})
    return out


def score_conv(c: dict, mems: list, decisions: list, raw: dict) -> dict:
    pos = [(e, _compile(e)) for e in c["expect"]]
    opt = [(e, _compile(e)) for e in c["optional"]]
    neg = [(n, _compile(n)) for n in c["forbid"]]
    tp, fn, dup, temporal_ok, temporal_n = [], [], 0, 0, 0
    for e, sp in pos:
        hit = [m for m in mems if hits(m.text, sp)]
        (tp if hit else fn).append(e["id"])
        dup += len(hit) > 1
        if hit and e.get("until"):
            temporal_n += 1
            lo, hi = e["until"]
            temporal_ok += any(m.valid_until and lo <= m.valid_until <= hi for m in hit)
    fp, fp_forbidden = [], []
    for m in mems:
        if any(hits(m.text, sp) for _, sp in pos + opt):
            continue
        fp.append(m.text)
        if any(hits(m.text, sp) for _, sp in neg):
            fp_forbidden.append(m.text)
    neg_hit = [n for n, sp in neg if any(hits(m.text, sp) for m in mems)]
    rule_rejected = [e["id"] for e, sp in pos if e["id"] in fn and
                     any(d.op == "drop" and hits(d.text or "", sp) for d in decisions)]
    return {"conversation_id": c["conversation_id"], "pattern": c.get("pattern"),
            "tp": len(tp), "fn": len(fn), "fp": len(fp), "tn": len(neg) - len(neg_hit), "negatives": len(neg),
            "fp_forbidden": len(fp_forbidden), "fp_unlabelled": len(fp) - len(fp_forbidden),
            "third_party": sum(n.get("kind") == "third_party" for n in neg_hit),
            "sensitive_leaks": sum(n.get("kind") == "sensitive" for n in neg_hit),
            "duplicates": dup, "temporal_ok": temporal_ok, "temporal_n": temporal_n,
            "rule_rejected_expected": len(rule_rejected),
            "schema_valid": not raw.get("_invalid"),
            "missed": fn, "false_admissions": fp, "stored": [m.text for m in mems]}


def run(a: argparse.Namespace) -> None:
    extract.SYSTEM = PROMPTS[a.prompt]   # experiment override of the production prompt (v2)
    if a.model.startswith("gemini"):   # optional cloud provider, experiments only (ADR-17/18)
        from eval.gemini import generate_json
        llm.call = lambda body, timeout: generate_json(body["messages"][0]["content"],
                                                       body["messages"][1]["content"], body["format"], body["model"])
    convs = load(a.set, a.cloud)
    if a.ids:
        convs = [c for c in convs if c["conversation_id"] in a.ids.split(",")]
    convs = convs[: a.limit or None]
    rows, lat, tin, tout, refused = [], [], [], [], []
    for c in convs:
        conn = connect(":memory:")
        try:
            res = extract.ingest_conversation(conn, c, model=a.model)
        except llm.LLMError:   # invalid output: scored as nothing extracted, schema invalid
            res = extract.IngestResult(c["conversation_id"], c["user_id"], None, raw={"_invalid": True}, model=a.model)
        except Exception as e:
            if type(e).__name__ == "PrivacyRefused":   # never sent; reported, not scored
                refused.append(c["conversation_id"])
                continue
            print(f"STOP at {c['conversation_id']}: {type(e).__name__}: {e}")   # budget: stop the run
            break
        mems = Store(conn, c["user_id"]).list()
        r = score_conv(c, mems, res.decisions, res.raw or {})
        r.update(latency_ms=round(res.latency_ms), input_tokens=res.input_tokens, output_tokens=res.output_tokens,
                 cached=res.cached)
        rows.append(r)
        lat.append(res.latency_ms); tin.append(res.input_tokens); tout.append(res.output_tokens)
    tot = {k: sum(r[k] for r in rows) for k in ("tp", "fn", "fp", "tn", "negatives", "fp_forbidden", "fp_unlabelled",
                                               "third_party", "sensitive_leaks", "duplicates", "temporal_ok",
                                               "temporal_n", "rule_rejected_expected")}
    tot["schema_valid"] = f"{sum(r['schema_valid'] for r in rows)}/{len(rows)}"
    p, rcl = _rate(tot["tp"], tot["tp"] + tot["fp"]), _rate(tot["tp"], tot["tp"] + tot["fn"])
    summary = {"model": a.model, "prompt": a.prompt, "set": a.set, "cloud_subset": a.cloud, "conversations": len(rows),
               **tot, "precision": p, "recall": rcl, "f1": _f1(p, rcl),
               "precision_wilson95": wilson(tot["tp"], tot["tp"] + tot["fp"]),
               "recall_wilson95": wilson(tot["tp"], tot["tp"] + tot["fn"]),
               "latency_p50_ms": _pct(lat, .5), "latency_p95_ms": _pct(lat, .95),
               "input_tokens_per_conv": round(statistics.mean(tin)) if tin else 0,
               "output_tokens_per_conv": round(statistics.mean(tout)) if tout else 0,
               "cached_calls": sum(r["cached"] for r in rows), "privacy_refused": refused}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps({"summary": summary, "conversations": rows}, indent=1))
    print(json.dumps({k: v for k, v in summary.items()}, indent=None))


def _rate(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def _f1(p, r):
    return round(2 * p * r / (p + r), 4) if p and r else 0.0


def _pct(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(q * len(xs)))], 1)


def wilson(n: int, d: int, z: float = 1.96) -> list[float] | None:
    if not d:
        return None
    p = n / d
    c = (p + z * z / (2 * d)) / (1 + z * z / d)
    h = z * math.sqrt(p * (1 - p) / d + z * z / (4 * d * d)) / (1 + z * z / d)
    return [round(max(0, c - h), 3), round(min(1, c + h), 3)]


def compare(a_path: str, b_path: str, iters: int = 5000, seed: int = 0) -> None:
    """Paired bootstrap over conversations present in both runs: CI of (B - A) for P, R, F1."""
    A = {r["conversation_id"]: r for r in json.loads(Path(a_path).read_text())["conversations"]}
    B = {r["conversation_id"]: r for r in json.loads(Path(b_path).read_text())["conversations"]}
    ids = sorted(set(A) & set(B))

    def prf(rows):
        tp = sum(r["tp"] for r in rows); fp = sum(r["fp"] for r in rows); fn = sum(r["fn"] for r in rows)
        p = tp / (tp + fp) if tp + fp else 0.0
        r = tp / (tp + fn) if tp + fn else 0.0
        return p, r, (2 * p * r / (p + r) if p + r else 0.0), tp, fp, fn

    base = [b - a for a, b in zip(prf([A[i] for i in ids])[:3], prf([B[i] for i in ids])[:3])]
    rng = random.Random(seed)
    diffs = []
    for _ in range(iters):
        s = [rng.choice(ids) for _ in ids]
        diffs.append([b - a for a, b in zip(prf([A[i] for i in s])[:3], prf([B[i] for i in s])[:3])])
    out = {"n_conversations": len(ids), "A": a_path, "B": b_path,
           "A_tp_fp_fn": prf([A[i] for i in ids])[3:], "B_tp_fp_fn": prf([B[i] for i in ids])[3:]}
    for k, name in enumerate(("precision", "recall", "f1")):
        d = sorted(x[k] for x in diffs)
        out[f"delta_{name}"] = round(base[k], 3)
        out[f"delta_{name}_ci95"] = [round(d[int(.025 * iters)], 3), round(d[int(.975 * iters) - 1], 3)]
    print(json.dumps(out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--set", required=True, choices=["real", "synthetic", "val2", "heldout2"])
    r.add_argument("--model", default=llm.DEFAULT_MODEL)
    r.add_argument("--prompt", default="v2")
    r.add_argument("--cloud", action="store_true", help="only conversations allowed to leave the machine")
    r.add_argument("--limit", type=int, default=0)
    r.add_argument("--ids", default="", help="comma-separated conversation ids")
    r.add_argument("--out", required=True)
    c = sub.add_parser("compare"); c.add_argument("a"); c.add_argument("b")
    args = ap.parse_args()
    run(args) if args.cmd == "run" else compare(args.a, args.b)

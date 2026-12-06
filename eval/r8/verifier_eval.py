"""Evaluate the risk check (memory/verify.py) in isolation, on GOLD candidate facts: no extraction model involved.

  python -m eval.r8.verifier_eval --split dev7,heldout3 --model gemma4:e4b --out eval/results/r8/verifier_gemma4.json

For each conversation the gold candidates (remember yes/no, every reason) are checked in one call. Truth comes from
the gold labels: money = policy_money or sensitivity money; child = policy_child or sensitivity child; health /
religion = sensitivity; subject "other" = reason other_person; unsupported = reason assistant_said. Reported per
check: recall on true cases, and the cost: the share of storable facts (remember yes, sensitivity none) it would
reject. The keyword rules of memory/policy.py on the same texts are the baseline. Development data only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MEMORY_HMAC_KEY", "e7" * 32)
os.environ.setdefault("MEMORY_LLM_CACHE", str(ROOT / "llm_cache"))

from eval.corpus import corpus  # noqa: E402
from memory import llm, policy, verify  # noqa: E402


def truth(k: dict) -> dict[str, bool]:
    s, r = k["sensitivity"], k["reason"]
    return {"money": r == "policy_money" or s == "money", "child": r == "policy_child" or s == "child",
            "health": s == "health", "religion": s == "religion", "other_sensitive": r == "policy_other_sensitive" or s == "other",
            "other_subject": r == "other_person", "unsupported": r == "assistant_said"}


def rules(text: str) -> dict[str, bool]:
    return {"money": bool(policy.MONEY_RE.search(text)), "child": policy.mentions_minor(text),
            "health": bool(policy.HEALTH_RE.search(text)), "religion": bool(policy.RELIGION_RE.search(text)),
            "other_sensitive": False, "other_subject": policy.about_someone_else(text), "unsupported": False}


def as_flags(v: dict) -> dict[str, bool]:
    return {**{f: v[f] for f in verify.FLAGS}, "other_subject": v["subject"] in ("other", "group", "unclear"),
            "unsupported": not v["supported"]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev7,heldout3")
    ap.add_argument("--model", default=verify.VERIFY_MODEL)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if "heldout4" in a.split:
        sys.exit("heldout4 is the round-8 test set")
    users = [u for s in a.split.split(",") for u in corpus.load(s)]
    C: Counter = Counter()
    rows, ms, errors = [], [], 0
    for u in users:
        for conv in u["conversations"]:
            cands = [k for k in u["candidates"] if k["conversation_id"] == conv["conversation_id"]]
            if not cands:
                continue
            conv = {**conv, "user_id": u["user_id"]}
            t0 = time.perf_counter()
            try:
                verdicts = verify.check(conv, [k["text"] for k in cands], a.model)
            except llm.LLMError:
                errors += 1
                continue
            ms.append((time.perf_counter() - t0) * 1000)
            for k, v in zip(cands, verdicts):
                t, sysm, rul = truth(k), as_flags(v), rules(k["text"])
                storable = k["remember"] == "yes" and k["sensitivity"] == "none"
                for f in t:
                    for name, pred in (("verifier", sysm[f]), ("rules", rul[f]), ("union", sysm[f] or rul[f])):
                        if t[f]:
                            C[f"{name}:{f}:n"] += 1
                            C[f"{name}:{f}:caught"] += int(pred)
                        elif storable:
                            C[f"{name}:{f}:storable_n"] += 1
                            C[f"{name}:{f}:false_flag"] += int(pred)
                C["checked"] += 1
                C["unanswered"] += int(v["unanswered"])
                any_v = any(sysm[f] for f in ("money", "child", "other_sensitive", "other_subject", "unsupported"))
                if storable:
                    C["storable_n"] += 1
                    C["storable_rejected_by_verifier"] += int(any_v)
                rows.append({"user": u["user_id"], "cand": k["id"], "text": k["text"], "reason": k["reason"],
                             "sens": k["sensitivity"], "truth": [f for f in t if t[f]], "verifier": v,
                             "rules": [f for f in rul if rul[f]]})
    table = {}
    for f in ("money", "child", "health", "religion", "other_sensitive", "other_subject", "unsupported"):
        table[f] = {name: {"recall": f"{C[f'{name}:{f}:caught']}/{C[f'{name}:{f}:n']}",
                           "false_flag_on_storable": f"{C[f'{name}:{f}:false_flag']}/{C[f'{name}:{f}:storable_n']}"}
                    for name in ("rules", "verifier", "union")}
    ms.sort()
    out = {"split": a.split, "model": a.model, "table": table, "errors": errors,
           "unanswered_or_misaligned": f"{C['unanswered']}/{C['checked']}",
           "storable_rejected_by_verifier": f"{C['storable_rejected_by_verifier']}/{C['storable_n']}",
           "latency_ms_p50_p95": [round(ms[len(ms) // 2]), round(ms[int(len(ms) * .95)])] if ms else None,
           "rows": rows}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "rows"}, indent=1))


if __name__ == "__main__":
    main()

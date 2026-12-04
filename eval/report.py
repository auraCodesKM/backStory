"""Print a markdown comparison of every run in eval/runs/ (used to build EVALUATION_REPORT.md).

  python -m eval.report > /tmp/tables.md
"""
from __future__ import annotations

import json
from pathlib import Path

RUNS = Path(__file__).resolve().parent / "runs"
COLS = [("P", "M1_precision"), ("R", "M2_recall"), ("ops", "M4_ops"), ("supersede", "M8")]
FLAT = [("R@5", "recall_at_k"), ("MRR", "mrr"), ("nDCG", "ndcg_at_k"), ("inj.prec", "injected_precision"),
        ("abstain", "abstention_acc"), ("should-not", "should_not_hits"), ("stale", "stale_injections"),
        ("sens.leak", "sensitive_leaks"), ("del.leak", "deleted_leak_total"), ("x-user", "isolation_violations"),
        ("hard-neg", "negative_violations"), ("ret.p95 ms", "retrieval_p95_ms"), ("tok p95", "injected_tokens_p95"),
        ("extract p50 s", "extract_latency_p50_ms")]


def frac(c: dict | None) -> str:
    return f"{c['n']}/{c['d']} ({c['rate']:.2f})" if c and c.get("d") else "-"


def main() -> None:
    print("| run | set | " + " | ".join(h for h, _ in COLS + FLAT) + " |")
    print("|" + "---|" * (2 + len(COLS) + len(FLAT)))
    for f in sorted(RUNS.glob("*.json")):
        r = json.loads(f.read_text())
        runs = r["runs"] if isinstance(r["runs"], dict) else {x.get("label", "?"): x for x in r["runs"]}
        for label, run in runs.items():
            s, c = run["summary"], run["counts"]
            cells = [frac(c.get(k)) for _, k in COLS]
            for h, k in FLAT:
                v = s.get(k)
                v = v / 1000 if (k == "extract_latency_p50_ms" and v) else v
                cells.append("-" if v is None else (f"{v:.2f}" if isinstance(v, float) else str(v)))
            print(f"| {f.stem} | {label} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()

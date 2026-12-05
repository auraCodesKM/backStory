"""Experiment variants for eval/corpus/evaluate.py. Each patches the production modules in this process only;
nothing here is on the production path. A variant is adopted only by changing memory/ after the experiment."""
from __future__ import annotations

from memory import extract


def apply(variant: str, prompt: str) -> None:
    if prompt != "v2":
        from eval.extract_bench import PROMPTS   # v3 / v4 from round 2 (ADR-16)
        extract.SYSTEM = PROMPTS[prompt]
    if variant:
        globals()[variant]()

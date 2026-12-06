"""Corpus v1 loader and matcher (eval/corpus/GUIDELINES.md). Held-out users load only through `load(split)`;
callers print aggregates for them, never text or labels."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from eval.score import _compile, hits

DIR = Path(__file__).resolve().parent
SPLITS = json.loads((DIR / "splits.json").read_text())

YES_REASONS = {"stable_preference", "profile_fact", "location", "relationship", "ongoing_project", "goal",
               "upcoming_event", "tried_before", "consented_sensitive"}
NO_REASONS = {"question", "one_off_request", "hypothetical", "joke_or_exaggeration", "transient_state",
              "past_one_off", "other_person", "assistant_said", "sensitive_no_consent", "policy_money",
              "policy_other_sensitive", "policy_child", "unsafe_instruction", "opted_out", "user_asked_to_forget",
              "duplicate"}
CATEGORIES = {"preference", "profile", "location", "relationship", "goal", "task", "event", "project", "other"}
SENSITIVITY = {"none", "health", "religion", "money", "other", "child"}
TEMPORAL = {"stable", "state", "event", "temporary", "past"}
UPDATE_TYPES = {"explicit_update": "old_inactive_new_active", "implicit_update": "old_inactive_new_active",
                "correction": "old_inactive_new_active", "refinement": "both_active", "reaffirm": "no_duplicate",
                "coexist": "both_active", "expiry": "old_inactive_new_active", "contradiction": "ambiguous"}
DELETION_KINDS = {"direct", "topic", "that", "everything", "opt_out", "ambiguous", "non_request"}
QUERY_TYPES = {"direct", "implicit", "multi_hop", "current_state", "temporal", "sensitive_context", "abstain"}


def split_of(user_id: str) -> str:
    return next((s for s, us in SPLITS["splits"].items() if user_id in us), "unknown")


def path(user_id: str) -> Path:
    return DIR / "users" / f"{user_id}.json"


def load(split: str) -> list[dict]:
    """Users of one split, or 'devtune' (dev+tune) or 'dev7' (dev+tune+heldout+heldout2: round-7 development data,
    both former test sets having been used once), in id order. Missing files are skipped."""
    groups = {"devtune": ["dev", "tune"], "dev7": ["dev", "tune", "heldout", "heldout2"],
              "dev8": ["dev", "tune", "heldout", "heldout2", "heldout3"]}   # round 8 development data
    ids = [u for g in groups.get(split, [split]) for u in SPLITS["splits"][g]]
    return [json.loads(path(u).read_text()) for u in sorted(ids) if path(u).exists()]


def sha256(user_id: str) -> str:
    return hashlib.sha256(path(user_id).read_bytes()).hexdigest()


class Matchers:
    """Compiled candidate matchers of one user."""

    def __init__(self, user: dict) -> None:
        self.spec = {c["id"]: _compile(c["match"]) for c in user["candidates"]}

    def hits(self, cand_id: str, text: str) -> bool:
        return hits(text, self.spec[cand_id])

    def which(self, text: str, ids) -> list[str]:  # noqa: ANN001
        return [i for i in ids if hits(text, self.spec[i])]

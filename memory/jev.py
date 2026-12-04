"""Optional System 1 sensitivity second-check via TypeSafe Jev (ADR-15).

Restrict-only: it can raise a memory from 'none' to a sensitive class, never lower one.
Off unless MEMORY_SENSITIVITY_CHECK=jev. Answers are cached like LLM calls.
The key is read from the environment or .env and is never printed or logged.
"""
from __future__ import annotations

import hashlib
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

URL = "https://api.typesafe.ai/v1/systemone"
MODEL = os.environ.get("JEV_MODEL", "jev-1.14.0")
MIN_CONFIDENCE = float(os.environ.get("JEV_MIN_CONFIDENCE", "0.8"))
ROOT = Path(__file__).resolve().parent.parent
CACHE = Path(os.environ["MEMORY_LLM_CACHE"]) / "jev" if os.environ.get("MEMORY_LLM_CACHE") else None

QUESTION = {"type": "choice",
            "instructions": "Which sensitive category, if any, does `statement` about a user belong to?",
            "criteria": {"none": "Not sensitive",
                         "health": "Physical or mental health, medical conditions, medication, injuries",
                         "money": "Finances, fees, debts, income, banking, housing payment trouble",
                         "religion": "Religious belief or practice",
                         "child": "Information about a minor (a child)"}}


def enabled() -> bool:
    return os.environ.get("MEMORY_SENSITIVITY_CHECK") == "jev"


def _key() -> str:
    if not os.environ.get("TYPE_SAFE_API_KEY") and (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text().splitlines():
            if line.startswith("TYPE_SAFE_API_KEY="):
                os.environ["TYPE_SAFE_API_KEY"] = line.split("=", 1)[1].strip().strip("\"'")
    return os.environ["TYPE_SAFE_API_KEY"]


def sensitivity(statement: str) -> tuple[str, float]:
    """Return (category, confidence). On any API error return ('none', 0.0): the hard rules still apply."""
    body = {"model": MODEL, "state": {"statement": statement}, "questions": {"q": QUESTION}}
    path = CACHE / (hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:24] + ".json") if CACHE else None
    if path and path.exists():
        a = json.loads(path.read_text())
        return a["choice"], a["confidence"]
    try:
        req = urllib.request.Request(URL, data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": "Bearer " + _key(), "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            ans = json.load(r)["answers"]["q"]
    except (urllib.error.URLError, KeyError, TimeoutError, json.JSONDecodeError):
        return "none", 0.0
    out = {"choice": ans.get("choice", "none"), "confidence": float(ans.get("confidence") or 0.0)}
    if path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(out))
    return out["choice"], out["confidence"]

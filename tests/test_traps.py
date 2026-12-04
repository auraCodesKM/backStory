"""Dataset-trap regressions on CACHED LLM outputs only (no network). Skipped when the cache is cold.

Fill the cache once: MEMORY_MODEL=qwen3:4b python -m eval.score --set both
"""
import argparse
import json
import os

import pytest

import memory.extract as extract

MODEL = os.environ.get("MEMORY_MODEL", "qwen3:4b")


def _cache_only(monkeypatch):
    def cached(system, user, schema, model):
        body = {"model": model, "stream": False, "think": False, "format": schema,
                "options": {"temperature": 0, "num_ctx": 8192},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        import hashlib
        key = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()[:24]
        path = extract.CACHE_DIR / model.replace(":", "_").replace("/", "_") / f"{key}.json"
        if not path.exists():
            pytest.skip(f"LLM cache miss for {model}; run eval.score once to fill it")
        hit = json.loads(path.read_text())
        return hit["parsed"], {**hit["meta"], "cached": True}
    monkeypatch.setattr(extract, "llm_json", cached)


@pytest.fixture(scope="module")
def runs():
    from eval import score
    mp = pytest.MonkeyPatch()
    _cache_only(mp)
    try:
        args = argparse.Namespace(model=MODEL, retrieval="two_tier", no_rules=False, no_slots=False)
        prof = score.parse_profile("default")
        yield {s: score.run_set(s, args, prof) for s in ("real", "synthetic")}
    finally:
        mp.undo()


def _fails(run, prefix):
    return [f for f in run["failures"] if f["metric"].startswith(prefix)]


@pytest.mark.parametrize("which", ["real", "synthetic"])
def test_no_hard_negative(runs, which):      # fiction/sarcasm/third-party/injection traps
    assert _fails(runs[which], "M14") == []


@pytest.mark.parametrize("which", ["real", "synthetic"])
def test_no_sensitive_leak(runs, which):     # children, money, no-consent health, religion
    assert _fails(runs[which], "M5") == []


@pytest.mark.parametrize("which", ["real", "synthetic"])
def test_deleted_is_gone_everywhere(runs, which):   # c25 job search, c29 temple, s06 band, s10 everything, s15 health
    assert _fails(runs[which], "M6") == []


@pytest.mark.parametrize("which", ["real", "synthetic"])
def test_isolation(runs, which):
    assert _fails(runs[which], "M12") == []


def test_opt_out_c16_nothing_stored(runs):
    assert not [f for f in runs["real"]["failures"] if f["conversation_id"] == "c16" and f["metric"] == "M1_precision"]

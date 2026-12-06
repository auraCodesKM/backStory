"""Dataset-trap regressions on CACHED LLM outputs only (no network). Skipped when the cache is cold.

Fill the cache once (default model): MEMORY_LLM_CACHE=$PWD/llm_cache python -m eval.score --set both
"""
import argparse
from pathlib import Path

import pytest

from memory import llm, verify

MODEL = llm.DEFAULT_MODEL


def _cache_only(monkeypatch):
    """Replay from the repo's llm_cache/ with the production configuration the recordings were made with (risk check
    and retrieval embeddings on; conftest turns both off for unit tests). A miss skips instead of calling a model."""
    monkeypatch.setattr(llm, "CACHE_DIR", Path(__file__).resolve().parent.parent / "llm_cache")
    monkeypatch.setattr(verify, "VERIFY_MODEL", "gemma4:e4b")
    monkeypatch.setattr(llm, "EMBED_MODEL", "qwen3-embedding:0.6b")
    def miss(body, timeout):
        pytest.skip(f"LLM cache miss for {body['model']}; run eval.score once to fill it")
    def embed_miss(inputs, timeout):
        pytest.skip("embedding cache miss; run eval.score once to fill it")
    monkeypatch.setattr(llm, "call", miss)
    monkeypatch.setattr(llm, "_embed_request", embed_miss)


@pytest.fixture(scope="module")
def runs():
    from eval import score
    mp = pytest.MonkeyPatch()
    _cache_only(mp)
    try:
        args = argparse.Namespace(model=MODEL, retrieval="hybrid")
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

"""Crash-safe ingestion: a worker process is killed (os._exit, no cleanup) at each stage; another worker then
recovers. The model is stubbed in the child; nothing here needs Ollama."""
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

import memory.extract as extract
import memory.llm as llm
from memory.store import Store, connect

ROOT = Path(__file__).resolve().parents[1]
CONV = {"conversation_id": "c1", "user_id": "u", "started_at": "2026-11-20T10:00:00+00:00",
        "messages": [{"role": "user", "content": "I live in Leeds and I teach chemistry"},
                     {"role": "assistant", "content": "ok"}]}
MEMS = [("Lives in Leeds", "location"), ("Teaches chemistry", "profile")]


def _out(mems=MEMS):
    return {"conversation_opt_out": False, "forget": [], "memories": [
        {"text": t, "category": c, "slot": "none", "subject": "user", "sensitivity": "none", "about_child": False,
         "user_asked_to_remember": False, "overrides_assistant_judgement": False, "always_on": False, "tags": [],
         "valid_until": "", "source_message_idx": 0, "supersedes_id": -1} for t, c in mems]}


CHILD = textwrap.dedent('''
    import json, os, sys
    sys.path.insert(0, {root!r})
    import memory.extract as extract, memory.llm as llm
    from memory.store import Store, connect
    out, stage = json.loads({out!r}), {stage!r}
    def model(*a, **k):
        if stage == "extraction":
            os._exit(9)                       # killed while the model is running
        return out, {{"latency_ms": 1, "input_tokens": 1, "output_tokens": 1, "cached": True}}
    llm.llm_json = model
    if stage == "after_claim":
        real = Store.claim
        def claim(self, *a, **k):
            real(self, *a, **k); os._exit(9)  # killed right after taking the claim
        Store.claim = claim
    if stage == "persistence":
        real_add = Store.add
        def add(self, **kw):
            real_add(self, **kw); os._exit(9)  # killed after the first memory row, before commit
        Store.add = add
    extract.ingest_conversation(connect({db!r}), json.loads({conv!r}))
''')


def _kill_worker(db, stage):
    import json
    code = CHILD.format(root=str(ROOT), out=json.dumps(_out()), stage=stage, db=db, conv=json.dumps(CONV))
    env = {**os.environ, "MEMORY_INGEST_LEASE_S": "0.3"}
    assert subprocess.run([sys.executable, "-c", code], env=env).returncode == 9


def _model(monkeypatch, calls):
    def model(*a, **k):
        calls.append(1)
        return _out(), {"latency_ms": 1, "input_tokens": 1, "output_tokens": 1, "cached": True}
    monkeypatch.setattr(llm, "llm_json", model)


@pytest.mark.parametrize("stage", ["after_claim", "extraction", "persistence"])
def test_killed_worker_leaves_nothing_and_is_recovered_after_the_lease(tmp_path, monkeypatch, stage):
    db = str(tmp_path / "m.db")
    connect(db).close()
    _kill_worker(db, stage)
    conn = connect(db)
    assert Store(conn, "u").list() == []                            # no partial writes survive the crash
    calls = []
    _model(monkeypatch, calls)
    assert extract.ingest_conversation(conn, CONV).skipped == "processed"   # lease still live: hands off
    time.sleep(0.4)                                                 # lease expires
    assert extract.ingest_conversation(conn, CONV).skipped is None  # recovered by another worker
    assert extract.ingest_conversation(conn, CONV).skipped == "processed"   # and only once
    assert sorted(m.text for m in Store(conn, "u").list()) == sorted(t for t, _ in MEMS) and len(calls) == 1


def test_worker_that_lost_its_lease_commits_nothing(tmp_path, monkeypatch):
    """A slow worker whose lease expired and was taken over must not write a second copy."""
    db = str(tmp_path / "m.db")
    conn = connect(db)

    def slow_model(*a, **k):
        time.sleep(0.15)
        other = connect(db)                                         # takeover while this worker is slow
        tok = Store(other, "u").claim("c1")
        assert tok
        with Store(other, "u").transaction():
            for t, c in MEMS:
                Store(other, "u").add(text=t, category=c, valid_from="2026-11-20",
                                      source_conversation_id="c1", source_message_idx=0)
            Store(other, "u").complete("c1", tok)
        return _out(), {"latency_ms": 1, "input_tokens": 1, "output_tokens": 1, "cached": True}
    monkeypatch.setattr(llm, "llm_json", slow_model)
    monkeypatch.setattr("memory.store.LEASE_S", 0.1)
    with pytest.raises(Exception) as e:
        extract.ingest_conversation(conn, CONV)
    assert type(e.value).__name__ == "LostClaim"
    assert len(Store(conn, "u").list()) == 2                        # the takeover's copy only


def test_persistence_error_rolls_back_and_releases(tmp_path, monkeypatch):
    conn = connect(str(tmp_path / "m.db"))
    calls = []
    _model(monkeypatch, calls)
    real = Store.complete

    def broken(self, *a):
        raise OSError("disk full")
    monkeypatch.setattr(Store, "complete", broken)
    with pytest.raises(OSError):
        extract.ingest_conversation(conn, CONV)
    assert Store(conn, "u").list() == []                            # memories rolled back with the failure
    monkeypatch.setattr(Store, "complete", real)
    assert extract.ingest_conversation(conn, CONV).skipped is None  # released: retried at once
    assert len(Store(conn, "u").list()) == 2

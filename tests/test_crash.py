"""Crash-safe ingestion: a worker process is killed (os._exit, no cleanup) during the model call or between writes;
nothing partial survives and the next run learns the conversation exactly once. The model is stubbed."""
import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

import memory.llm as llm
from memory.memory import ingest
from memory.store import Store, connect

ROOT = Path(__file__).resolve().parents[1]
CONV = {"conversation_id": "c1", "user_id": "u", "started_at": "2026-11-20T10:00:00+00:00",
        "messages": [{"role": "user", "content": "I live in Leeds and I teach chemistry"},
                     {"role": "assistant", "content": "ok"}]}
TEXTS = ["Lives in Leeds", "Teaches chemistry"]
OUT = {"memories": [{"subject": "user", "fact": t, "quote": q, "msg": 0, "tense": "current", "change": "new",
                     "replaces": -1, "topic": "", "child": False, "sensitive": "none", "forgotten": False,
                     "standing": False, "until": ""} for t, q in zip(TEXTS, ["I live in Leeds", "I teach chemistry"])]}
META = {"latency_ms": 1, "input_tokens": 1, "output_tokens": 1, "cached": True}

CHILD = textwrap.dedent('''
    import json, os, sys
    sys.path.insert(0, {root!r})
    import memory.llm as llm
    from memory.memory import ingest
    from memory.store import Store, connect
    out, stage = json.loads({out!r}), {stage!r}
    def model(*a, **k):
        if stage == "extraction":
            os._exit(9)                        # killed while the model is running
        return out, {{"latency_ms": 1, "input_tokens": 1, "output_tokens": 1, "cached": True}}
    llm.llm_json = model
    if stage == "persistence":
        real_add = Store.add
        def add(self, **kw):
            real_add(self, **kw); os._exit(9)  # killed after the first memory row, before commit
        Store.add = add
    ingest(connect({db!r}), json.loads({conv!r}))
''')


@pytest.mark.parametrize("stage", ["extraction", "persistence"])
def test_killed_worker_leaves_nothing_and_the_retry_learns_once(tmp_path, monkeypatch, stage):
    db = str(tmp_path / "m.db")
    connect(db).close()
    code = CHILD.format(root=str(ROOT), out=json.dumps(OUT), stage=stage, db=db, conv=json.dumps(CONV))
    assert subprocess.run([sys.executable, "-c", code], env=dict(os.environ)).returncode == 9
    conn = connect(db)
    assert Store(conn, "u").list() == []                            # no partial writes survive the crash
    monkeypatch.setattr(llm, "llm_json", lambda *a, **k: (OUT, META))
    assert ingest(conn, CONV).skipped is None                       # retried at once: no lease to wait for
    assert ingest(conn, CONV).skipped == "processed"                # and only once
    assert sorted(m.text for m in Store(conn, "u").list()) == TEXTS


def test_slow_worker_overtaken_by_another_writes_nothing(tmp_path, monkeypatch):
    """Two workers on the same conversation: the one that commits second finds it processed and writes nothing."""
    db = str(tmp_path / "m.db")
    conn = connect(db)

    def slow_model(*a, **k):
        monkeypatch.setattr(llm, "llm_json", lambda *a, **k: (OUT, META))
        assert ingest(connect(db), CONV).skipped is None            # another worker finishes first
        time.sleep(0.05)
        return OUT, META
    monkeypatch.setattr(llm, "llm_json", slow_model)
    assert ingest(conn, CONV).skipped == "processed"
    assert sorted(m.text for m in Store(conn, "u").list()) == TEXTS   # one copy


def test_persistence_error_rolls_back(tmp_path, monkeypatch):
    conn = connect(str(tmp_path / "m.db"))
    monkeypatch.setattr(llm, "llm_json", lambda *a, **k: (OUT, META))
    real = Store.mark_processed

    def broken(self, *a):
        raise OSError("disk full")
    monkeypatch.setattr(Store, "mark_processed", broken)
    with pytest.raises(OSError):
        ingest(conn, CONV)
    assert Store(conn, "u").list() == []                            # memories rolled back with the failure
    monkeypatch.setattr(Store, "mark_processed", real)
    assert ingest(conn, CONV).skipped is None and len(Store(conn, "u").list()) == 2

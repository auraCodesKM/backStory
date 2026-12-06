"""System guarantees from research/reviews/engineering-audit.md (A1-A6), plus failure, replay, concurrency and restart
behaviour. The LLM is stubbed everywhere: these test our code, not the model."""
import threading
import time

import pytest

import memory.llm as llm
from conftest import conv as _conv, fake_model, item
from memory.memory import handle_turn as handle_user_turn, ingest
from memory.store import Store, Suppressed, connect, format_context

NOW = "2026-12-05"


def _patch(monkeypatch, fn):
    monkeypatch.setattr(llm, "llm_json", fn)


def _extraction(*memories):
    return fake_model(*(item(t, i) for t, i in memories))


def _add(s, text, cid="c0", idx=0, **kw):
    return s.add(text=text, valid_from="2026-11-01", source_conversation_id=cid, source_message_idx=idx, **kw)


# A1: "forget everything" covers what was said earlier in the same conversation
def test_forget_everything_covers_current_conversation(tmp_path, monkeypatch):
    conn = connect(str(tmp_path / "m.db"))
    conv = _conv("c1", "I live in Leeds", "forget everything about me")
    for i in (0, 2):
        handle_user_turn(conn, "u", "c1", conv["messages"][:i + 1], now=NOW)
    _patch(monkeypatch, _extraction(("Lives in Leeds", 0)))
    ingest(conn, conv)
    assert Store(conn, "u").list() == []


# A2: tombstones are enforced at the write boundary, for every caller
def test_store_refuses_to_reinsert_deleted_fact(tmp_path):
    s = Store(connect(str(tmp_path / "m.db")), "u")
    s.delete([_add(s, "Lives in Leeds", cid="c1")])
    with pytest.raises(Suppressed):
        _add(s, "User lives in Leeds", cid="c9", idx=4)           # paraphrase, other conversation
    with pytest.raises(Suppressed):
        _add(s, "Has a cat", cid="c1", idx=0)                      # same source message
    assert _add(s, "Lives in Pune", cid="c9", idx=4)               # a different value is fine


def test_deletion_needs_no_model_call(tmp_path, monkeypatch):
    conn = connect(str(tmp_path / "m.db"))
    s = Store(conn, "u")
    a = _add(s, "Lives in Leeds")

    def boom(*a, **k):
        raise AssertionError("model called")
    _patch(monkeypatch, boom)
    r = handle_user_turn(conn, "u", "c3", [{"role": "user", "content": "forget that I live in Leeds"}], now=NOW)
    assert r.deleted_ids == [a]


# A4: duplicate delivery of the same conversation (sequential or concurrent) is processed once
def test_duplicate_ingest_is_idempotent(tmp_path, monkeypatch):
    conn = connect(str(tmp_path / "m.db"))
    _patch(monkeypatch, _extraction(("Lives in Leeds", 0)))
    conv = _conv("c1", "I live in Leeds")
    first, second = ingest(conn, conv), ingest(conn, conv)
    assert second.skipped == "processed" and len(Store(conn, "u").list()) == 1 and not first.skipped


def test_concurrent_ingest_of_same_conversation_writes_once(tmp_path, monkeypatch):
    db = str(tmp_path / "m.db")
    connect(db).close()
    calls = []

    def slow(*a, **k):
        calls.append(1)
        time.sleep(0.3)   # both workers would be inside the model call at the same time
        return _extraction(("Lives in Leeds", 0))(*a, **k)
    _patch(monkeypatch, slow)
    conv = _conv("c1", "I live in Leeds")
    results, errors = [], []

    def worker():
        try:
            results.append(ingest(connect(db), conv).skipped)
        except Exception as e:   # noqa: BLE001
            errors.append(e)
    ts = [threading.Thread(target=worker) for _ in range(2)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    # The model may run twice (no lease), but only one worker writes: the other finds it processed.
    assert not errors and len(calls) <= 2 and sorted(results, key=str) == [None, "processed"]
    assert len(Store(connect(db), "u").list()) == 1


def test_delete_concurrent_with_ingest_wins(tmp_path, monkeypatch):
    """A deletion that lands while extraction is running must not be undone by the ingest."""
    db = str(tmp_path / "m.db")
    s = Store(connect(db), "u")
    old = _add(s, "Lives in Leeds", cid="c0")

    def extraction_while_user_deletes(*a, **k):
        Store(connect(db), "u").delete([old])     # the user deletes during the model call
        return _extraction(("Lives in Leeds", 0))(*a, **k)
    _patch(monkeypatch, extraction_while_user_deletes)
    ingest(connect(db), _conv("c1", "I still live in Leeds"))
    assert Store(connect(db), "u").list() == []


# A5/A6: malformed model output is never silently accepted or silently lost
def test_malformed_output_is_retryable(tmp_path, monkeypatch):
    conn = connect(str(tmp_path / "m.db"))

    def garbage(*a, **k):
        raise llm.LLMError("model returned invalid JSON")
    _patch(monkeypatch, garbage)
    conv = _conv("c1", "I live in Leeds")
    with pytest.raises(llm.LLMError):
        ingest(conn, conv)
    _patch(monkeypatch, _extraction(("Lives in Leeds", 0)))
    assert not ingest(conn, conv).skipped          # not marked processed: retried
    assert [m.text for m in Store(conn, "u").list()] == ["Lives in Leeds"]


def test_malformed_items_are_dropped_not_fatal(tmp_path, monkeypatch):
    conn = connect(str(tmp_path / "m.db"))
    _patch(monkeypatch, fake_model("just a string", 42, {"fact": None, "msg": 0}, {"fact": "x", "msg": "zero"},
                                   item("Lives in Leeds", 0), item("Has a dog", 7), item("Is a teacher", 1)))
    r = ingest(conn, _conv("c1", "I live in Leeds"))
    assert [m.text for m in Store(conn, "u").list()] == ["Lives in Leeds"]
    # out of range, assistant message: round 7 finds the source by the quote, which is in no user message
    assert [d.reason for d in r.decisions if d.op == "drop"] == ["ungrounded"] * 2


@pytest.mark.parametrize("failure", [TimeoutError("timed out"), ConnectionRefusedError("refused"),
                                     ValueError("not JSON"), KeyError("message")])
def test_provider_failures_become_one_error_type(monkeypatch, failure):
    def broken(body, timeout):
        raise failure
    monkeypatch.setattr(llm, "CACHE_DIR", None)
    monkeypatch.setattr(llm, "call", broken)
    with pytest.raises(llm.LLMError):
        llm.llm_json("s", "u", {"type": "object"}, "qwen3:4b", timeout=0.01)


def test_non_object_reply_is_an_error(monkeypatch):
    monkeypatch.setattr(llm, "CACHE_DIR", None)
    monkeypatch.setattr(llm, "call", lambda body, timeout: (["not", "an", "object"], {}))
    with pytest.raises(llm.LLMError):
        llm.llm_json("s", "u", {"type": "object"}, "qwen3:4b")


# Persistence across restarts: memories, tombstones and pending confirmations survive a reconnect
def test_state_survives_restart(tmp_path):
    db = str(tmp_path / "m.db")
    s = Store(connect(db), "u")
    keep = _add(s, "Lives in Leeds")
    gone = _add(s, "Has a gig on Saturday", cid="c2")
    pend = _add(s, "Plays bass", cid="c3")
    s.delete([gone])
    s.propose_deletion([pend], "c4")
    s.conn.close()
    s2 = Store(connect(db), "u")
    assert [m.id for m in s2.list()] == [keep, pend] and s2.take_pending("c4") == [pend]
    assert s2.is_suppressed("c9", 0, "User has a gig on Saturday")


# Isolation: no Store method can read or change another user's rows
def test_isolation_across_every_entry_point(tmp_path, monkeypatch):
    conn = connect(str(tmp_path / "m.db"))
    a, b = Store(conn, "A"), Store(conn, "B")
    bid = _add(b, "Plays in a band")
    _add(a, "Plays in a band")
    assert b.get(bid) and a.get(bid) is None and a.delete([bid]) == []
    assert b.take_pending("c5") == []
    r = handle_user_turn(conn, "A", "c5", [{"role": "user", "content": "forget my band"}], now=NOW)
    assert bid not in r.deleted_ids and bid not in r.proposed_ids and b.get(bid)
    assert all(m.user_id == "A" for m in a.retrieve("band", NOW))
    with pytest.raises(ValueError):
        Store(conn, "")


# Retrieval: relevant memories only; nothing when nothing applies (abstention); sensitive never always-on
def test_retrieval_relevance_and_abstention(tmp_path):
    s = Store(connect(str(tmp_path / "m.db")), "u")
    km = _add(s, "Uses kilometres for distances", always_on=True)
    half = _add(s, "Training for a half marathon in March", cid="c1", topic="running race")
    diab = _add(s, "Has type 2 diabetes", cid="c2", sensitivity="health", consent=True, topic="sugar diet")
    _add(s, "Lives in Leeds", cid="c3")
    assert {m.id for m in s.retrieve("plan my run this week", NOW)} == {km, half}
    assert [m.id for m in s.retrieve("what's a good laptop under 800?", NOW)] == [km]   # only the standing preference
    assert diab not in {m.id for m in s.retrieve("recommend a novel", NOW)}
    assert format_context([]) == ""


# HMAC key: outside the database, never regenerated, wrong or missing key refuses to open
def test_key_lives_outside_the_database_and_survives_restart(tmp_path):
    import memory.store as store_mod
    db, key = str(tmp_path / "m.db"), bytes.fromhex("ab" * 32)
    s = Store(connect(db, key), "u")
    s.delete([_add(s, "Lives in Leeds")])
    s.conn.close()
    raw = open(db, "rb").read()
    assert key.hex().encode() not in raw and key not in raw
    assert Store(connect(db, key), "u").is_suppressed("c9", 0, "User lives in Leeds")   # restart: tombstone holds
    with pytest.raises(store_mod.KeyConfigError):
        connect(db, bytes.fromhex("cd" * 32))                                              # wrong key: refuse


def test_missing_or_malformed_key_fails_closed(tmp_path, monkeypatch):
    import memory.store as store_mod
    monkeypatch.delenv("MEMORY_HMAC_KEY", raising=False)
    monkeypatch.delenv("MEMORY_HMAC_KEY_FILE", raising=False)
    with pytest.raises(store_mod.KeyConfigError):
        connect(str(tmp_path / "m.db"))
    for bad in ("not-hex", "ab" * 8):
        monkeypatch.setenv("MEMORY_HMAC_KEY", bad)
        with pytest.raises(store_mod.KeyConfigError):
            connect(str(tmp_path / "m.db"))
    monkeypatch.delenv("MEMORY_HMAC_KEY")
    kf = tmp_path / "key"
    kf.write_text("cd" * 32 + "\n")
    monkeypatch.setenv("MEMORY_HMAC_KEY_FILE", str(kf))
    assert connect(str(tmp_path / "m2.db")).hmac_key == bytes.fromhex("cd" * 32)


def test_model_supersession_needs_the_same_fact(tmp_path, monkeypatch):
    """Dev corpus p09: the model chained unrelated facts with its replaces id. Code accepts it only for the same
    fact (a shared content word, or close in meaning); otherwise both memories stay active."""
    conn = connect(str(tmp_path / "m.db"))
    s = Store(conn, "u")
    area = _add(s, "Has lived in the area for 6 years")
    exam = _add(s, "CFA exam is in November", idx=1)
    _patch(monkeypatch, fake_model(item("Husband Peter is a bus driver", 0, replaces=area),
                                   item("CFA exam moved to May", 2, replaces=exam)))
    ingest(conn, _conv("c1", "my husband Peter drives a bus", "x", "my CFA exam moved to May"))
    assert s.get(area).status == "active" and s.get(exam).status == "superseded"

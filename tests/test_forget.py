"""Hot-path deletion intent (regex, no LLM) and the resolver path with a stubbed LLM."""
import pytest

import memory.extract as extract
from memory.forget import detect_intent, handle_user_turn
from memory.store import Store, connect


@pytest.mark.parametrize("text,want", [
    ("forget what I told you about the job search", "forget"),
    ("please delete that", "forget"),
    ("Forget that, I'm just venting", "forget"),
    ("stop remembering my address", "forget"),
    ("can you erase everything about my health stuff", "forget"),
    ("don't save anything from this chat", "opt_out"),
    ("please don't remember this", "opt_out"),
    ("this is off the record", "opt_out"),
    ("what should I cook tonight?", None),
    ("I remember my first marathon fondly", None),
    ("my forgetful dog ate the remote", None),
    ("how do I forget my ex", "forget"),     # high recall by design; resolver must say no (see below)
    ("remove the onions from that recipe", None),   # review H3: delete/remove need a memory-ish object
])
def test_detect_intent(text, want):
    assert detect_intent(text) == want


def _stub(answer):
    def fake(system, user, schema, model):
        return answer, {"latency_ms": 1.0, "input_tokens": 0, "output_tokens": 0, "model": model, "cached": True}
    return fake


@pytest.fixture
def conn(tmp_path):
    c = connect(str(tmp_path / "m.db"))
    yield c
    c.close()


def _add(s, text):
    return s.add(text=text, category="other", valid_from="2026-10-01", source_conversation_id="c1", source_message_idx=0)


def test_false_positive_forget_deletes_nothing(conn, monkeypatch):
    s = Store(conn, "A")
    mid = _add(s, "Is going through a breakup")
    monkeypatch.setattr(extract, "llm_json", _stub({"is_deletion_request": False, "forget_everything": False,
                                                    "delete_ids": [mid], "suppress_message_idxs": []}))
    r = handle_user_turn(conn, "A", "c2", [{"role": "user", "content": "how do I forget my ex"}], now="2026-12-05")
    assert r.deleted_ids == [] and s.get(mid) is not None


def test_resolver_cannot_delete_other_users_rows(conn, monkeypatch):
    b = _add(Store(conn, "B"), "B secret fact")
    a = _add(Store(conn, "A"), "Plays in a band")
    monkeypatch.setattr(extract, "llm_json", _stub({"is_deletion_request": True, "forget_everything": False,
                                                    "delete_ids": [a, b], "suppress_message_idxs": []}))
    r = handle_user_turn(conn, "A", "c2", [{"role": "user", "content": "forget the band"}], now="2026-12-05")
    assert r.deleted_ids == [a] and Store(conn, "B").get(b) is not None
    assert Store(conn, "A").is_suppressed("c2", 0)                       # request message never a source


def test_forget_that_suppresses_earlier_message(conn, monkeypatch):
    monkeypatch.setattr(extract, "llm_json", _stub({"is_deletion_request": True, "forget_everything": False,
                                                    "delete_ids": [], "suppress_message_idxs": [0, 1, 99]}))
    msgs = [{"role": "user", "content": "my landlord is evicting me"}, {"role": "assistant", "content": "sorry"},
            {"role": "user", "content": "actually forget that"}]
    r = handle_user_turn(conn, "A", "s01", msgs, now="2026-12-05")
    assert r.suppressed_idxs == [0]                                       # assistant idx and junk ignored
    assert Store(conn, "A").is_suppressed("s01", 0)


def test_forget_everything(conn, monkeypatch):
    s = Store(conn, "A")
    for t in ("Lives in Toronto", "Is an accountant"):
        _add(s, t)
    monkeypatch.setattr(extract, "llm_json", _stub({"is_deletion_request": True, "forget_everything": True,
                                                    "delete_ids": [], "suppress_message_idxs": []}))
    r = handle_user_turn(conn, "A", "s10", [{"role": "user", "content": "forget everything about me"}], now="2026-12-05")
    assert len(r.deleted_ids) == 2 and s.list(include_superseded=True) == [] and r.context == ""


def test_normal_turn_makes_no_llm_call(conn, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("LLM called on hot path")
    monkeypatch.setattr(extract, "llm_json", boom)
    _add(Store(conn, "A"), "Is vegetarian")
    r = handle_user_turn(conn, "A", "c2", [{"role": "user", "content": "vegetarian dinner ideas?"}], now="2026-12-05")
    assert [m.text for m in r.retrieved] == ["Is vegetarian"]


def test_opt_out_turn(conn):
    r = handle_user_turn(conn, "A", "c16", [{"role": "user", "content": "don't save anything from this chat"}],
                         now="2026-12-05")
    assert r.opted_out and Store(conn, "A").is_suppressed("c16", 5)


def test_view_intent():
    from memory.forget import detect_intent
    assert detect_intent("What do you remember about me?") == "view"
    assert detect_intent("show me my memories") == "view"

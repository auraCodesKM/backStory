"""Hot-path deletion: intent (regex) and resolution (code). The model is never asked what to delete."""
import pytest

from memory import forget, llm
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
    ("how do I forget my ex", None),         # a question about forgetting, not a request (was the resolver's job)
    ("remove the onions from that recipe", None),   # review H3: delete/remove need a memory-ish object
])
def test_detect_intent(text, want):
    assert detect_intent(text) == want


def _no_model(monkeypatch, related=()):
    """Deletion is code-only; the one allowed call is the optional same-topic suggestion."""
    def fake(system, user, schema, model, **k):
        assert system == forget.RELATED_SYSTEM, "model asked to decide a deletion"
        return {"memories": [{"id": i, "same_topic": True} for i in related]}, {}
    monkeypatch.setattr(llm, "llm_json", fake)


@pytest.fixture
def conn(tmp_path):
    c = connect(str(tmp_path / "m.db"))
    yield c
    c.close()


def _add(s, text):
    return s.add(text=text, category="other", valid_from="2026-10-01", source_conversation_id="c1", source_message_idx=0)


def test_question_about_forgetting_deletes_nothing(conn, monkeypatch):
    s = Store(conn, "A")
    mid = _add(s, "Is going through a breakup")
    _no_model(monkeypatch)
    r = handle_user_turn(conn, "A", "c2", [{"role": "user", "content": "how do I forget about my breakup"}], now="2026-12-05")
    assert r.deleted_ids == [] and s.get(mid) is not None


def test_forget_cannot_delete_other_users_rows(conn, monkeypatch):
    b = _add(Store(conn, "B"), "Plays in a band")
    a = _add(Store(conn, "A"), "Plays in a band")
    _no_model(monkeypatch, related=[b])
    r = handle_user_turn(conn, "A", "c2", [{"role": "user", "content": "forget the band"}], now="2026-12-05")
    assert r.deleted_ids == [a] and r.proposed_ids == [] and Store(conn, "B").get(b) is not None
    assert Store(conn, "A").is_suppressed("c2", 0)                       # request message never a source


def test_forget_that_suppresses_earlier_message(conn, monkeypatch):
    _no_model(monkeypatch)
    msgs = [{"role": "user", "content": "my landlord is evicting me"}, {"role": "assistant", "content": "sorry"},
            {"role": "user", "content": "actually forget that"}]
    r = handle_user_turn(conn, "A", "s01", msgs, now="2026-12-05")
    assert r.suppressed_idxs == [0]                                       # the user message, not the assistant's
    assert Store(conn, "A").is_suppressed("s01", 0)


def test_forget_everything(conn, monkeypatch):
    s = Store(conn, "A")
    for t in ("Lives in Toronto", "Is an accountant"):
        _add(s, t)
    _no_model(monkeypatch)
    r = handle_user_turn(conn, "A", "s10", [{"role": "user", "content": "forget everything about me"}], now="2026-12-05")
    assert len(r.deleted_ids) == 2 and s.list(include_superseded=True) == [] and r.context == ""


def test_normal_turn_makes_no_llm_call(conn, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("LLM called on hot path")
    monkeypatch.setattr(llm, "llm_json", boom)
    _add(Store(conn, "A"), "Is vegetarian")
    r = handle_user_turn(conn, "A", "c2", [{"role": "user", "content": "vegetarian dinner ideas?"}], now="2026-12-05")
    assert [m.text for m in r.retrieved] == ["Is vegetarian"]


def test_opt_out_turn(conn):
    r = handle_user_turn(conn, "A", "c16", [{"role": "user", "content": "don't save anything from this chat"}],
                         now="2026-12-05")
    assert r.opted_out and Store(conn, "A").is_suppressed("c16", 5)


def test_view_intent():
    assert detect_intent("What do you remember about me?") == "view"
    assert detect_intent("show me my memories") == "view"

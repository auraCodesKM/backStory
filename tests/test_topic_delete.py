"""Topic deletion with confirmation, and the text rules (F-31, F-34). No model on any of these paths."""
import pytest

from memory import llm, policy
from memory.memory import handle_turn
from memory.store import Store, connect


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(llm, "llm_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("model called")))
    conn = connect(":memory:")
    st = Store(conn, "u")
    add = lambda t, **k: st.add(text=t, valid_from="2026-11-01", source_conversation_id="s", source_message_idx=0, **k)
    ids = {"band": add("Plays bass in a band called The Static", topic="band music"),
           "gig": add("Has a gig this Saturday at the Fox pub", topic="band"),
           "run": add("Training for a half marathon in April", topic="running"),
           "asthma": add("Has asthma", sensitivity="health", consent=True)}
    return conn, st, ids


def _turn(conn, *texts, cid="c9"):
    msgs = []
    for t in texts:
        msgs += [{"role": "user", "content": t}, {"role": "assistant", "content": "ok"}]
    return handle_turn(conn, "u", cid, msgs[:-1], now="2026-12-05")


def test_clearest_match_now_related_on_yes(setup):
    conn, st, ids = setup
    r = _turn(conn, "please forget the stuff about my band")
    assert r.deleted_ids == [ids["band"]] and r.proposed_ids == [ids["gig"]] and st.get(ids["gig"])
    r2 = _turn(conn, "please forget the stuff about my band", "yes please")
    assert r2.deleted_ids == [ids["gig"]] and st.get(ids["run"]) is not None
    assert st.is_suppressed("c-new", 0, "User has a gig at the Fox pub on Saturday")   # no paraphrased re-learning


def test_no_keeps_and_any_other_turn_cancels(setup):
    conn, st, ids = setup
    _turn(conn, "please forget the stuff about my band")
    assert _turn(conn, "please forget the stuff about my band", "no, keep it").deleted_ids == [] and st.get(ids["gig"])
    st.propose_deletion([ids["gig"]], "c9")
    _turn(conn, "what should I cook tonight?")
    assert st.take_pending("c9") == [] and st.get(ids["gig"]) is not None


def test_category_request_reaches_only_that_category(setup):
    conn, st, ids = setup
    r = _turn(conn, "please forget my health information")
    assert r.deleted_ids == [ids["asthma"]] and ids["run"] not in r.proposed_ids


def _admit(text):
    conv = {"conversation_id": "c", "messages": [{"role": "user", "content": "hi"}]}
    return policy.admit({"text": text, "msg": 0}, conv, Store(connect(":memory:"), "u"))


def test_text_rules_reject_questions_daydreams_hyperbole():
    for t in ("User asks about cat vaccines", "User is curious about rabies rules", "User daydreams about Tokyo",
              "Drank a thousand coffees this week", "Is the worst cook in the universe"):
        ok, reason, _ = _admit(t)
        assert not ok and reason in ("request_not_fact", "hypothetical", "hyperbole"), (t, reason)
    assert _admit("Asks for metric units always")[0]
    assert _admit("Lives in Leeds")[0]


def test_child_name_from_earlier_rejection_blocks_later_fact():
    st = Store(connect(":memory:"), "u")
    conv = {"conversation_id": "c", "messages": [{"role": "user", "content": "hi"}]}
    m = lambda t, child=False: {"text": t, "msg": 0, "child": child}
    assert policy.admit(m("Daughter Maya, 8, wants to run the kids' race", True), conv, st)[1] == "child"
    assert policy.admit(m("Family of three; Maya is a picky eater"), conv, st)[1] == "child"
    assert policy.admit(m("Has a brother named Tom"), conv, st)[0]
    assert policy.admit(m("Swims on Thursdays"), conv, st)[0]
    assert Store(st.conn, "other").mentions_child("Maya likes chess") is False   # per user

"""F-31 topic deletion with confirmation, and the F-34 text rules. The LLM is stubbed: these test the code."""
import memory.extract as extract
from memory import forget, llm
from memory.store import Store, connect


def _store():
    conn = connect(":memory:")
    st = Store(conn, "u")
    add = lambda t, **k: st.add(text=t, category="other", valid_from="2026-11-01", source_conversation_id="s",
                                source_message_idx=0, **k)
    ids = {"band": add("Plays bass in a band called The Static", tags=["band", "music"]),
           "gig": add("Has a gig this Saturday at the Fox pub"),
           "run": add("Training for a half marathon in April"),
           "asthma": add("Has asthma", sensitivity="health", consent="explicit", consent_msg_idx=0)}
    return conn, st, ids


def _stub(monkeypatch, ids, related):
    def fake(system, user, schema, model, **k):
        assert system == forget.RELATED_SYSTEM   # the only model call: a suggestion
        return {"memories": [{"id": ids[k], "same_topic": True} for k in related]}, {}
    monkeypatch.setattr(llm, "llm_json", fake)


def _turn(conn, msgs):
    return forget.handle_user_turn(conn, "u", "c9", msgs, now="2026-12-05")


def _forget_then_suggest(conn, msgs=None):
    """The live turn deletes; the caller then runs the suggestion off the reply path (as cli.py does)."""
    msgs = msgs or ASK
    r = _turn(conn, msgs)
    return r, forget.suggest_related(conn, "u", "c9", msgs[-1]["content"], r.deleted)


ASK = [{"role": "user", "content": "please forget the stuff about my band"}]
THEN = lambda *replies: ASK + [x for t in replies for x in ({"role": "assistant", "content": "ok"},
                                                            {"role": "user", "content": t})]


def test_related_is_proposed_not_deleted_then_yes_deletes(monkeypatch):
    conn, st, ids = _store()
    _stub(monkeypatch, ids, ["gig"])
    r, suggested = _forget_then_suggest(conn)
    assert r.deleted_ids == [ids["band"]] and suggested == [ids["gig"]] and st.get(ids["gig"]) is not None
    r1 = _turn(conn, THEN("thanks"))                          # next turn asks
    assert r1.proposed_ids == [ids["gig"]] and "Has a gig" in r1.context and r1.deleted_ids == []
    r2 = _turn(conn, THEN("thanks", "yes please"))             # the answer
    assert r2.deleted_ids == [ids["gig"]] and st.get(ids["gig"]) is None and st.get(ids["run"]) is not None
    # paraphrased re-learning of the confirmed deletion is blocked
    assert st.is_suppressed("c-new", 0, "User has a gig at the Fox pub on Saturday")


def test_yes_before_being_asked_confirms_nothing(monkeypatch):
    conn, st, ids = _store()
    _stub(monkeypatch, ids, ["gig"])
    _forget_then_suggest(conn)
    r = _turn(conn, THEN("yes, and what about Kafka?"))       # suggestion not shown yet: this is not an answer
    assert r.deleted_ids == [] and st.get(ids["gig"]) is not None and r.proposed_ids == [ids["gig"]]


def test_no_keeps_and_other_turn_expires(monkeypatch):
    conn, st, ids = _store()
    _stub(monkeypatch, ids, ["gig"])
    _forget_then_suggest(conn)
    _turn(conn, THEN("thanks"))
    assert _turn(conn, THEN("thanks", "no, keep it")).deleted_ids == [] and st.get(ids["gig"]) is not None
    st.propose_deletion([ids["gig"]], "c9")
    _turn(conn, [{"role": "user", "content": "what should I cook tonight?"}])
    assert st.pending_deletion() == [] and st.get(ids["gig"]) is not None


def test_category_request_never_proposes_fitness(monkeypatch):
    conn, st, ids = _store()
    _stub(monkeypatch, ids, ["run"])
    r, suggested = _forget_then_suggest(conn, [{"role": "user", "content": "please forget my health information"}])
    assert r.deleted_ids == [ids["asthma"]] and suggested == []


def test_hallucinated_or_foreign_ids_are_ignored(monkeypatch):
    conn, st, ids = _store()
    other = Store(conn, "someone_else").add(text="Lives in Oslo", category="location", valid_from="2026-11-01",
                                            source_conversation_id="x", source_message_idx=0)
    monkeypatch.setattr(llm, "llm_json", lambda *a, **k: (
        {"memories": [{"id": other, "same_topic": True}, {"id": 999, "same_topic": True}]}, {}))
    assert _forget_then_suggest(conn)[1] == []


def test_yes_in_another_conversation_confirms_nothing(monkeypatch):
    conn, st, ids = _store()
    _stub(monkeypatch, ids, ["gig"])
    _forget_then_suggest(conn)
    _turn(conn, THEN("thanks"))                               # asked in c9
    r = forget.handle_user_turn(conn, "u", "c-next-day", [{"role": "user", "content": "yes, a pasta recipe please"}],
                                now="2026-12-06")
    assert r.deleted_ids == [] and st.get(ids["gig"]) is not None and st.pending_deletion() == []


def test_suggestion_failure_keeps_the_deletion(monkeypatch):
    conn, st, ids = _store()

    def slow(*a, **k):
        raise llm.LLMError("timed out")
    monkeypatch.setattr(llm, "llm_json", slow)
    r, suggested = _forget_then_suggest(conn)
    assert r.deleted_ids == [ids["band"]] and suggested == [] and st.pending_deletion() == []


def _admit(text, category="other"):
    conv = {"conversation_id": "c", "messages": [{"role": "user", "content": "hi"}]}
    mem = {"text": text, "subject": "user", "category": category, "sensitivity": "none", "source_message_idx": 0}
    return extract.admit(mem, conv, Store(connect(":memory:"), "u"), set(), {})


def test_text_rules_reject_questions_daydreams_hyperbole():
    for t in ("User asks about cat vaccines", "User is curious about rabies rules", "User daydreams about Tokyo",
              "Drank a thousand coffees this week", "Is the worst cook in the universe"):
        ok, reason, _, _ = _admit(t)
        assert not ok and reason in ("request_not_fact", "hypothetical", "hyperbole"), (t, reason)
    assert _admit("Asks for metric units always", "preference")[0]
    assert _admit("Lives in Leeds", "location")[0]


def test_child_name_from_earlier_rejection_blocks_later_fact():
    st = Store(connect(":memory:"), "u")
    conv = {"conversation_id": "c", "messages": [{"role": "user", "content": "hi"}]}
    m = lambda t, child=False: {"text": t, "subject": "user", "category": "relationship", "sensitivity": "none",
                                "about_child": child, "source_message_idx": 0}
    assert extract.admit(m("Daughter Maya, 8, wants to run the kids' race", True), conv, st, set(), {})[1] == "child"
    assert extract.admit(m("Family of three; Maya is a picky eater"), conv, st, set(), {})[1] == "child"
    assert extract.admit(m("Has a brother named Tom"), conv, st, set(), {})[0]
    assert extract.admit(m("Swims on Thursdays"), conv, st, set(), {})[0]
    assert Store(st.conn, "other").mentions_child("Maya likes chess") is False   # per user

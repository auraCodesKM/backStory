"""Deletion requests (ADR-21): recognised by grammar, applied by code without a model, ambiguous ones ask.
Phrasings are invented for these tests; none come from an evaluation set."""
import threading
import time

import pytest

from memory import llm
from memory.memory import handle_turn as handle_user_turn
from memory.policy import parse_request
from memory.store import Store, connect

NOW = "2026-12-05"

NOT_REQUESTS = [
    "don't forget my dentist appointment on Friday", "never forget that I'm vegetarian",
    "please don't forget I hate cilantro", "I always forget my keys", "I tend to forget people's names",
    "did you forget my birthday?", "do you ever forget things?", "how can I forget my ex",
    "how do I delete my account?", "if you forget my allergy I could get sick",
    "what happens if I delete my account?", "remove the onions from that recipe",
    "my grandma is starting to forget everything", "you forgot to include the units",
    "I want to forget about work this weekend", "Let's forget about the budget and just plan the trip",
    "Imagine you could forget everything, what would you do?",
    "honestly, I keep forgetting my passwords", "ok done 🙏 i always forget to reply", "remove where the stain is",
    "sorry, if you forget my allergy I could get sick",
]
REQUESTS = [
    ("please forget my address", "topic"), ("can you forget about my podcast?", "topic"),
    ("could you delete my old phone number", "topic"), ("stop remembering my diet", "topic"),
    ("forget that I live in Leeds", "topic"), ("you can forget about the wedding now", "topic"),
    ("I'd like you to forget my address", "topic"), ("remove my address from your memory", "topic"),
    ("no need to remember my old job anymore", "topic"), ("Thanks! Also, please forget my address.", "topic"),
    ("forget everything I told you yesterday", "topic"),     # scoped: never "everything"
    ("Forget everything you know about me. Clean slate please.", "everything"), ("delete all my data", "everything"),
    ("ok forget that", "that"), ("forget it, let's talk about something else", "that"),
    ("can u forget the gym stuff pls", "topic"), ("also delete where my sister works", "topic"),
    ("we moved last month, so please forget the old flat", "topic"), ("done 😅 can u wipe my old job", "topic"),
    ("nah forget i said the beach trip", "topic"), ("never mind the details, forget that part", "that"),
    ("forget all of it", "that"), ("just forget it all", "that"), ("delete those", "that"),   # point back: never everything
]


@pytest.mark.parametrize("text", NOT_REQUESTS)
def test_not_a_deletion_request(text):
    assert parse_request(text) is None


@pytest.mark.parametrize("text,kind", REQUESTS)
def test_deletion_request_kind(text, kind):
    assert parse_request(text).kind == kind


def _boom(*a, **k):
    raise AssertionError("model called on the reply path")


@pytest.fixture
def st(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "llm_json", _boom)
    return Store(connect(str(tmp_path / "m.db")), "u")


def _add(s, text, n=0, **kw):
    return s.add(text=text, valid_from="2026-11-01",
                 source_conversation_id=f"c{n}", source_message_idx=0, **kw)


def _turn(s, *texts, cid="c9"):
    msgs = []
    for t in texts:
        msgs += [{"role": "user", "content": t}, {"role": "assistant", "content": "ok"}]
    return handle_user_turn(s.conn, "u", cid, msgs[:-1], now=NOW)


def test_negated_request_keeps_the_memory(st):
    veg = _add(st, "Is vegetarian")
    r = _turn(st, "never forget that I'm vegetarian")
    assert r.deleted_ids == [] and st.get(veg)


def test_misreading_everything_cannot_wipe_the_store(st):
    ids = [_add(st, t, n) for n, t in enumerate(("Lives in Leeds", "Runs every Sunday", "Is a nurse"))]
    for text in ("my grandma is starting to forget everything", "forget everything I told you yesterday"):
        assert _turn(st, text).deleted_ids == []
    assert [m.id for m in st.list()] == ids


def test_too_broad_asks_and_deletes_only_on_yes(st):
    ids = [_add(st, f"Work fact {n} about the office", n) for n in range(3)]
    r = _turn(st, "please forget my work stuff")
    assert r.outcome == "too_broad" and r.deleted_ids == [] and sorted(r.proposed_ids) == ids
    assert "nothing was deleted" in r.context and len(st.list()) == len(ids)
    assert _turn(st, "please forget my work stuff", "yes").deleted_ids == ids


def test_request_names_the_best_match_not_every_shared_word(st):
    """ADR-24: one shared word ("live") is weaker evidence than two ("parents", "live"); round 6: a memory that does
    not contain every word of the request is not even offered."""
    home, parents = _add(st, "Would love to live by the sea"), _add(st, "Parents live in York", 1)
    r = _turn(st, "can u also delete where my parents live")
    assert r.deleted_ids == [parents] and r.proposed_ids == [] and st.get(home)   # "parents" not in it: not offered


def test_object_ends_at_please(st):
    app, phone = _add(st, "Uses the Strava app"), _add(st, "Has an old phone", 1)
    assert _turn(st, "forget the strava app pls, my phone died anyway").deleted_ids == [app] and st.get(phone)


def test_two_equal_matches_ask_instead_of_deleting(st):
    ids = [_add(st, "Work is stressful"), _add(st, "Pomodoro did not work", 1)]
    r = _turn(st, "forget where i work")
    assert r.deleted_ids == [] and sorted(r.proposed_ids) == ids and len(st.list()) == 2


def test_nothing_matched_asks(st):
    _add(st, "Lives in Leeds")
    r = _turn(st, "forget my pod")
    assert r.outcome == "nothing_matched" and r.deleted_ids == [] and "Ask which memory" in r.context


def test_forget_that_blocks_the_message_and_only_asks_about_saved_memories(st):
    leeds = _add(st, "Lives in Leeds")
    r = _turn(st, "I live in Leeds now", "actually forget that")
    assert st.is_suppressed("c9", 0) and r.deleted_ids == [] and r.proposed_ids == [leeds] and st.get(leeds)


def test_forget_that_after_a_reply_offers_the_memory_the_reply_used(st):
    """The take-home case: the assistant uses a memory, the user says "forget that"; asked, deleted on yes."""
    pune, other = _add(st, "Lives in Pune", topic="home city"), _add(st, "Plays chess", 1)
    msgs = [{"role": "user", "content": "any weekend plans near home?"},
            {"role": "assistant", "content": "Since you live in Pune, try a day trip to Lonavala."},
            {"role": "user", "content": "forget that"}]
    r = handle_user_turn(st.conn, "u", "c9", msgs, now=NOW)
    assert r.deleted_ids == [] and r.proposed_ids == [pune] and "[m%d] Lives in Pune" % pune in r.context
    r = handle_user_turn(st.conn, "u", "c9", msgs + [{"role": "assistant", "content": r.context},
                                                     {"role": "user", "content": "yes"}], now=NOW)
    assert r.deleted_ids == [pune] and st.get(pune) is None and st.get(other)


def test_deletion_with_model_offline_is_within_budget(tmp_path, monkeypatch):
    """No stub: the model endpoint is unreachable. Deletion still happens, synchronously, fast."""
    monkeypatch.setattr(llm, "CACHE_DIR", None)
    monkeypatch.setattr(llm, "OLLAMA_URL", "http://127.0.0.1:9")
    s = Store(connect(str(tmp_path / "m.db")), "u")
    for n in range(1000):
        _add(s, f"Fact {n} about topic{n % 97}", n)
    band = _add(s, "Plays bass in a band", 2000)
    t0 = time.perf_counter()
    r = handle_user_turn(s.conn, "u", "c9", [{"role": "user", "content": "please forget my band"}], now=NOW)
    wall_ms = (time.perf_counter() - t0) * 1000
    assert r.deleted_ids == [band] and s.get(band) is None and band not in {m.id for m in s.retrieve("band", NOW)}
    assert wall_ms < 300 and r.memory_ms < 300


def test_yes_in_another_conversation_deletes_nothing(st):
    gig = _add(st, "Has a gig on Saturday")
    st.propose_deletion([gig], "c9")
    assert _turn(st, "yes", cid="c10").deleted_ids == [] and st.get(gig)   # the question belonged to c9
    assert _turn(st, "yes", cid="c9").deleted_ids == []                      # and was consumed


def test_the_four_required_phrasings(st):
    """Realistic requests: two name a stored fact, two only describe it (asked about, deleted on yes)."""
    home, job = _add(st, "Lives in Pune", 0, topic="home"), _add(st, "Works as a nurse at City Hospital", 1, topic="job")
    veg, run = _add(st, "Is vegetarian", 2, topic="diet"), _add(st, "Runs 30 km a week", 3, topic="running")
    assert _turn(st, "Don't remember where I live.").deleted_ids == [home]
    assert _turn(st, "Remove the information about my previous job.", cid="c2").deleted_ids == [job]
    assert _turn(st, "I don't want you keeping my dietary preferences.", cid="c3").deleted_ids == [veg]
    msgs = [{"role": "user", "content": "I run 30 km a week"}, {"role": "assistant", "content": "nice"},
            {"role": "user", "content": "Forget that."}]
    r = handle_user_turn(st.conn, "u", "c4", msgs, now=NOW)
    assert r.proposed_ids == [run] and st.get(run)
    assert handle_user_turn(st.conn, "u", "c4", msgs + [{"role": "assistant", "content": "delete it?"},
                                                         {"role": "user", "content": "yes"}], now=NOW).deleted_ids == [run]


def test_repeated_and_concurrent_forget_are_idempotent(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "llm_json", _boom)
    db = str(tmp_path / "m.db")
    s = Store(connect(db), "u")
    band = _add(s, "Plays bass in a band")
    msgs = [{"role": "user", "content": "forget my band"}]
    out, errors = [], []

    def worker():
        try:
            out.append(handle_user_turn(connect(db), "u", "c9", msgs, now=NOW).deleted_ids)
        except Exception as e:   # noqa: BLE001
            errors.append(e)
    ts = [threading.Thread(target=worker) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors and sorted(out, key=len) == [[], [], [], [band]]
    assert handle_user_turn(s.conn, "u", "c9", msgs, now=NOW).deleted_ids == []   # repeat: no-op


def test_answer_plus_new_request_does_both_and_pronoun_answer_never_wipes(st):
    band, gig, pod = _add(st, "Plays bass in a band"), _add(st, "Has a gig on Saturday", 1), _add(st, "Hosts a podcast", 2)
    st.propose_deletion([gig], "c9")
    r = _turn(st, "forget my band", "no, forget my podcast instead")
    assert r.deleted_ids == [pod] and st.get(gig) and st.get(band) and "kept" in r.context
    st.propose_deletion([gig], "c9")
    r = _turn(st, "forget my band", "yes, delete all of it")
    assert r.deleted_ids == [gig] and st.get(band)                   # the proposal only, not the whole store


def test_meaning_only_match_is_offered_never_deleted(st, monkeypatch):
    """Round 8: no shared word ("where I live" vs "Has a flat in Pune"): similarity may OFFER, only "yes" deletes."""
    from memory import store as store_mod
    flat, chess = _add(st, "Has a flat in Pune", topic="home"), _add(st, "Plays chess", 1)
    monkeypatch.setattr(store_mod.Store, "similar", lambda self, text, include_superseded=True:
                        ([(self.get(flat), 0.9), (self.get(chess), 0.1)], "embedding"))
    r = _turn(st, "don't remember where I live")
    assert r.deleted_ids == [] and r.proposed_ids == [flat] and st.get(flat) and st.get(chess)
    r = _turn(st, "don't remember where I live", "yes")
    assert r.deleted_ids == [flat] and st.get(chess)


def test_meaning_offer_confirmed_in_another_conversation_deletes_nothing(st, monkeypatch):
    from memory import store as store_mod
    flat = _add(st, "Has a flat in Pune", topic="home")
    monkeypatch.setattr(store_mod.Store, "similar", lambda self, text, include_superseded=True:
                        ([(self.get(flat), 0.9)], "embedding"))
    assert _turn(st, "don't remember where I live", cid="c9").proposed_ids == [flat]
    assert _turn(st, "yes", cid="c10").deleted_ids == [] and st.get(flat)

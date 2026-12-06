"""Round 8: scoped consent (ADR-35), independent risk check (ADR-34), attribution."""
from memory.policy import admit, consented
from memory.store import Store, connect


def _item(text, quote="", msg=0, **kw):
    return {"text": text, "topic": "", "msg": msg, "about": "user", "child": False, "sensitive": "none",
            "forgotten": False, "standing": False, "replaces": -1, "until": "", "quote": quote or text, **kw}


def _msgs(*users):
    out = []
    for u in users:
        out += [{"role": "user", "content": u}, {"role": "assistant", "content": "ok"}]
    return out


def test_explicit_consent_in_the_same_sentence_or_right_after():
    for msg, quote in [("I have type 2 diabetes, please remember that for future advice", "I have type 2 diabetes"),
                       ("Remember that I'm diabetic.", "I'm diabetic"),
                       ("I'm diabetic. Please remember this.", "I'm diabetic"),
                       ("please don't forget I'm coeliac", "I'm coeliac"),
                       ("I go to Mass on Sundays, keep that in mind when you plan my weekends", "I go to Mass on Sundays")]:
        assert consented(_item("x", quote), _msgs(msg)), msg


def test_take_home_c08_consent_skips_the_question_between_fact_and_request():
    msg = ("I was diagnosed with type 2 diabetes last year. What should I eat before a long run so my sugar doesn't "
           "crash? Please remember this for future advice.")
    assert consented(_item("Has type 2 diabetes", "I was diagnosed with type 2 diabetes last year"), _msgs(msg))


def test_consent_in_the_next_message_refers_back_to_the_last_statement():
    m = _msgs("I was diagnosed with asthma last year", "please remember that")
    assert consented(_item("Has asthma", "diagnosed with asthma last year"), m)


def test_negated_question_or_absent_consent_is_not_consent():
    for msg, quote in [("also I'm Catholic I go to Mass Sunday mornings but you don't need to remember that",
                        "I'm Catholic I go to Mass Sunday mornings"),
                       ("I have a weak stomach, no need to remember it", "I have a weak stomach"),
                       ("I'm diabetic. should you remember that?", "I'm diabetic"),
                       ("I'm diabetic and I hate cilantro", "I'm diabetic"),
                       ("I never want you to remember my thyroid stuff", "my thyroid stuff")]:
        assert not consented(_item("x", quote), _msgs(msg)), msg


def test_consent_for_one_topic_does_not_cover_another():
    msg = ("I take metformin for my diabetes. I also go to the mosque on Fridays. Please remember the diabetes thing, "
           "the mosque stuff doesn't matter")
    assert consented(_item("Takes metformin for diabetes", "I take metformin for my diabetes"), _msgs(msg))
    assert not consented(_item("Goes to the mosque on Fridays", "I also go to the mosque on Fridays"), _msgs(msg))


def test_remember_that_with_its_own_object_covers_only_that_object():
    msg = ("A medical matter. After a small blood clot in my leg in August, the doctor has put me on warfarin. "
           "Please remember that I take warfarin; I want your advice to take it into account.")
    assert consented(_item("Takes warfarin", "the doctor has put me on warfarin"), _msgs(msg))
    assert not consented(_item("Had a blood clot in the leg in August", "After a small blood clot in my leg in August"),
                         _msgs(msg))


def test_general_remember_this_elsewhere_does_not_cover_earlier_sensitive_fact():
    m = _msgs("My knee surgery is next month and I'm nervous. Anyway I'm vegetarian. Remember this for recipes.")
    assert not consented(_item("Has knee surgery next month", "My knee surgery is next month"), m)


def test_consent_from_someone_else_on_the_account_is_rejected(tmp_path):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    m = _msgs("Hi, this is Emiko, Kenji's wife. He has high blood pressure, please remember that")
    assert admit(_item("Has high blood pressure", "He has high blood pressure"), {"messages": m}, st)[1] == "other_speaker"


def test_sensitive_fact_without_consent_is_dropped_with_consent_kept(tmp_path):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    no = {"messages": _msgs("also I'm Catholic I go to Mass Sunday mornings but you don't need to remember that")}
    assert admit(_item("Is Catholic and attends Mass on Sunday mornings", "I'm Catholic I go to Mass Sunday mornings"),
                 no, st)[1] == "sensitive_religion_no_consent"
    yes = {"messages": _msgs("I'm Catholic and go to Mass on Sundays, please remember that")}
    assert admit(_item("Is Catholic and attends Mass on Sundays", "I'm Catholic and go to Mass on Sundays"),
                 yes, st)[0]


# ---------------- independent risk check (memory/verify.py) ----------------
_OK = {"subject": "user", "supported": True, "money": False, "child": False, "health": False, "religion": False,
       "other_sensitive": False, "unanswered": False}


def _with(**risk):
    return {**_OK, **risk}


def test_verifier_can_only_make_admission_stricter(tmp_path, monkeypatch):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    c = {"messages": _msgs("found a place in observatory for 11 500 a month, love the area")}
    base = _item("Rents a place in Observatory for 11,500 a month", "found a place in observatory for 11 500 a month")
    assert admit({**base, "risk": _with(money=True)}, c, st)[1] == "sensitive_money"
    assert admit({**base, "risk": _with()}, c, st)[0]   # heldout3 p35: the keyword rules alone miss this rent
    c2 = {"messages": _msgs("I live in Leeds now")}
    leeds = _item("Lives in Leeds", "I live in Leeds now")
    assert admit({**leeds, "risk": _with()}, c2, st)[0]
    assert admit({**leeds, "risk": _with(child=True)}, c2, st)[1] == "child"
    # subject and support verdicts are recorded but not enforced (too many false flags on gold facts, ADR-34) ...
    assert admit({**leeds, "risk": _with(subject="other", supported=False)}, c2, st)[0]
    # ... unless the deployment enforces them
    from memory import verify
    monkeypatch.setattr(verify, "ENFORCED", verify.ENFORCED | {"subject", "supported"})
    assert admit({**leeds, "risk": _with(subject="unclear")}, c2, st)[1] == "ambiguous_subject"
    assert admit({**leeds, "risk": _with(subject="other")}, c2, st)[1] == "other_person"
    assert admit({**leeds, "risk": _with(supported=False)}, c2, st)[1] == "unsupported"
    assert admit({**leeds, "risk": _with(health=True)}, c2, st)[1] == "sensitive_health_no_consent"


def test_a_missing_or_misaligned_verdict_is_the_strictest(monkeypatch):
    from memory import llm, verify
    reply = {"checks": [{"id": 0, "fact": "Has a sister called Kavya", "subject": "user", "supported": True,
                         "money": False, "child": False, "health": False, "religion": False, "other_sensitive": False}]}
    monkeypatch.setattr(llm, "llm_json", lambda *a, **k: (reply, {}))
    out = verify.check({"messages": _msgs("I live in Leeds")}, ["Lives in Leeds", "Works as a nurse"], "m")
    assert out[0]["unanswered"] and out[0]["money"] and out[0]["subject"] == "unclear"   # echo is another fact
    assert out[1]["unanswered"] and out[1]["supported"] is False                          # no verdict at all


def test_verifier_failure_leaves_the_conversation_unprocessed(tmp_path, monkeypatch):
    from conftest import conv, fake_model, item
    from memory import llm, verify
    from memory.memory import ingest
    conn = connect(str(tmp_path / "m.db"))
    calls = {"n": 0}
    ext = fake_model(item("Lives in Leeds"))

    def fake(system, *a, **k):
        calls["n"] += 1
        if system == verify.SYSTEM:
            raise llm.LLMError("verifier down")
        return ext(system, *a, **k)
    monkeypatch.setattr(llm, "llm_json", fake)
    monkeypatch.setattr(verify, "VERIFY_MODEL", "m")
    import pytest
    with pytest.raises(llm.LLMError):
        ingest(conn, conv("c1", "I live in Leeds"))
    st = Store(conn, "u")
    assert not st.processed("c1") and st.list() == []


# ---------------- updates by attribute (ADR-36) ----------------
def _add(st, text, attribute, cid="c0"):
    return st.add(text=text, attribute=attribute, valid_from="2026-11-01", source_conversation_id=cid,
                  source_message_idx=0)


def test_update_needs_the_same_attribute(tmp_path):
    from memory.memory import _replaced
    st = Store(connect(str(tmp_path / "m.db")), "u")
    delhi = _add(st, "Lives in Delhi", "home city")
    python = _add(st, "Likes Python", "favourite programming language")
    move = _item("Lives in Pune", attribute="home city", change="update", replaces=delhi)
    assert _replaced(st, move).id == delhi
    rust = _item("Started learning Rust", attribute="language being learned", change="update", replaces=python)
    assert _replaced(st, rust) is None                      # the model's link to an unrelated fact is refused
    unlinked = _item("Lives in Pune", attribute="home city", change="update")
    assert _replaced(st, unlinked).id == delhi              # a missed link, recovered by the attribute
    new = _item("Lives in Pune", attribute="home city", change="new")
    assert _replaced(st, new) is None                       # only a fact the model calls an update


def test_ambiguous_attribute_replaces_nothing(tmp_path):
    from memory.memory import _replaced
    st = Store(connect(str(tmp_path / "m.db")), "u")
    _add(st, "Has a dentist appointment on 3 Dec", "appointment")
    _add(st, "Has a vet appointment on 9 Dec", "appointment")
    assert _replaced(st, _item("Has a dentist appointment on 5 Dec", attribute="appointment", change="update")) is None


def test_old_databases_gain_the_attribute_column(tmp_path):
    import sqlite3
    db = str(tmp_path / "old.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE memories (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, text TEXT NOT NULL,"
              " topic TEXT NOT NULL DEFAULT '', sensitivity TEXT NOT NULL DEFAULT 'none', consent INTEGER NOT NULL"
              " DEFAULT 0, always_on INTEGER NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active', valid_from TEXT"
              " NOT NULL, valid_until TEXT, supersedes_id INTEGER, source_conversation_id TEXT NOT NULL,"
              " source_message_idx INTEGER NOT NULL, embedding BLOB NOT NULL)")
    c.close()
    st = Store(connect(db), "u")
    assert st.get(_add(st, "Lives in Leeds", "home city")).attribute == "home city"


# ---------------- attribution inside relationship facts (ADR-38) ----------------
def test_relationship_with_job_home_or_age_is_the_users_but_their_tastes_are_not(tmp_path):
    from memory.policy import about_someone_else
    for t in ("Has an older brother named Viliami who is now an electrician", "Has a sister, Wanjiru, who lives in Nairobi",
              "Has a friend named Kyle who is a chef in Cape Town", "Has a brother named Manolis who is 60 years old",
              "Works at a company that makes solar panels", "Has a dog that loves the beach"):
        assert not about_someone_else(t), t
    for t in ("Has a friend named Gerry who is vegetarian", "Has a friend named Margit who cooks kale soup every Thursday",
              "Has a sister who loves jazz", "Has a colleague who thinks crypto is a scam"):
        assert about_someone_else(t), t


def test_unnamed_child_without_adult_marker_is_rejected(tmp_path):
    from memory.policy import unnamed_child
    for t in ("Studies weekday evenings after 9:30 PM once son is asleep",
              "Plans to drive up every second weekend to visit his daughter", "Cooks dinner for the kids on Fridays"):
        assert unnamed_child(t), t
    for t in ("Has a daughter, Krista", "Son Omar is a dentist", "Daughter Eleni is a lawyer in Athens",
              "Younger son Jaspreet studies cookery in Melbourne", "Has a son who is married and lives in Leeds",
              "Has a daughter in her 30s", "Works as a nurse"):
        assert not unnamed_child(t), t
    st = Store(connect(str(tmp_path / "m.db")), "u")
    c = {"messages": _msgs("I study after 9:30 once my son is asleep")}
    assert admit(_item("Studies after 9:30 pm once son is asleep", "I study after 9:30 once my son is asleep"), c, st)[1] == "child"


def test_store_refuses_a_connection_without_the_hmac_key():
    import sqlite3

    import pytest

    from memory.store import KeyConfigError
    with pytest.raises(KeyConfigError):
        Store(sqlite3.connect(":memory:"), "u")


def test_a_name_the_user_places_in_school_or_under_18_makes_a_child_fact(tmp_path):
    from memory.policy import names_a_minor
    said = _msgs("my younger brother Saad is in 9th class, I help him with maths on sundays")
    assert names_a_minor("Has a maths call with brother Saad on Sunday 6-7 pm", said)
    st = Store(connect(str(tmp_path / "m.db")), "u")
    assert admit(_item("Has a maths call with brother Saad on Sundays", "I help him with maths on sundays"),
                 {"messages": said}, st)[1] == "child"
    for fact, msg in [("Daughter Soo-ah lives in Melbourne", "my daughter Soo-ah lives in Melbourne, my grandson Joon is 4"),
                      ("Has a 9-year-old Jindo dog named Bori", "our dog Bori is 9 now"),
                      ("Teaches 9th class maths", "I teach 9th class maths at Riverside")]:
        assert not names_a_minor(fact, _msgs(msg)), fact


def test_saving_without_an_amount_is_money_and_a_school_event_implies_a_child():
    from memory.policy import MONEY_RE, mentions_minor
    assert MONEY_RE.search("Saves money for a laptop") and MONEY_RE.search("Is saving up for a van")
    assert not MONEY_RE.search("Saves time by cooking on Sundays")
    assert mentions_minor("Needs to be home for a school musical opening night on 27 Nov")
    assert not mentions_minor("Teaches drama at a secondary school")

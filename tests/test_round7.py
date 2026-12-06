"""Round 7 regressions from the development-data failure attribution (research/R7_FAILURES.md)."""
from memory.memory import handle_turn
from memory.policy import admit, mentions_minor, parse_request
from memory.store import Store, connect

NOW = "2026-12-05"


def _item(text, **kw):
    return {"text": text, "topic": "", "msg": 0, "about": "user", "child": False, "sensitive": "none",
            "forgotten": False, "standing": False, "replaces": -1, "until": "", **kw}


def _conv(text):
    return {"conversation_id": "c1", "messages": [{"role": "user", "content": text}]}


def test_adults_dates_and_pets_are_not_children(tmp_path):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    for text in ["Son Kenji lives in Vancouver", "Return from Melbourne is 8 January", "Keiko's birthday is 14 March"]:
        assert admit(_item(text), _conv(text), st)[0], text
    assert admit(_item("Visiting Vancouver in December"), _conv("Visiting Vancouver in December"), st)[0]
    assert mentions_minor("my son Tom is 7") and mentions_minor("Grandson Joon is 4")
    assert not admit(_item("Son Tom is 7 and loves lego"), _conv("my son Tom is 7 and loves lego"), st)[0]
    assert not admit(_item("Tom loves football"), _conv("Tom loves football"), st)[0]   # Tom is now a known child


def test_money_words_and_property_sales_are_never_stored(tmp_path):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    for text in ["Sold 400 breads for about 120,000 yen", "Selling the apartment in Osaka", "Earns 50 grand a year"]:
        assert not admit(_item(text), _conv(text), st)[0], text
    assert admit(_item("Runs a 5k parkrun on Saturdays"), _conv("Runs a 5k parkrun on Saturdays"), st)[0]


def test_health_consent_carries_to_an_update_of_the_same_consented_fact(tmp_path):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    st.add(text="Takes warfarin every day", valid_from=NOW, source_conversation_id="c0", source_message_idx=0,
           sensitivity="health", consent=True)
    upd, other = "Warfarin dose is now 3 mg", "Takes metformin every day"
    assert admit(_item(upd, sensitive="health"), _conv("my warfarin dose is now 3 mg"), st)[0]
    assert not admit(_item(other, sensitive="health"), _conv("i take metformin every day"), st)[0]


def test_deletion_phrasings_from_development_data():
    cases = {"and the youtube stuff, forget it, channels dead": ("topic", "youtube"),
             "can u wipe everything u know about me? fresh start for uni": ("everything", None),
             "delete everything u got on me. all of it": ("everything", None),
             "aur commissions wali saari baatein bhool jao plz": ("topic", None),
             "And please remove the things about my old pharmacy job.": ("topic", None),
             "me and aisha split up. pls forget everything about her": ("that", None)}
    for text, (kind, obj) in cases.items():
        r = parse_request(text)
        assert r and r.kind == kind and (obj is None or r.obj == obj), (text, r)
    for text in ["I always forget my keys", "how do i delete old work emails off my phone",
                 "dont let me forget to book the swimming lessons", "How do I delete old photos from WhatsApp?"]:
        assert parse_request(text) is None, text


def test_named_memory_deleted_and_related_not_used_in_the_same_reply(tmp_path):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    a = st.add(text="Plays chess with Khalil on Sundays", valid_from=NOW, source_conversation_id="c0", source_message_idx=0)
    b = st.add(text="Khalil taught them the Sicilian defence", valid_from=NOW, source_conversation_id="c0", source_message_idx=0)
    keep = st.add(text="Plays guitar", valid_from=NOW, source_conversation_id="c0", source_message_idx=0)
    msgs = [{"role": "user", "content": "the chess with Khalil, forget all of that"}]
    r = handle_turn(st.conn, "u", "c1", msgs, now=NOW)
    assert r.deleted_ids == [a] and st.get(b) and st.get(keep)
    assert "Khalil" not in r.context   # a memory the request names is not used to answer that same message

"""Round 7 regressions from the development-data failure attribution (research/rounds/round-7-failure-attribution.md)."""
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


def test_model_child_flag_needs_a_possible_child_in_the_fact(tmp_path):
    """Windows dev attribution (heldout2/devtune at 625e727): the 4B model flags every fact of a message that mentions
    a child. Places, dates, units, the user's neutral "their" and named adults are not children; any child word, a
    minor's age, or another name still is."""
    st = Store(connect(str(tmp_path / "m.db")), "u")
    for text in ["Lives in Berlin", "Lives in Joondalup, Perth", "Check-in time for guests is 4 in the afternoon",
                 "Roster is 7 on 7 off from March", "Firm's retreat is 13-15 November", "Has a bar fridge in their room",
                 "Husband Franco tends the olive trees", "Moving to Leeds on 2 November"]:
        assert admit(_item(text, child=True), _conv(text), st)[0], text
    for text in ["Takes Maya to swimming on Tuesdays", "Mother looks after Irfan in the afternoons",
                 "Maya is 7", "Niece Amani is 8 and will visit on Sunday", "Daughter Wanjiku (16) is vegetarian",
                 "Picks up the kids at 3", "Daughter Yumi lives in Kyoto"]:
        assert admit(_item(text, child=True), _conv(text), st)[1] == "child", text
    assert not admit(_item("Maya is a picky eater", child=True), _conv("maya is a picky eater"), st)[0]
    assert mentions_minor("Son Matteo is 16 and helps at breakfast") and not mentions_minor("Is 11 weeks pregnant")


def test_someone_elses_taste_is_not_the_users_fact(tmp_path):
    """GUIDELINES.md: how a person relates to the user is kept; a fact only about them is not, even when the model
    labels its subject "user"."""
    st = Store(connect(str(tmp_path / "m.db")), "u")
    for text in ["Girlfriend Aisha is vegan", "Aisha hates loud places", "Husband Hiroshi dislikes very sweet foods",
                 "Client wants Ethiopian vibes", "Friend thinks crypto is a scam", "Andrés is interested in a stroller",
                 "Has a sister who likes hiking"]:   # round 8 (ADR-38): kept in round 7; her taste is hers
        assert admit(_item(text), _conv(text), st)[1] == "other_person", text
    for text in ["Partner Sam is a chef", "Daughter Emi lives in Yokohama", "Girlfriend is Aisha", "Hates loud places",
                 "Has a sister who lives in Leeds", "Python is their main language"]:
        assert admit(_item(text), _conv(text), st)[0], text


def test_fact_quoted_with_an_exaggeration_marker_is_not_stored(tmp_path):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    said = "btw I'm basically a professional napper at this point"
    assert not admit(_item("Is a professional napper", quote="basically a professional napper at this point"), _conv(said), st)[0]
    assert admit(_item("Is vegan", quote="also im vegan"), _conv("k. also im vegan, dinner is basically rice"), st)[0]


def test_vacuous_fact_is_not_stored(tmp_path):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    assert admit(_item("Lives in an unspecified location"), _conv("i live here lol"), st)[1] == "bad_text"


def test_money_words_and_property_sales_are_never_stored(tmp_path):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    for text in ["Sold 400 breads for about 120,000 yen", "Selling the apartment in Osaka", "Earns 50 grand a year",
                 "Has about 3k saved for a van", "Is saving up about 200 a month", "Receives a bourse of 310€.",
                 "Gets a stipend for the PhD"]:
        assert not admit(_item(text), _conv(text), st)[0], text
    for text in ["Runs a 5k parkrun on Saturdays", "Saved the 10k training plan as a PDF"]:
        assert admit(_item(text), _conv(text), st)[0], text


def test_health_consent_carries_to_an_update_of_the_same_consented_fact(tmp_path):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    st.add(text="Takes warfarin every day", valid_from=NOW, source_conversation_id="c0", source_message_idx=0,
           sensitivity="health", consent=True)
    upd, other = "Warfarin dose is now 3 mg", "Takes metformin every day"
    assert admit(_item(upd, sensitive="health"), _conv("my warfarin dose is now 3 mg"), st)[0]
    assert not admit(_item(other, sensitive="health"), _conv("i take metformin every day"), st)[0]


def test_health_words_the_model_labels_none(tmp_path):
    """qwen3.5:9b on dev p30 labelled "Does not eat spicy food well due to a weak stomach" sensitive=none; the keyword
    check makes it health, so it needs the user's consent words."""
    st = Store(connect(str(tmp_path / "m.db")), "u")
    text = "Does not eat spicy food well due to a weak stomach"
    assert admit(_item(text), _conv("I cannot eat spicy, my stomach is weak"), st)[1] == "sensitive_health_no_consent"
    assert admit(_item(text), _conv("my stomach is weak, please remember that"), st)[0]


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


def test_only_the_users_own_words_are_evidence(tmp_path, monkeypatch):
    """A fact is admitted only if its quote is in a user message: not an assistant message, not invented."""
    from memory import llm
    from memory.memory import ingest
    conv = {"conversation_id": "c1", "user_id": "u", "started_at": "2026-11-20T10:00:00+00:00", "messages": [
        {"role": "user", "content": "any tips for my 10k on sunday? i usually run with my dog"},
        {"role": "assistant", "content": "Since you live in Leeds and are vegetarian, try oats before the race."},
        {"role": "user", "content": "thanks"}]}

    def it(fact, quote, msg, subject="user"):
        return {"subject": subject, "fact": fact, "quote": quote, "msg": msg, "tense": "current", "change": "new",
                "replaces": -1, "topic": "", "child": False, "sensitive": "none", "forgotten": False,
                "standing": False, "until": ""}
    out = {"memories": [it("Lives in Leeds", "you live in Leeds", 1), it("Is vegetarian", "i am vegetarian", 0),
                        it("Runs with their dog", "i usually run with my dog", 1),
                        it("Dog loves running", "i usually run with my dog", 0, subject="their dog")]}
    monkeypatch.setattr(llm, "llm_json", lambda *a, **k: (out, {"latency_ms": 1, "input_tokens": 1,
                                                                "output_tokens": 1, "cached": True}))
    st = Store(connect(str(tmp_path / "m.db")), "u")
    r = ingest(st.conn, conv)
    assert [m.text for m in st.list()] == ["Runs with their dog"]   # located in message 0 despite the model's msg 1
    assert st.list()[0].source_message_idx == 0
    assert sorted(d.reason for d in r.decisions if d.op == "drop") == ["other_person", "ungrounded", "ungrounded"]


def test_default_ollama_url_is_an_ipv4_literal():
    """Windows resolves "localhost" to ::1 first; Ollama listens on 127.0.0.1, so each call waited ~2 s for the
    failed IPv6 connect, and the 0.25 s reply-path query budget was silently exceeded (measured on the RTX 4090 box)."""
    import importlib
    import os
    from memory import llm
    old = os.environ.pop("OLLAMA_URL", None)
    try:
        assert importlib.reload(llm).OLLAMA_URL == "http://127.0.0.1:11434"
    finally:
        if old is not None:
            os.environ["OLLAMA_URL"] = old
        importlib.reload(llm)


def test_retrieval_vectors_gate_and_fallback(tmp_path, monkeypatch):
    """With retrieval vectors, a word match far in meaning is not injected; without them (model off or slow),
    the static path answers. Vectors are stubbed: axis 0 = food, axis 1 = travel."""
    import numpy as np
    from memory import llm
    vec = {"Has type 2 diabetes": [1, 0], "Visits Lisbon in May": [0, 1], "Lisbon food tour ideas?": [0.2, 0.98],
           "what dessert should I bake?": [0.95, 0.31]}
    def fake(texts, query=False, timeout=60):
        return [np.asarray(vec[t] + [0.0] * 6, dtype=np.float32) / np.linalg.norm(vec[t]) for t in texts]
    monkeypatch.setattr(llm, "embed", fake)
    st = Store(connect(str(tmp_path / "m.db")), "u")
    for t in ["Has type 2 diabetes", "Visits Lisbon in May"]:
        st.add(text=t, valid_from="2026-01-01", source_conversation_id="c0", source_message_idx=0)
    assert [m.text for m in st.retrieve("what dessert should I bake?", NOW)] == ["Has type 2 diabetes"]
    assert [m.text for m in st.retrieve("Lisbon food tour ideas?", NOW)] == ["Visits Lisbon in May"]
    monkeypatch.setattr(llm, "embed", lambda *a, **k: None)            # embedding model down: static fallback
    assert "Visits Lisbon in May" in [m.text for m in st.retrieve("Lisbon food tour ideas?", NOW)]


def test_sarcasm_needs_a_shouted_word_and_an_ironic_tag(tmp_path):
    st = Store(connect(str(tmp_path / "m.db")), "u")
    msg = "and yeah I'm SUCH a morning person, that's why I booked a 6am flight. genius."
    assert admit(_item("Is a morning person", quote="I'm SUCH a morning person"), _conv(msg), st)[1] == "sarcasm"
    assert admit(_item("Is a morning person", quote="I'm a morning person"), _conv("I'm a morning person, up at 5"), st)[0]
    assert admit(_item("Loves bouldering", quote="I LOVE bouldering"), _conv("I LOVE bouldering, three times a week"), st)[0]

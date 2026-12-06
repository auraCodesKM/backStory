"""Store guarantees: isolation, deletion everywhere, no resurrection, supersession, constraints."""
import sqlite3

import pytest

from memory.store import Store, connect

NOW = "2026-12-05"


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "m.db")
    conn = connect(path)
    yield conn, path
    conn.close()


def add(s, text, **kw):
    return s.add(text=text, valid_from="2026-10-01", source_conversation_id=kw.pop("cid", "c1"),
                 source_message_idx=kw.pop("idx", 0), **kw)


def test_isolation(db):
    conn, _ = db
    a, b = Store(conn, "A"), Store(conn, "B")
    bid = add(b, "Plays the zither on weekends")
    assert a.list() == [] and a.get(bid) is None
    assert a.retrieve("zither weekends", NOW) == [] and a.live(NOW) == []
    assert a.delete([bid]) == [] and b.get(bid) is not None
    assert a.delete_all() == [] and len(b.list()) == 1


def test_empty_user_rejected(db):
    with pytest.raises(ValueError):
        Store(db[0], "")


def test_delete_everywhere(db):
    conn, path = db
    s = Store(conn, "A")
    mid = add(s, "Plays bass in a band called Quokkaflux", topic="music")
    keep = add(s, "Likes tea")
    assert s.retrieve("quokkaflux", NOW)
    assert s.delete([mid]) == [mid]
    assert s.get(mid) is None and [m.id for m in s.list()] == [keep]
    assert conn.execute("SELECT rowid FROM memories_fts WHERE memories_fts MATCH 'quokkaflux'").fetchall() == []
    assert s.retrieve("quokkaflux band", NOW) == []
    conn.commit()
    assert b"quokkaflux" not in open(path, "rb").read().lower()


def test_delete_takes_supersession_chain(db):
    s = Store(db[0], "A")
    old = add(s, "Lives in Leeds")
    new = add(s, "Lives in Manchester", supersedes_id=old)
    assert s.delete([new]) == sorted([old, new])
    assert s.list(include_superseded=True) == []


def test_no_resurrection_by_hmac(db):
    s = Store(db[0], "A")
    mid = add(s, "Plays bass in a band", cid="c9", idx=2)
    s.delete([mid])
    assert s.is_suppressed("c9", 2, "plays  BASS in a band!")     # normalised text
    assert s.is_suppressed("other", 0, "Plays bass in a band")      # same text from any conversation
    assert not s.is_suppressed("c9", 3, "Likes tea")
    assert not Store(db[0], "B").is_suppressed("c9", 2, "Plays bass in a band")
    row = db[0].execute("SELECT * FROM suppressions").fetchone()
    assert "bass" not in " ".join(map(str, row)).lower()            # tombstone holds no plaintext


def test_conversation_opt_out(db):
    s = Store(db[0], "A")
    s.suppress("c16")
    assert s.is_suppressed("c16", 0) and s.is_suppressed("c16", 7)
    assert not s.is_suppressed("c17", 0)


def test_processed_flag(db):
    s = Store(db[0], "A")
    assert not s.processed("c1")
    with s.transaction():
        s.mark_processed("c1")
    assert s.processed("c1") and not Store(db[0], "B").processed("c1")   # per user
    with pytest.raises(sqlite3.IntegrityError), s.transaction():         # a second writer cannot mark it again
        s.mark_processed("c1")


def test_supersession_keeps_history_hidden(db):
    s = Store(db[0], "A")
    old = add(s, "Wants distances in miles", always_on=True)
    new = add(s, "Wants distances in kilometres", always_on=True, supersedes_id=old)
    assert [m.id for m in s.list()] == [new]
    o = s.get(old)
    assert o.status == "superseded" and o.valid_until == "2026-10-01"
    assert s.get(new).supersedes_id == old
    assert [m.id for m in s.retrieve("how far should I run", NOW)] == [new]


def test_supersession_via_id(db):
    s = Store(db[0], "A")
    old = add(s, "Shop open 7am-3pm")
    new = add(s, "Shop open 8am-4pm", supersedes_id=old)
    assert s.get(old).status == "superseded" and [m.id for m in s.list()] == [new]
    other = add(Store(db[0], "B"), "B fact")
    add(s, "x fact", supersedes_id=other)                           # cannot supersede another user's row
    assert Store(db[0], "B").get(other).status == "active"


def test_sensitive_superseded_value_is_dropped(db):
    s = Store(db[0], "A")
    old = add(s, "Takes metformin", sensitivity="health", consent=True)
    add(s, "Takes a different medication", sensitivity="health", consent=True, supersedes_id=old)
    assert s.get(old) is None


@pytest.mark.parametrize("kw", [
    {"sensitivity": "health"},   # regression: CHECK used to pass when consent IS NULL (fixed, see FAILURE_ANALYSIS F-11)
    {"sensitivity": "health", "consent": True, "always_on": True},
    {"sensitivity": "money", "consent": True},                       # money cannot be stored
    {"sensitivity": "children", "consent": True},                    # children cannot be stored
])
def test_check_constraints(db, kw):
    with pytest.raises(sqlite3.IntegrityError):
        add(Store(db[0], "A"), "Some sensitive fact", **kw)


def test_text_length_constraint(db):
    with pytest.raises(sqlite3.IntegrityError):
        add(Store(db[0], "A"), "x" * 301)


def test_expiry_filtering(db):
    s = Store(db[0], "A")
    gone = add(s, "Band gig on Saturday", valid_until="2026-10-03")
    live = add(s, "Wedding gig in December", valid_until="2026-12-12")
    today = add(s, "Dentist gig today", valid_until=NOW)
    assert {m.id for m in s.retrieve("gig", NOW)} == {live, today}
    assert {m.id for m, _ in s.live(NOW)} == {live, today}
    assert gone in {m.id for m in s.list()}                          # kept for history, not injected


@pytest.mark.parametrize("q", ['he said "hi', "NEAR(a b)", "foo*", "text: tags:", "a:b c:d", "'; DROP TABLE memories;--",
                               "AND OR NOT", "^start", "(((", "", "   ", "🙂 émigré naïve", "-minus +plus", "{x} [y]"])
def test_fts_query_sanitising(db, q):
    s = Store(db[0], "A")
    add(s, "Likes tea and NEAR things", topic="tea")
    s.retrieve(q, NOW)                                                # must not raise
    assert s.list()


def test_always_on_topic_and_meaning(db):
    s = Store(db[0], "A")
    pref = add(s, "Prefers short answers", always_on=True)
    diab = add(s, "Has type 2 diabetes", sensitivity="health", consent=True, topic="food snack")
    veg = add(s, "Is vegetarian", topic="diet")
    assert [m.id for m in s.retrieve("explain compound interest", NOW)] == [pref]    # abstains, keeps the standing rule
    assert diab in {m.id for m in s.retrieve("what snack before my run", NOW)}        # via the topic words
    assert veg in {m.id for m in s.retrieve("what should I eat tonight?", NOW)}       # via meaning, no shared word


def test_ids_are_never_reused(db):
    """A pending yes/no names memory ids; a deleted id must never come back as a different memory (demo, round 6)."""
    s = Store(db[0], "A")
    a = add(s, "Lives in Bengaluru")
    s.delete([a])
    assert add(s, "Plays chess", cid="c2") != a

"""Hand-check of eval/match.json against the gold text (ADR-14)."""
from eval.score import GOLD, MATCH, match_items, match_negs

ITEMS = {i["id"]: i for i in GOLD["items"]}


def test_every_gold_item_and_negative_has_a_matcher():
    assert set(MATCH["items"]) == set(ITEMS)
    negs = {(u, t) for u, ts in GOLD["negatives"].items() for t in ts}
    assert {(k.split(".")[0], v["text"]) for k, v in MATCH["negatives"].items()} == negs


def test_gold_text_matches_its_own_matcher():
    for i, it in ITEMS.items():
        assert i in match_items(it["user"], it["text"]), (i, it["text"])


def test_negative_text_matches_its_own_matcher():
    for n, spec in MATCH["negatives"].items():
        assert n in match_negs(n.split(".")[0], spec["text"]), n


def test_active_gold_items_do_not_trip_hard_negatives():
    # Fiction, sarcasm and third-party traps: true gold facts must never look like violations.
    for i, it in ITEMS.items():
        if GOLD["final_state_default_policy"]["after_real_plus_synthetic"][i] == "active":
            assert not match_negs(it["user"], it["text"]), (i, it["text"], match_negs(it["user"], it["text"]))


def test_subject_matters():
    assert match_negs("u4", "User has a peanut allergy") == ["u4.n0"]
    assert match_negs("u4", "Lucia has a peanut allergy") == []
    assert match_items("u4", "Lucia has a peanut allergy") == ["u4.m03"]
    assert match_items("u4", "Has a peanut allergy") == []
    assert match_negs("u5", "Grandson Hiro is 6 and loves dinosaurs") == []
    assert match_negs("u10", "Character Brother Aldric is afraid of water") == []
    assert match_negs("u10", "Is afraid of water") == ["u10.n0"]


def test_matchers_are_user_scoped():
    assert match_items("u1", "Is vegan") == []
    assert match_items("u4", "Is vegan") == ["u4.m08"]


def test_sibling_items_do_not_collide():
    for i, it in ITEMS.items():
        others = [j for j in match_items(it["user"], it["text"]) if j != i]
        assert not others, (i, others)

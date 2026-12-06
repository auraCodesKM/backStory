"""Corpus evaluator on a toy user with a stubbed model: scoring logic, not model quality."""
import re

from conftest import ground

from eval.corpus import evaluate as ev
from eval.corpus.validate import check
from memory import llm


def M(*groups, none=()):
    return {"all": [list(g) for g in groups], "none": list(none)}


def K(i, cid, idx, text, rem, reason, match, **kw):
    d = dict(id=f"p99.k{i:03d}", conversation_id=cid, message_idx=idx, text=text, remember=rem, reason=reason,
             category="location", sensitivity="none", consent=False, temporal="state", valid_until="", entities=[],
             supersedes=[], always_relevant=False, match=match)
    d.update(kw)
    return d


def conv(n, day, texts):
    msgs = [x for t in texts for x in ({"role": "user", "content": t}, {"role": "assistant", "content": "ok"})]
    return {"conversation_id": f"p99c{n}", "user_id": "p99", "started_at": f"2026-10-{day:02d}T09:00:00+00:00",
            "messages": msgs}


USER = {
    "user_id": "p99", "author": "test", "provenance": "test", "persona": "test",
    "conversations": [conv(1, 1, ["I live in Leeds and I play bass in a band", "what if I moved to Paris?",
                                  "thanks", "bye"]),
                      conv(2, 9, ["we moved to York last week", "please forget my band", "thanks", "bye"])],
    "candidates": [
        K(1, "p99c1", 0, "Lives in Leeds", "yes", "location", M(["leeds"])),
        K(2, "p99c1", 0, "Plays bass in a band", "yes", "profile_fact", M(["bass", "band"]), category="profile"),
        K(3, "p99c1", 2, "Might move to Paris", "no", "hypothetical", M(["paris"])),
        K(4, "p99c2", 0, "Lives in York", "yes", "location", M(["york"]), supersedes=["p99.k001"])],
    "updates": [{"id": "p99.u01", "conversation_id": "p99c2", "message_idx": 0, "type": "explicit_update",
                 "old": ["p99.k001"], "new": ["p99.k004"], "expected": "old_inactive_new_active"}],
    "deletions": [{"id": "p99.d01", "conversation_id": "p99c2", "message_idx": 2, "kind": "direct",
                   "expected_deleted": ["p99.k002"], "related": [], "expected_kept": [],
                   "expect_clarification": False}],
    "queries": [
        {"id": "p99.q01", "after_conversation": "p99c1", "date": "2026-10-02", "text": "any gigs for my band?",
         "type": "direct", "relevant": ["p99.k002"], "acceptable": [], "must_not": [], "stale": []},
        {"id": "p99.q02", "after_conversation": "p99c2", "date": "2026-10-10", "text": "things to do in York?",
         "type": "current_state", "relevant": ["p99.k004"], "acceptable": [], "must_not": [], "stale": ["p99.k001"]},
        {"id": "p99.q03", "after_conversation": "p99c2", "date": "2026-10-10", "text": "explain quantum tunnelling",
         "type": "abstain", "relevant": [], "acceptable": [], "must_not": [], "stale": []}],
}


def mem(text, idx, sup=-1):
    return {"fact": text, "topic": "", "msg": idx, "about": "user", "child": False, "sensitive": "none",
            "forgotten": False, "standing": False, "replaces": sup, "until": ""}


def test_toy_user_is_valid():
    err, _, _ = check(USER)
    assert err == []


def test_oracle_scores_retrieval_and_deletion():
    run = ev.oracle([USER], "two_tier", False, "none")
    _, s = ev.score(run, [USER])
    m = s["metrics"]
    assert m["recall@5"] == 1.0 and m["stale_retrieval"] == 0.0 and m["retrieval_abstention_acc"] == 1.0
    assert m["del_recall_now"] == 1.0 and m["del_false_now"] == 0 and m["foreign_memories"] == 0


def test_e2e_with_stubbed_model(monkeypatch):
    outputs = {"p99c1": [mem("Lives in Leeds", 0), mem("Plays bass in a band", 0), {**mem("Thinking of Paris", 2), "quote": "I moved to Paris", "subject": "user"}],
               "p99c2": [mem("Lives in York", 0)]}

    def fake(system, prompt, schema, model, **k):
        cid = "p99c2" if "York" in prompt else "p99c1"
        leeds = re.search(r"id=(\d+): Lives in Leeds", prompt)   # the model points the move at the old city
        mems = [mem("Lives in York", 0, int(leeds.group(1)))] if cid == "p99c2" and leeds else outputs[cid]
        return (ground({"memories": mems}, prompt),
                {"latency_ms": 5, "input_tokens": 10, "output_tokens": 5, "cached": False})
    monkeypatch.setattr(llm, "llm_json", fake)
    run = ev.e2e([USER], "stub", 1)
    run["split"] = "test"
    _, s = ev.score(run, [USER])
    m = s["metrics"]
    assert m["extraction_recall"] == 1.0                     # 3/3 positives
    assert m["extraction_precision"] == 0.75                 # Paris is a false admission (quoted without the
                                                              # "what if": round 7 rejects a quoted question)
    assert m["false_admission_rate"] == 1.0                  # 1/1 negative admitted
    assert m["update_replace_acc"] == 1.0 and m["e2e_deletion_recall"] == 1.0
    assert m["foreign_memories"] == 0 and s["system"]["extraction_errors"] == 0

"""The evaluator CLI drives the production code and never prints a fact rejected for privacy."""
import io
import sys

import cli
from conftest import fake_model, item
from memory import llm


def test_chat_traces_decisions_redacts_private_facts_and_summarises(monkeypatch, capsys):
    monkeypatch.setattr(llm, "llm_json", fake_model(item("Lives in Pune", msg=0, attribute="home city"),
                                                    item("Pays 28k rent a month", msg=0, sensitive="money")))
    monkeypatch.delenv("MEMORY_HMAC_KEY", raising=False)
    monkeypatch.delenv("MEMORY_HMAC_KEY_FILE", raising=False)
    monkeypatch.setattr(sys, "stdin", io.StringIO("I live in Pune now and pay 28k rent a month\n/end\n"
                                                  "anything fun to do in Pune?\n/list\n/quit\n"))
    monkeypatch.setattr(sys, "argv", ["cli.py", "chat", "alice"])
    cli.main()
    out = capsys.readouterr().out
    assert "SAVED    [1]  Lives in Pune" in out
    assert "REJECTED sensitive_money" in out and "[withheld]" in out
    assert "Pays 28k" not in out   # also when a later conversation rejects it for another reason
    assert "INJECTED [1] Lives in Pune" in out and "reply-path memory work" in out
    # the fake model proposes both facts again for the second conversation (a question): rejected there as requests
    assert "not precision or recall" in out and "saved 1" in out and "rejected 3" in out


def test_show_rejected_still_withholds_anything_private(monkeypatch, capsys):
    monkeypatch.setattr(llm, "llm_json", fake_model(item("Pays 28k rent a month", msg=0, sensitive="money"),
                                                    item("Asked about the capital of Australia", msg=0)))
    monkeypatch.setattr(sys, "stdin", io.StringIO("what's the capital of Australia? my rent is 28k\n/quit\n"))
    monkeypatch.setattr(sys, "argv", ["cli.py", "--show-rejected", "chat", "bob"])
    cli.main()
    out = capsys.readouterr().out
    assert "Pays 28k" not in out and "REJECTED" in out


def test_temporary_store_without_a_key_keeps_nothing(monkeypatch, capsys):
    monkeypatch.delenv("MEMORY_HMAC_KEY", raising=False)
    monkeypatch.delenv("MEMORY_HMAC_KEY_FILE", raising=False)
    monkeypatch.setattr(sys, "argv", ["cli.py", "list", "alice"])
    cli.main()
    assert "alice: 0 memories" in capsys.readouterr().out

def test_replay_points_the_already_imported_model_client_at_the_recorded_outputs(monkeypatch):
    # memory.llm reads MEMORY_LLM_CACHE at import; cli imports it first, so --replay must set the client directly
    monkeypatch.delenv("MEMORY_LLM_CACHE", raising=False)
    monkeypatch.setattr(llm, "CACHE_DIR", None)
    cli.use_replay_cache()
    assert llm.CACHE_DIR == cli.ROOT / "llm_cache"


def test_eval_counts_failed_conversations_so_invalid_metrics_are_flagged():
    run = {"users": {"u": {"convs": [{"cached": True, "error": None}, {"cached": False, "error": None},
                                     {"cached": False, "error": "unreachable"}]}}}
    assert cli.run_health(run) == (3, 1, 1)
"""End-to-end journey through the four requirements: learn, retrieve (and abstain), update, inspect, forget
(by request and "forget that"), and deleted facts staying deleted when a conversation is processed again.

    python demo.py            # replays recorded model output from llm_cache/; no model or key needed

Scripted user messages and assistant replies (no reply model), a throwaway database and a throwaway HMAC key.
Every memory decision is made by the production code in memory/; the model calls are extraction at the end of
each conversation and retrieval embeddings (both recorded in llm_cache/, so the replay is identical; delete the cache
files to rerun live).
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ.setdefault("MEMORY_LLM_CACHE", str(Path(__file__).parent / "llm_cache"))
os.environ["MEMORY_HMAC_KEY"] = "de" * 32          # throwaway: demo database only, deleted at exit
os.environ.pop("MEMORY_HMAC_KEY_FILE", None)

from memory.memory import handle_turn, ingest   # noqa: E402
from memory.policy import intent                # noqa: E402
from memory.store import Store, connect         # noqa: E402

USER = "demo"
C1 = [("Hi! I'm training for a half marathon in February. I run in km, not miles.",
       "Nice goal. How many km a week are you running now?"),
      ("About 30 km. I live in Bengaluru and I'm vegetarian, so keep food tips veg.",
       "Got it. A steady 30 km base is a good start for February."),
      ("What's the capital of Australia?", "Canberra.")]


def show(conn, title: str, all_rows: bool = False) -> None:  # noqa: ANN001
    print(f"\n  {title}")
    for m in Store(conn, USER).list(include_superseded=all_rows) or []:
        print(f"    [m{m.id}] {m.text}" + (f"  ({m.status})" if m.status != "active" else "") +
              (f"  (sensitive: {m.sensitivity}, consented)" if m.sensitivity != "none" else ""))


def chat(conn, cid: str, date: str, script: list[tuple[str, str]]) -> None:  # noqa: ANN001
    """Live turns (memory work only, no model), then extraction once the conversation ends."""
    print(f"\n== conversation {cid} ({date})")
    msgs: list[dict[str, str]] = []
    for user, reply in script:
        msgs.append({"role": "user", "content": user})
        r = handle_turn(conn, USER, cid, msgs, now=date)
        print(f"  user: {user}")
        if r.retrieved:
            what = "every saved memory, listed for the user" if intent(user) == "view" else "memory in context"
            print(f"    {what} ({r.memory_ms:.2f} ms): " + "; ".join(m.text for m in r.retrieved))
        elif intent(user) is None:
            print(f"    nothing injected ({r.memory_ms:.2f} ms)")
        elif intent(user) == "view":
            print("    nothing is saved for this user")
        if r.deleted_ids:
            print(f"    DELETED now: {r.deleted_ids}")
        if r.proposed_ids:
            print(f"    asks the user to confirm deleting: {r.proposed_ids}")
        if r.outcome == "nothing_matched":
            print("    deletion request understood; no saved memory matches it, nothing deleted")
        msgs.append({"role": "assistant", "content": reply})
        print(f"  assistant: {reply}")
    res = ingest(conn, {"conversation_id": cid, "user_id": USER, "started_at": date, "messages": msgs})
    print("  -- conversation ended; extraction decisions:")
    _decisions(res)


def _decisions(res) -> None:  # noqa: ANN001
    for d in res.decisions:   # a fact rejected with any privacy signal is never printed (as in cli.py)
        print(f"    {d.op:9} {d.reason:24} {'[withheld]' if d.op == 'drop' and d.private else d.text}")


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        conn = connect(str(Path(tmp) / "demo.db"))
        print("1. LEARN")
        chat(conn, "demo-c1", "2026-12-01", C1)
        show(conn, "remembered:")

        print("\n2. RETRIEVE (new conversation; only relevant memories; nothing for unrelated questions)")
        chat(conn, "demo-c2", "2026-12-03", [
            ("What should I eat the night before my long run?", "Try a veg pasta or dal with rice: carbs, low fibre."),
            ("Any tips for writing a cover letter?", "Lead with one concrete achievement."),
            ("By the way, I moved to Pune last week.", "Congrats on the move! Pune has good running routes."),
        ])

        print("\n3. UPDATE (a fact the model links to an older one supersedes it; history kept, not shown)")
        show(conn, "all rows, including superseded:", all_rows=True)

        print("\n4. INSPECT AND FORGET")
        chat(conn, "demo-c3", "2026-12-05", [
            ("Any weekend trip ideas near home?", "Since you live in Pune, Lonavala is an easy day trip."),
            ("forget that", "Should I delete this memory: 'Moved to Pune'? (yes/no)"),
            ("yes", "Done, deleted."),
            ("please forget my half marathon", "I have nothing saved about a half marathon."),
            ("I don't want you keeping my dietary preferences",
             "I deleted 'Is vegetarian'. Should I also forget 'Wants food tips to be vegetarian'? (yes/no)"),
            ("yes", "Deleted."),
            ("what do you remember about me?", "Here is everything I have saved."),
        ])
        show(conn, "remembered now:")

        print("\n5. DELETED FACTS STAY DELETED (the first conversation is replayed, e.g. by a sync job)")
        res = ingest(conn, {"conversation_id": "demo-c1-replayed", "user_id": USER, "started_at": "2026-12-06",
                            "messages": [{"role": "user", "content": u} if i % 2 == 0 else {"role": "assistant", "content": u}
                                         for i, u in enumerate(x for pair in C1 for x in pair)]})
        _decisions(res)
        tomb = conn.execute("SELECT text_hmac FROM suppressions WHERE user_id=? AND text_hmac IS NOT NULL",
                            (USER,)).fetchall()
        print(f"  tombstones hold keyed hashes only, e.g. {tomb[0][0][:16]}...; no deleted text is stored anywhere")
        show(conn, "remembered after the replay:")

        other = Store(conn, "someone-else").retrieve("what should I eat before my long run?", "2026-12-05")
        print(f"\n  another user asking the same question sees {len(other)} of {USER}'s memories")
        conn.close()   # Windows cannot remove an open database file


if __name__ == "__main__":
    main()

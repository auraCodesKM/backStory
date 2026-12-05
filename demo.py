"""End-to-end journey through the four requirements: learn, retrieve, update, forget ("forget that").

    python demo.py            # replays recorded model output from llm_cache/; no model or key needed

Scripted user messages and assistant replies (no reply model), a throwaway database and a throwaway HMAC key.
Every memory decision is made by the production code in memory/; the only model call is extraction at the end
of each conversation (recorded in llm_cache/, so the replay is identical; delete the cache files to rerun live).
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

os.environ.setdefault("MEMORY_LLM_CACHE", str(Path(__file__).parent / "llm_cache"))
os.environ["MEMORY_HMAC_KEY"] = "de" * 32          # throwaway: demo database only, deleted at exit
os.environ.pop("MEMORY_HMAC_KEY_FILE", None)

from memory.extract import ingest_conversation   # noqa: E402
from memory.forget import handle_user_turn       # noqa: E402
from memory.store import Store, connect          # noqa: E402

USER = "demo"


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
        r = handle_user_turn(conn, USER, cid, msgs, now=date)
        print(f"  user: {user}")
        if r.retrieved:
            print(f"    memory in context ({r.memory_ms:.2f} ms): " + "; ".join(m.text for m in r.retrieved))
        if r.deleted_ids:
            print(f"    DELETED now: {r.deleted_ids}")
        if r.proposed_ids:
            print(f"    asks the user to confirm deleting: {r.proposed_ids}")
        if r.suppressed_idxs:
            print(f"    never learned from: message(s) {r.suppressed_idxs}")
        msgs.append({"role": "assistant", "content": reply})
        print(f"  assistant: {reply}")
    res = ingest_conversation(conn, {"conversation_id": cid, "user_id": USER, "started_at": date, "messages": msgs})
    print("  -- conversation ended; extraction decisions:")
    for d in res.decisions:
        print(f"    {d.op:9} {d.reason:24} {d.text}")


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        conn = connect(str(Path(tmp) / "demo.db"))
        print("1. LEARN")
        chat(conn, "demo-c1", "2026-12-01", [
            ("Hi! I'm training for a half marathon in February. I run in km, not miles.",
             "Nice goal. How many km a week are you running now?"),
            ("About 30 km. I live in Bengaluru and I'm vegetarian, so keep food tips veg.",
             "Got it. A steady 30 km base is a good start for February."),
            ("What's the capital of Australia?", "Canberra."),
        ])
        show(conn, "remembered:")

        print("\n2. RETRIEVE (new conversation; only relevant memories; nothing for unrelated questions)")
        chat(conn, "demo-c2", "2026-12-03", [
            ("What should I eat the night before my long run?", "Try a veg pasta or dal with rice: carbs, low fibre."),
            ("Any tips for writing a cover letter?", "Lead with one concrete achievement."),
            ("By the way, I moved to Pune last week.", "Congrats on the move! Pune has good running routes."),
        ])

        print("\n3. UPDATE (the move superseded the old city; history kept, not shown to the assistant)")
        show(conn, "all rows, including superseded:", all_rows=True)

        print("\n4. INSPECT AND FORGET")
        chat(conn, "demo-c3", "2026-12-05", [
            ("Any weekend trip ideas near home?", "Since you live in Pune, Lonavala is an easy day trip."),
            ("forget that", "Should I delete this memory: 'Lives in Pune'? (yes/no)"),
            ("yes", "Done, deleted."),
            ("please forget my half marathon", "Done."),
            ("what do you remember about me?", "Here is everything I have saved."),
        ])
        show(conn, "remembered now:")
        other = Store(conn, "someone-else").retrieve("what should I eat before my long run?", "2026-12-05")
        print(f"\n  another user asking the same question sees {len(other)} of {USER}'s memories")


if __name__ == "__main__":
    main()

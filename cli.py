"""Command-line demo of the memory layer.

  python cli.py ingest "provided/take home/conversations.jsonl"
  python cli.py list u2 [--all]
  python cli.py forget u2 3
  python cli.py context u2 "what should I eat before my long run?"
  python cli.py chat u2            # interactive; memories extracted when you type /end
  python cli.py dump               # JSON of every user's memories (for unseen-data runs)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import urllib.request
from dataclasses import asdict
from datetime import datetime, timezone

from memory.extract import ingest_conversation, ingest_file
from memory.llm import DEFAULT_MODEL, OLLAMA_URL
from memory.forget import handle_user_turn, suggest_related
from memory.store import KeyConfigError, Store, connect, export_legacy_key


def _now() -> str:
    return os.environ.get("MEMORY_NOW") or datetime.now(timezone.utc).date().isoformat()


def _show(m) -> str:  # noqa: ANN001
    flags = [m.status] if m.status != "active" else []
    if m.sensitivity != "none":
        flags.append(f"SENSITIVE:{m.sensitivity}, consent at msg {m.source_message_idx}")
    if m.always_on:
        flags.append("always-on")
    if m.valid_until:
        flags.append(f"until {m.valid_until}")
    extra = f"  ({'; '.join(flags)})" if flags else ""
    return f"  [{m.id}] {m.text}{extra}   <- {m.source_conversation_id}#{m.source_message_idx}"


def cmd_ingest(conn, a) -> None:  # noqa: ANN001
    for r in ingest_file(conn, a.file, model=a.model):
        print(f"{r.conversation_id} {r.user_id} {r.skipped or ''} {r.latency_ms:.0f}ms"
              f"{' (cached)' if r.cached else ''}")
        for d in r.decisions:
            print(f"    {d.op:9} {d.reason:28} {d.text}")


def cmd_list(conn, a) -> None:  # noqa: ANN001
    mems = Store(conn, a.user).list(include_superseded=a.all)
    print(f"{a.user}: {len(mems)} memories" + ("" if mems else " (nothing remembered)"))
    for m in mems:
        print(_show(m))


def cmd_forget(conn, a) -> None:  # noqa: ANN001
    deleted = Store(conn, a.user).delete(a.ids)
    print(f"deleted: {deleted}" if deleted else "nothing deleted (unknown id for this user)")


def cmd_context(conn, a) -> None:  # noqa: ANN001
    r = handle_user_turn(conn, a.user, "adhoc", [{"role": "user", "content": a.message}],
                         now=_now(), model=a.model, mode=a.mode)
    print(r.context or "(no memory injected)")
    print(f"\nmemory work: {r.memory_ms:.2f} ms")


def _reply(model: str, context: str, messages: list[dict[str, str]]) -> str:
    system = "You are a helpful assistant. Be concise." + (f"\n\n{context}" if context else "")
    body = {"model": model, "stream": False, "think": False, "options": {"temperature": 0.3},
            "messages": [{"role": "system", "content": system}, *messages]}
    req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read())["message"]["content"].strip()


def cmd_chat(conn, a) -> None:  # noqa: ANN001
    cid = f"chat-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}"
    messages: list[dict[str, str]] = []
    print(f"conversation {cid}. Type /end to finish (memories are extracted then), /list to view.")
    for line in sys.stdin:
        text = line.strip()
        if text == "/end":
            break
        if text == "/list":
            cmd_list(conn, argparse.Namespace(user=a.user, all=False))
            continue
        if not text:
            continue
        messages.append({"role": "user", "content": text})
        r = handle_user_turn(conn, a.user, cid, messages, now=_now())
        if r.deleted_ids or r.suppressed_idxs or r.proposed_ids:
            print(f"[memory] deleted {r.deleted_ids}, suppressed messages {r.suppressed_idxs}, asking about {r.proposed_ids}")
        if r.opted_out:
            print("[memory] nothing from this conversation will be saved")
        print(f"[memory] injected {len(r.retrieved)} ({r.memory_ms:.2f} ms): {[m.id for m in r.retrieved]}")
        answer = _reply(a.model, r.context, messages) if a.reply else "(reply generation off; use --reply)"
        messages.append({"role": "assistant", "content": answer})
        print(f"assistant: {answer}")
        if r.deleted:   # same-topic suggestion off the reply path; asked on the next turn if it finds any
            threading.Thread(target=lambda req=text, gone=r.deleted: suggest_related(
                connect(a.db), a.user, cid, req, gone, a.model), daemon=True).start()
    if messages:
        res = ingest_conversation(conn, {"conversation_id": cid, "user_id": a.user,
                                         "started_at": datetime.now(timezone.utc).isoformat(), "messages": messages},
                                  model=a.model)
        print(f"[memory] extracted: {res.skipped or ''}")
        for d in res.decisions:
            print(f"    {d.op:9} {d.reason:28} {d.text}")


def cmd_dump(conn, a) -> None:  # noqa: ANN001
    users = [r[0] for r in conn.execute("SELECT DISTINCT user_id FROM memories ORDER BY user_id")]
    print(json.dumps({u: [asdict(m) for m in Store(conn, u).list(include_superseded=a.all)] for u in users}, indent=1))


def main() -> None:
    p = argparse.ArgumentParser(description="Harmony memory layer")
    p.add_argument("--db", default=os.environ.get("MEMORY_DB", "memory.db"))
    p.add_argument("--model", default=DEFAULT_MODEL)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ingest"); s.add_argument("file")
    s = sub.add_parser("list"); s.add_argument("user"); s.add_argument("--all", action="store_true")
    s = sub.add_parser("forget"); s.add_argument("user"); s.add_argument("ids", type=int, nargs="+")
    s = sub.add_parser("context"); s.add_argument("user"); s.add_argument("message")
    s.add_argument("--mode", default="two_tier", choices=["two_tier", "core_profile", "all", "lexical", "lexical_no_tags"])
    s = sub.add_parser("chat"); s.add_argument("user"); s.add_argument("--reply", action="store_true")
    s = sub.add_parser("dump"); s.add_argument("--all", action="store_true")
    s = sub.add_parser("migrate-key", help="move a pre-2026-12 in-database key to a file (0600)")
    s.add_argument("key_file")
    a = p.parse_args()
    if a.cmd == "migrate-key":
        export_legacy_key(a.db, a.key_file)
        print(f"key written to {a.key_file}; set MEMORY_HMAC_KEY_FILE={a.key_file} (next open removes it from the db)")
        return
    try:
        conn = connect(a.db)
    except KeyConfigError as e:
        sys.exit(f"memory store not opened: {e}")
    {"ingest": cmd_ingest, "list": cmd_list, "forget": cmd_forget, "context": cmd_context,
     "chat": cmd_chat, "dump": cmd_dump}[a.cmd](conn, a)


if __name__ == "__main__":
    main()

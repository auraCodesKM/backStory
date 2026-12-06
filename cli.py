"""Command line for the memory layer.

  python cli.py ingest "provided/take home/conversations.jsonl"
  python cli.py list u2 [--all]
  python cli.py forget u2 3
  python cli.py forget-all u2
  python cli.py context u2 "forget where I live"     # natural-language deletion, opt-out and "yes" work here too
  python cli.py context u2 "what should I eat before my long run?"
  python cli.py chat u2 [--reply]   # interactive; memories are extracted when you type /end
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone

from memory.llm import DEFAULT_MODEL, OLLAMA_URL
from memory.memory import handle_turn, ingest
from memory.store import KeyConfigError, Store, connect


def _now() -> str:
    return os.environ.get("MEMORY_NOW") or datetime.now(timezone.utc).date().isoformat()


def _print_decisions(r) -> None:  # noqa: ANN001
    print(f"{r.conversation_id} {r.skipped or ''} {r.latency_ms:.0f} ms{' (cached)' if r.cached else ''}")
    for d in r.decisions:
        print(f"    {d.op:9} {d.reason:28} {d.text}")


def cmd_ingest(conn, a) -> None:  # noqa: ANN001
    convs = [json.loads(line) for line in open(a.file) if line.strip()]
    for c in sorted(convs, key=lambda c: datetime.fromisoformat(c["started_at"])):
        _print_decisions(ingest(conn, c, model=a.model))


def cmd_list(conn, a) -> None:  # noqa: ANN001
    mems = Store(conn, a.user).list(include_superseded=a.all)
    print(f"{a.user}: {len(mems)} memories")
    for m in mems:
        flags = [x for x in (m.status if m.status != "active" else "", f"sensitive:{m.sensitivity}" if m.consent else "",
                             "always-on" if m.always_on else "", f"until {m.valid_until}" if m.valid_until else "",
                             f"replaces [{m.supersedes_id}]" if m.supersedes_id else "") if x]
        print(f"  [{m.id}] {m.text}{'  (' + '; '.join(flags) + ')' if flags else ''}"
              f"   <- {m.source_conversation_id}#{m.source_message_idx}")


def cmd_forget(conn, a) -> None:  # noqa: ANN001
    print(f"deleted: {Store(conn, a.user).delete(a.ids) or 'nothing (unknown id for this user)'}")


def cmd_forget_all(conn, a) -> None:  # noqa: ANN001
    print(f"deleted {len(Store(conn, a.user).delete_all())} memories; conversations already read will not be re-read")


def cmd_context(conn, a) -> None:  # noqa: ANN001
    r = handle_turn(conn, a.user, "adhoc", [{"role": "user", "content": a.message}], now=_now())
    if r.deleted_ids or r.proposed_ids or r.opted_out:
        print(f"[memory] deleted {r.deleted_ids}, asking about {r.proposed_ids}{', opted out' * r.opted_out}")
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
        r = handle_turn(conn, a.user, cid, messages, now=_now())
        if r.deleted_ids or r.proposed_ids:
            print(f"[memory] deleted {r.deleted_ids}, asking about {r.proposed_ids}")
        if r.opted_out:
            print("[memory] nothing from this conversation will be saved")
        print(f"[memory] injected {[m.id for m in r.retrieved]} ({r.memory_ms:.2f} ms)")
        answer = _reply(a.model, r.context, messages) if a.reply else "(reply generation off; use --reply)"
        messages.append({"role": "assistant", "content": answer})
        print(f"assistant: {answer}")
    if messages:
        _print_decisions(ingest(conn, {"conversation_id": cid, "user_id": a.user, "messages": messages,
                                       "started_at": datetime.now(timezone.utc).isoformat()}, model=a.model))


def main() -> None:
    p = argparse.ArgumentParser(description="Harmony memory layer")
    p.add_argument("--db", default=os.environ.get("MEMORY_DB", "memory.db"))
    p.add_argument("--model", default=DEFAULT_MODEL)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("ingest"); s.add_argument("file")
    s = sub.add_parser("list"); s.add_argument("user"); s.add_argument("--all", action="store_true")
    s = sub.add_parser("forget"); s.add_argument("user"); s.add_argument("ids", type=int, nargs="+")
    s = sub.add_parser("forget-all"); s.add_argument("user")
    s = sub.add_parser("context"); s.add_argument("user"); s.add_argument("message")
    s = sub.add_parser("chat"); s.add_argument("user"); s.add_argument("--reply", action="store_true")
    a = p.parse_args()
    try:
        conn = connect(a.db)
    except KeyConfigError as e:
        sys.exit(f"memory store not opened: {e}")
    {"ingest": cmd_ingest, "list": cmd_list, "forget": cmd_forget, "forget-all": cmd_forget_all, "context": cmd_context, "chat": cmd_chat}[a.cmd](conn, a)


if __name__ == "__main__":
    main()

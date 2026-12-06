"""Memory lifecycle: learn from a finished conversation (`ingest`) and serve one user turn (`handle_turn`).

handle_turn is the reply path: no model call. It answers a pending yes/no, shows memories, honours opt-out,
executes deletion requests and retrieves what to inject. ingest runs after the conversation: one model call
proposes facts, policy.admit decides, Store.add writes; deletion requests in the conversation win over extraction.
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from memory import extract, llm
from memory.policy import (CONFIRM_RE, DATED_RE, DENY_RE, GENERIC, TOPIC_RE, Request, admit, intent, parse_request)
from memory.store import Memory, Store, Suppressed, embed, format_context, stem, stems

ASK_SIMILARITY = 0.40   # a memory that shares no word with the request but is this close in meaning is asked about
REPLACE_SIMILARITY = 0.50   # the model's "replaces" is trusted only for the same fact: a shared word or this close
_GENERIC = {stem(w) for w in GENERIC}


# ---------------- deletion ----------------
def _want(text: str) -> set[str]:
    return stems(text) - _GENERIC


def _shared(a: set[str], b: set[str]) -> int:
    """Shared stems; a 4+ letter stem also matches a longer one it starts ("diet" ~ "dietary")."""
    return sum(1 for x in a if any(x == y or (min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x)))
                                   for y in b))


def _score(m: Memory, req: str, want: set[str]) -> tuple[float, float]:
    """(request words the memory has, share of the memory's words that are those). A word only in the topic
    label counts half. "forget where I live" names "Lives in Leeds" (1 of 2 words) more clearly than
    "Parents live in York" (1 of 3)."""
    in_text = _shared(want, stems(m.text))
    n = in_text + 0.5 * (_shared(want, stems(m.text + " " + m.topic)) - in_text) + \
        0.5 * (m.sensitivity in TOPIC_RE and bool(TOPIC_RE[m.sensitivity].search(req)))   # topic word: half weight
    return n, n / max(len(stems(m.text)), 1)


@dataclass
class Deletion:
    outcome: str = ""              # deleted | everything | nothing_matched | too_broad | maybe | that
    deleted_ids: list[int] = field(default_factory=list)
    ask: list[Memory] = field(default_factory=list)       # listed in the reply, deleted only on yes


def forget(store: Store, conversation_id: str, messages: list[dict[str, str]], req: Request, now: str) -> Deletion:
    """Execute the deletion request in messages[-1]. Deterministic and idempotent.

    everything: every memory and every conversation already learned from, and earlier messages of this chat.
    topic:      the one memory the request names most clearly is deleted now; others sharing a word, or close in
                meaning, are listed for a yes. Two equally clear matches: nothing is deleted until the user confirms. Earlier messages of this chat on the topic are
                never learned from. Superseded versions count: "forget my previous job" reaches the old job.
    that:       the previous user message is never learned from; saved memories it or the last reply mentioned
                are listed for a yes.
    """
    d = Deletion()
    earlier = [(i, m["content"]) for i, m in enumerate(messages[:-1]) if m["role"] == "user"]
    block = []
    if req.kind == "everything":
        d.outcome, d.deleted_ids = "everything", store.delete_all()
        block = [i for i, _ in earlier]
    elif req.kind == "that":
        d.outcome = "that"
        mems = store.list()
        if earlier:
            block = [earlier[-1][0]]
            d.ask = [m for m in mems if _shared(_want(m.text), _want(earlier[-1][1]))]
        if len(messages) > 2 and messages[-2]["role"] == "assistant":   # "Since you live in Pune..." -> that
            used = store.retrieve(messages[-3]["content"], now)
            d.ask += [m for m in used if _shared(_want(m.text), _want(messages[-2]["content"])) and m not in d.ask]
    else:
        want = _want(req.obj)
        mems = store.list(include_superseded=True)
        scored = [(s, m) for m in mems if (s := _score(m, req.obj, want))[0] > 0]
        best = [m for s, m in scored if s == max(s for s, _ in scored)]
        q, vec, named = embed(req.obj), store.vectors(), {m.id for _, m in scored}
        near = [m for m in mems if m.id not in named and float(vec[m.id] @ q) >= ASK_SIMILARITY]
        block = [i for i, c in earlier if _shared(_want(c), want)]
        if len(best) == 1:
            d.outcome, d.deleted_ids = "deleted", store.delete([best[0].id])
            d.ask = [m for _, m in scored if store.get(m.id)] + near
        elif best:
            d.outcome, d.ask = "too_broad", [m for _, m in scored]
        elif near:
            d.outcome, d.ask = "maybe", near
        else:
            d.outcome = "nothing_matched"
    for i in block + [len(messages) - 1]:   # the request message itself is never a memory source
        store.suppress(conversation_id, i)
    return d


# ---------------- reply path ----------------
@dataclass
class TurnResult:
    deleted_ids: list[int] = field(default_factory=list)
    proposed_ids: list[int] = field(default_factory=list)   # asked about in this turn's reply
    outcome: str = ""
    opted_out: bool = False
    retrieved: list[Memory] = field(default_factory=list)
    context: str = ""        # the block to add to the reply prompt
    memory_ms: float = 0.0   # everything this function did, synchronously, on the reply path


ASK_INTRO = {
    "deleted": "Tell the user what was deleted. Ask whether to also forget these related memories (yes/no):",
    "too_broad": "The user's deletion request matches several memories, so nothing was deleted yet. List these and "
                 "ask whether to delete all of them (yes/no):",
    "maybe": "No memory names what the user asked to forget, so nothing was deleted. Ask whether they meant these "
             "(yes/no):",
    "that": "The user's last message will not be saved. Ask whether these saved memories, which that message or "
            "your last reply mentioned, should be deleted too (yes/no):",
}


def handle_turn(conn: sqlite3.Connection, user_id: str, conversation_id: str, messages: list[dict[str, str]],
                *, now: str) -> TurnResult:
    """`messages` = the conversation so far; the last one is the new user message. No model call."""
    t0 = time.perf_counter()
    store, text, res, notes = Store(conn, user_id), messages[-1]["content"], TurnResult(), []
    pending = store.take_pending(conversation_id)
    req = parse_request(text)
    if pending:   # the previous reply asked about these; anything but yes keeps them
        if CONFIRM_RE.search(text):
            res.deleted_ids = store.delete(pending)
            notes.append(f"Tell the user these memories are now deleted: {', '.join(f'm{i}' for i in res.deleted_ids)}.")
        elif DENY_RE.search(text):
            notes.append("Tell the user those memories were kept.")
        if notes and (req is None or req.kind == "that"):   # "yes" / "no, keep it" is an answer, not a request
            req = None
    kind = intent(text)
    if kind == "opt_out":
        store.suppress(conversation_id)
        res.opted_out = True
    if req and kind != "view":
        d = forget(store, conversation_id, messages, req, now)
        res.outcome, res.deleted_ids = d.outcome, res.deleted_ids + d.deleted_ids
        if d.outcome == "nothing_matched":
            notes.append("The user asked to forget something, but no saved memory matches it, so nothing was "
                         "deleted. Ask which memory they mean (they can ask what you remember).")
        if d.ask:
            res.proposed_ids = [m.id for m in d.ask]
            store.propose_deletion(res.proposed_ids, conversation_id)
            notes.append(ASK_INTRO[d.outcome] + "\n" + "\n".join(f"- [m{m.id}] {m.text}" for m in d.ask))
    if kind == "view":
        res.retrieved = store.list()
        res.context = ("The user asked what you remember. List these memories with their ids and say they can delete "
                       "any:\n" + "\n".join(f"- [m{m.id}] {m.text}" for m in res.retrieved)) if res.retrieved else \
            "The user asked what you remember. Nothing is stored about them."
    else:
        res.retrieved = store.retrieve(text, now)
        res.context = format_context(res.retrieved)
    res.context = "\n".join(x for x in [*notes, res.context] if x)
    res.memory_ms = (time.perf_counter() - t0) * 1000
    return res


# ---------------- learning ----------------
@dataclass
class Decision:
    op: str                  # add | supersede | delete | drop
    memory_id: int | None
    text: str
    reason: str


@dataclass
class IngestResult:
    conversation_id: str
    skipped: str | None = None    # processed | opted_out
    decisions: list[Decision] = field(default_factory=list)
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cached: bool = False


def ingest(conn: sqlite3.Connection, conv: dict[str, Any], *, model: str | None = None) -> IngestResult:
    """Learn from one finished conversation, at most once. The model call happens outside any transaction; all
    writes, and the processed mark, commit together or not at all."""
    store, cid, msgs = Store(conn, conv["user_id"]), conv["conversation_id"], conv["messages"]
    res = IngestResult(cid)
    if store.processed(cid):
        res.skipped = "processed"
        return res
    items, meta = extract.propose(conv, store.list(), model or llm.DEFAULT_MODEL)
    res.latency_ms, res.cached = meta["latency_ms"], meta["cached"]
    res.input_tokens, res.output_tokens = meta["input_tokens"], meta["output_tokens"]
    day = conv["started_at"][:10]
    with store.transaction():
        if store.processed(cid):   # another worker finished first
            res.skipped = "processed"
            return res
        requests = [(i, r) for i, m in enumerate(msgs) if m["role"] == "user" and (r := parse_request(m["content"]))]
        for i, r in requests:   # deletion requests not already executed on the live turn
            if not store.is_suppressed(cid, i):
                for mid in forget(store, cid, msgs[:i + 1], r, day).deleted_ids:
                    res.decisions.append(Decision("delete", mid, "", "user_request"))
        if any(m["role"] == "user" and intent(m["content"]) == "opt_out" for m in msgs):
            store.suppress(cid)
            res.skipped = "opted_out"
        for item in items if not res.skipped else []:
            res.decisions.append(_write(store, conv, item, requests, day))
        store.mark_processed(cid)
    return res


def _write(store: Store, conv: dict[str, Any], item: dict[str, Any], requests: list[tuple[int, Request]],
           day: str) -> Decision:
    text = item["text"]
    if any(item["msg"] < i and r.kind == "topic" and _shared(_want(text + " " + item["topic"]), _want(r.obj))
           for i, r in requests):
        return Decision("drop", None, text, "user_asked_to_forget")   # a later "forget my band" in this chat
    ok, reason, sens = admit(item, conv, store)
    if not ok:
        return Decision("drop", None, text, reason)
    old = store.get(item["replaces"]) if item["replaces"] >= 0 else None
    if old and not (old.status == "active" and (_want(old.text) & _want(text) or float(embed(old.text) @ embed(text)) >= REPLACE_SIMILARITY)):
        old = None   # "replaces" pointing at an unrelated fact is ignored: never hide a fact on a model guess
    try:
        mid = store.add(text=text, topic=item["topic"], valid_from=day, source_conversation_id=conv["conversation_id"],
                        source_message_idx=item["msg"], sensitivity=sens, consent=sens != "none",
                        always_on=item["standing"] and sens == "none", valid_until=_until(item["until"], day, conv["messages"][item["msg"]]["content"])
                        if DATED_RE.search(text) else None,
                        supersedes_id=old.id if old else None)
    except Suppressed:
        return Decision("drop", None, text, "suppressed")
    except sqlite3.IntegrityError as e:   # the schema's CHECKs are the last line of defence
        return Decision("drop", None, text, f"db_check:{e}")
    return Decision("supersede" if old else "add", mid, text, reason)


def _until(s: str, day: str, source: str) -> str | None:
    """Expiry date, or None. A past date with no year in the user's words is read as next year's ("in March" said
    in May: the model got the year wrong); with a year given, a past date stays past and the fact is stale."""
    try:
        d = date.fromisoformat(s[:10])
    except ValueError:
        return None
    if d.isoformat() < day and not re.search(r"\b(19|20)\d\d\b", source):
        nxt = d.replace(year=d.year + 1, day=min(d.day, 28) if d.month == 2 else d.day).isoformat()
        return nxt if nxt >= day else d.isoformat()
    return d.isoformat()

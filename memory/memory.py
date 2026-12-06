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
from collections.abc import Set as AbstractSet
from typing import Any

from memory import extract, llm, verify
from memory.policy import (CONFIRM_RE, DATED_RE, DENY_RE, ELLIPSIS_RE, GENERIC, TOPIC_RE, Request, admit, intent,
                           mentions_minor, parse_request, sensitivity)
from memory.store import Memory, Store, Suppressed, embed, format_context, stem, stems

OLD_RE = re.compile(r"\b(previous|old|former|ex|past|earlier|before)\b", re.I)
ALL_RE = re.compile(r"^(?:all|everything|anything)\b", re.I)   # "forget all the band stuff": the user's own scope
ASK_SIMILARITY = 0.40        # a memory sharing no word with the request but this close in meaning is asked about
ASK_SIMILARITY_EMB = 0.45    # the same on the retrieval-embedding scale (round 8; dev oracle: 0.40-0.55 change little)
REPLACE_SIMILARITY = 0.50    # the model's "replaces" is trusted only for the same fact: a shared word or this close
DUPLICATE_SIMILARITY = 0.90  # a new fact this close to a stored one is the same fact reworded
MAX_ASK = 3                  # a yes/no question lists at most this many memories
_GENERIC = {stem(w) for w in GENERIC}


# ---------------- deletion ----------------
def _want(text: str) -> frozenset[str]:
    return stems(text) - _GENERIC


def _same(x: str, y: str) -> bool:
    """Same stem, or a 4+ letter stem starting a longer one ("diet" ~ "dietary"), or a 5+ letter stem inside one
    ("thyroid" ~ "hypothyroidism")."""
    short, long_ = sorted((x, y), key=len)
    return x == y or (len(short) >= 4 and long_.startswith(short)) or (len(short) >= 5 and short in long_)


def _shared(a: AbstractSet[str], b: AbstractSet[str]) -> int:
    return sum(1 for x in a if any(_same(x, y) for y in b))


def _score(m: Memory, req: str, want: AbstractSet[str]) -> tuple[float, float]:
    """(request words the memory has, share of the memory's words that are those). A word only in the topic
    label counts half. "forget where I live" names "Lives in Leeds" (1 of 2 words) more clearly than
    "Parents live in York" (1 of 3)."""
    in_text = _shared(want, stems(m.text))
    n = in_text + 0.5 * (_shared(want, stems(m.text + " " + m.topic)) - in_text) + \
        0.5 * (m.sensitivity in TOPIC_RE and bool(TOPIC_RE[m.sensitivity].search(req)))   # topic word: half weight
    return n, n / max(len(stems(m.text)), 1)


def _names(text: str) -> set[str]:
    """Capitalised words: people, places, products. A first word ending in s is a verb ("Lives in Leeds"), so a name
    ending in s at the start ("James plays ...") is missed; fine while user memories start with a verb."""
    ws = re.findall(r"\b[A-Z][\w'-]+", text)
    if ws and text.startswith(ws[0]) and ws[0].endswith("s"):
        ws = ws[1:]
    return {stem(w.lower()) for w in ws}


def _mentions(message: str, m: Memory) -> bool:
    """The message states this memory: two of its content words, all of a shorter one, or a name in it."""
    have = _want(m.text)
    said = _want(message)
    n = _shared(have, said)
    return n >= 2 or (n >= 1 and n == len(have)) or bool(_names(m.text) & said)


def _covers(m: Memory, req: str, want: AbstractSet[str], topic: bool = True) -> bool:
    """Every content word of the request is in the memory, or its topic label (a category word counts for its
    category)."""
    if m.sensitivity in TOPIC_RE:
        want = want - {stem(w.lower()) for w in TOPIC_RE[m.sensitivity].findall(req)}
    return _shared(want, stems(m.text + " " + m.topic * topic)) == len(want)


def _chains(ms: list[Memory], every: list[Memory]) -> set[int]:
    """The supersession chains (by their oldest id) these memories belong to."""
    parent = {m.id: m.supersedes_id for m in every}
    def root(i: int) -> int:
        while (p := parent.get(i)) is not None:
            i = p
        return i
    return {root(m.id) for m in ms}


@dataclass
class Deletion:
    outcome: str = ""              # deleted | everything | nothing_matched | too_broad | maybe | that
    deleted_ids: list[int] = field(default_factory=list)
    ask: list[Memory] = field(default_factory=list)       # listed in the reply, deleted only on yes


def forget(store: Store, conversation_id: str, messages: list[dict[str, str]], req: Request, now: str) -> Deletion:
    """Execute the deletion request in messages[-1]. Deterministic and idempotent.

    everything: every memory and every conversation already learned from, and earlier messages of this chat.
    topic:      the one memory the request names most clearly, and covering every word of it, is deleted now;
                "all the band stuff" deletes every memory naming the band. Other memories sharing a word are listed
                for a yes; so are two equally clear matches, a partial match ("where my parents live" against
                "Lives in Leeds"), or, when no memory shares a word, the ones closest in meaning. Earlier messages of this chat on the topic are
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
        said = messages[-1]["content"] + " " + (earlier[-1][1] if earlier else "")   # "X is over, forget everything about it"
        if earlier:
            block = [earlier[-1][0]]
        d.ask = [m for m in mems if _mentions(said, m)][:MAX_ASK]
        if len(messages) > 2 and messages[-2]["role"] == "assistant":   # "Since you live in Pune..." -> that
            used = store.retrieve(messages[-3]["content"], now)
            d.ask += [m for m in used if _mentions(messages[-2]["content"], m) and m not in d.ask]
    else:
        want = _want(req.obj)
        mems = store.list(include_superseded=True)
        scored = [(s, m) for m in mems if (s := _score(m, req.obj, want))[0] > 0]
        best = [m for s, m in scored if s == max(s for s, _ in scored)]
        block = [i for i, c in earlier if _shared(_want(c), want)]
        named = [m for _, m in scored if _covers(m, req.obj, want, topic=False)]   # every request word in the text
        old = [m for _, m in scored if m.status == "superseded" and _covers(m, req.obj, want)]
        if OLD_RE.search(req.obj) and old:
            named = old                        # "my previous job": the replaced value, not the current one
        elif OLD_RE.search(req.obj) or not named:
            named = best if len(best) == 1 and _covers(best[0], req.obj, want) else []   # the single clearest match
        if scored and ALL_RE.match(req.obj):
            d.outcome, d.deleted_ids = "deleted", store.delete([m.id for _, m in scored])
        elif named and (len(want) >= 2 or len(_chains(named, mems)) == 1):
            # What the user named: every memory containing every word of a specific request, or one fact and its
            # older versions ("where I live" -> the new and the old city). One common word naming unrelated
            # memories ("where I work": "Work is stressful", "Pomodoro did not work") is asked about instead.
            d.outcome, d.deleted_ids = "deleted", store.delete([m.id for m in named])
            d.ask = [m for _, m in scored if store.get(m.id) and _covers(m, req.obj, want)][:MAX_ASK]
        elif scored:
            d.outcome, d.ask = "too_broad", [m for _, m in sorted(scored, key=lambda x: x[0], reverse=True)][:MAX_ASK]
        else:   # no memory shares a word ("nie pamiętaj gdzie mieszkam", "my previous job" vs "Works at a mine"):
            ranked, space = store.similar(req.obj)   # offer the closest in meaning; only a "yes" deletes them
            floor = ASK_SIMILARITY_EMB if space == "embedding" else ASK_SIMILARITY
            d.ask = [m for m, s in ranked if s >= floor][:MAX_ASK]
            d.outcome = "maybe" if d.ask else "nothing_matched"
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
    trace: dict[str, Any] = field(default_factory=dict)   # retrieval explanation (Store.retrieve), for the CLI


ASK_INTRO = {
    "deleted": "Tell the user what was deleted. Ask whether to also forget these related memories (yes/no):",
    "too_broad": "The user's deletion request may mean several memories, so nothing was deleted yet. List these and "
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
    asked_before = pending or any(parse_request(m["content"]) for m in messages[-3:-2] if m["role"] == "user")
    if req is None and asked_before and (e := ELLIPSIS_RE.match(text)):
        req = Request("topic", e.group("obj"))     # "just the contract stuff" answers "which memory?"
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
        if d.deleted_ids:
            notes.append(f"Tell the user {len(d.deleted_ids)} saved memor{'y is' if len(d.deleted_ids) == 1 else 'ies are'} "
                         "now permanently deleted and will not be learned again.")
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
        res.retrieved = store.retrieve(text, now, trace=res.trace)
        if req and req.kind != "everything":   # what the user just asked to forget is not used to answer them
            gone = _want(req.obj) if req.kind == "topic" else set()
            res.retrieved = [m for m in res.retrieved if m.id not in res.proposed_ids and not _shared(gone, stems(m.text))]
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
    replaced_id: int | None = None   # supersede: the memory this one replaced
    private: bool = False            # any sign of money, health, religion, a child or someone else: never display


@dataclass
class IngestResult:
    conversation_id: str
    skipped: str | None = None    # processed | opted_out
    decisions: list[Decision] = field(default_factory=list)
    latency_ms: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    cached: bool = False
    stage_ms: dict[str, float] = field(default_factory=dict)   # extract, verify, admit_store (for traces)


def ingest(conn: sqlite3.Connection, conv: dict[str, Any], *, model: str | None = None) -> IngestResult:
    """Learn from one finished conversation, at most once. The model call happens outside any transaction; all
    writes, and the processed mark, commit together or not at all."""
    store, cid, msgs = Store(conn, conv["user_id"]), conv["conversation_id"], conv["messages"]
    res = IngestResult(cid)
    if store.processed(cid):
        res.skipped = "processed"
        return res
    t0 = time.perf_counter()
    items, meta = extract.propose(conv, store.list(), model or llm.DEFAULT_MODEL)
    t1 = time.perf_counter()
    if verify.VERIFY_MODEL:   # independent risk check (ADR-34); a failure leaves the conversation for a retry
        for item, v in zip(items, verify.check(conv, [i["text"] for i in items])):
            item["risk"] = v
    t2 = time.perf_counter()
    res.stage_ms = {"extract": (t1 - t0) * 1000, "verify": (t2 - t1) * 1000}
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
    store.fill_rvecs()   # retrieval vectors the embedding model could not give at write time; best effort
    res.stage_ms["admit_store"] = (time.perf_counter() - t2) * 1000
    return res


def _write(store: Store, conv: dict[str, Any], item: dict[str, Any], requests: list[tuple[int, Request]],
           day: str) -> Decision:
    text = item["text"]
    risk = item.get("risk") or {}
    private = (sensitivity(item) != "none" or bool(item.get("child")) or item.get("about") not in (None, "user") or
               any(risk.get(f) for f in verify.FLAGS) or mentions_minor(text))
    if any(item["msg"] < i and r.kind == "topic" and _shared(_want(text + " " + item["topic"]), _want(r.obj))
           for i, r in requests):
        return Decision("drop", None, text, "user_asked_to_forget", private=private)   # a later "forget my band"
    ok, reason, sens = admit(item, conv, store)
    if not ok:
        return Decision("drop", None, text, reason, private=private or reason.startswith(("sensitive", "child", "other")))
    v = embed(text)
    if any(float(w @ v) >= DUPLICATE_SIMILARITY for w in store.vectors().values()) and item["replaces"] < 0:
        return Decision("drop", None, text, "duplicate", private=private)   # the same fact reworded ("User reads on breaks only")
    old = _replaced(store, item)
    try:
        mid = store.add(text=text, topic=item["topic"], valid_from=day, source_conversation_id=conv["conversation_id"],
                        source_message_idx=item["msg"], sensitivity=sens, consent=sens != "none",
                        always_on=item["standing"] and sens == "none", valid_until=_until(item["until"], day, conv["messages"][item["msg"]]["content"])
                        if DATED_RE.search(text) else None,
                        supersedes_id=old.id if old else None, attribute=item.get("attribute", ""))
    except Suppressed:
        return Decision("drop", None, text, "suppressed", private=private)
    except sqlite3.IntegrityError as e:   # the schema's CHECKs are the last line of defence
        return Decision("drop", None, text, f"db_check:{e}", private=True)
    return Decision("supersede" if old else "add", mid, text, reason, old.id if old else None)


def _same_attribute(a: str, b: str) -> bool:
    """'home city' = 'home city'; 'city' vs 'home city' also counts (one names the other); '' never matches."""
    wa, wb = set(a.split()) - {"the", "of", "user", "user's"}, set(b.split()) - {"the", "of", "user", "user's"}
    return bool(wa and wb) and (wa <= wb or wb <= wa)


def _replaced(store: Store, item: dict[str, Any]) -> Memory | None:
    """The memory this fact replaces, or None. Code decides, on the model's proposal (ADR-36):
    - the model's "replaces" id counts only for the same attribute ("home city" -> "home city"); for memories stored
      before attributes existed, a shared content word or close meaning, as in round 7;
    - a fact the model calls an update but links to nothing replaces the one active memory with the same attribute
      (several: none, it is ambiguous). "Likes Python" never replaces "Learning Rust": different attributes."""
    attr, text = item.get("attribute", ""), item["text"]
    old = store.get(item["replaces"]) if item["replaces"] >= 0 else None
    if old and old.status == "active":
        if old.attribute and attr:
            return old if _same_attribute(old.attribute, attr) else None
        if _want(old.text) & _want(text) or float(embed(old.text) @ embed(text)) >= REPLACE_SIMILARITY:
            return old
        return None
    if item.get("change") == "update" and attr:
        same = [m for m in store.list() if _same_attribute(m.attribute, attr)]
        return same[0] if len(same) == 1 else None
    return None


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

"""Hot path for one user turn: view, opt-out, deletion, confirmation, retrieval (ADR-04, ADR-08, ADR-20, ADR-21).

`handle_user_turn` never calls a model. A clear deletion request is applied by code before it returns; an
unclear one deletes nothing and asks. Same-topic suggestions come from `suggest_related`, which the caller
runs after replying (background); they are only proposals, asked on the next turn and deleted on a yes.
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any

from memory import llm
from memory.store import STOPWORDS, Memory, RetrievalMode, Store, format_context

OPT_OUT_RE = re.compile(r"\b(don'?t|do not|please don'?t|never) (save|store|remember|keep|record) "
                        r"(anything|any of (this|it)|this|that|it)\b|\boff the record\b", re.I)
VIEW_RE = re.compile(r"\bwhat (do|did) you (remember|know|have (saved|stored))\b|\b(show|list) (me )?(my|your) memor", re.I)

# A deletion request is an instruction to the assistant: the verb opens a clause, after optional fillers and a
# polite frame. Everything else that merely contains the word is not one: "don't forget my appointment",
# "I always forget my keys", "did you forget my birthday?", "if you forget my allergy...", "how do I forget my
# ex", "my grandma forgets everything" (ADR-21). "remove the onions" is not one either: delete/remove need a
# memory-ish object (review H3).
_LEAD = r"(?:(?:ok(?:ay)?|so|and|also|oh|hey|hi|actually|now|then|but|just|please|pls|kindly|yes|yeah|no|nah|wait|frankly|honestly|" \
        r"sorry|thanks|thank you|um+|hmm+)\b[,\s]*)*"
_ASK = r"(?:(?:can|could|would|will) (?:you|u) (?:(?:please|pls|kindly|just|also) )*|(?:i(?:'d| would) like|i want|i need) (?:you|u) to |" \
       r"you (?:can|may|should|could) (?:now |just )?|go ahead and )?"
_VERB = r"(?:forget|erase|wipe|unsave|stop remembering|no need to remember|(?:delete|remove)(?= +(?:that|it|this|them|those|these|" \
        r"what i|where (?:my|i)|everything|all|my|the (?:fact|memory|memories|note|info))\b)|olvida|borra)"
REQUEST_RE = re.compile(rf"^{_LEAD}{_ASK}(?:please )?{_VERB}\b[\s,:]*(.*)$", re.I | re.S)
# The object ends where a new clause starts: "forget my job search, I'm staying at my company".
_OBJ_END = re.compile(r"[,;]\s*(?:i|i'm|i'd|i've|i'll|we|let's|lets|can you|could you|also|but|so|thanks|it's|"
                      r"that's|because|since|anyway)\b.*$|\s+(?:pls|plz|please)\b.*$", re.I | re.S)  # "forget X pls, ..."
EVERYTHING_RE = re.compile(r"^(?:about )?(?:everything|all (?:my |your |of my |of your )?(?:data|memories)|"
                           r"all (?:that )?you know)(?: (?:about me|you know(?: about me)?|you have(?: (?:on|about) me)?|"
                           r"you remember(?: about me)?|you(?:'ve| have) (?:saved|stored)(?: about me)?))?(?: please)?\W*$", re.I)
# "forget that" / "forget it" / "all of it": points back, so it is never "everything" (ADR-21). "forget that I live
# in Leeds" names a topic instead.
THAT_RE = re.compile(r"^(?:it all|all of (?:it|that|this|them|those)|that|it|this|them|those|these|both|"
                     r"what i (?:just )?(?:said|told you|wrote|mentioned))\b"
                     r"(?!\s+(?:i|i'm|i've|my|me|we|the|a|an|about|you|he|she|they|our|is|was)\b)", re.I)

# Answer to a proposal ("also forget these?"). Anything else cancels it.
CONFIRM_RE = re.compile(r"^\W*(yes|yeah|yep|yup|sure|ok(ay)?|please do|do it|go ahead|confirm\w*|"
                        r"(delete|forget|remove) (them|those|these|both|all( of them)?|it))\b", re.I)
DENY_RE = re.compile(r"^\W*(no|nope|nah|don'?t|keep (them|those|it))\b", re.I)

# Words that never name a topic. Review M1: "I'd prefer..." overlapped every "Prefers ..." memory.
GENERIC = set("""prefer prefers preferred like likes liked want wants wanted love loves need needs user uses use
used thing things stuff told said remember forget delete remove please also really always never anymore info
information details data memory memories saved stored know now anything everything bits part parts""".split())
# A topic word in the request covers memories of that sensitivity ("forget my health stuff" -> diabetes; s15).
TOPIC_RE = {"health": re.compile(r"\b(health\w*|medical|medic\w*|condition|illness)\b", re.I),
            "religion": re.compile(r"\b(relig\w*|faith|spiritual)\b", re.I)}
MAX_DIRECT = 1   # ADR-24: one best match is deleted at once; two or more are listed and deleted on yes (was 3, ADR-21)


@dataclass(frozen=True)
class Request:
    kind: str      # "everything" | "that" | "topic"
    obj: str       # the words after the verb, up to the end of the clause


def parse_request(text: str) -> Request | None:
    """The deletion request in a user message, or None. Deterministic; no model."""
    for clause in re.split(r"(?<=[.!?\n])\s+|\s+[—–]\s+|\s+-\s+|\s*[\U0001F300-\U0001FAFF\u2600-\u27BF][^\sA-Za-z]*\s*",
                           text.strip()):
        # A request can also open after a comma: "I stopped running, so please forget the running".
        starts = [0] + [c.end() for c in re.finditer(r",\s*", clause)]
        m = next(filter(None, (REQUEST_RE.match(clause[i:].strip()) for i in starts)), None)
        if not m:
            continue
        obj = _OBJ_END.sub("", m.group(1)).strip(" .!?")
        if EVERYTHING_RE.match(obj):
            return Request("everything", obj)
        if THAT_RE.match(obj) or not obj:
            return Request("that", obj)
        return Request("topic", obj)
    return None


def detect_intent(text: str) -> str | None:
    if VIEW_RE.search(text):
        return "view"
    if OPT_OUT_RE.search(text):
        return "opt_out"
    if parse_request(text):
        return "forget"
    return None


def _stems(t: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[a-z0-9]+", t.lower()) if len(w) > 2 and w not in STOPWORDS and w not in GENERIC}


def _overlap(m: Memory | None, evidence: str) -> bool:
    """G2: a memory is named by the evidence if they share a content-word stem, or by a category word."""
    if m is None:
        return False
    if m.sensitivity in TOPIC_RE and TOPIC_RE[m.sensitivity].search(evidence):
        return True
    return bool(_stems(m.text + " " + m.tags) & _stems(evidence))


def _best_matches(mems: list[Memory], request: str) -> list[Memory]:
    """The memories sharing the most of the request's words: "forget where my parents live" names "Parents
    live in York" (2 words) most clearly, not "Lives in Leeds" (1 word), which is only offered (ADR-24)."""
    want = _stems(request)
    scored = [(len(_stems(m.text + " " + m.tags) & want) + 0.5 * (m.sensitivity in TOPIC_RE and
               bool(TOPIC_RE[m.sensitivity].search(request))), m) for m in mems]
    best = max((sc for sc, _ in scored), default=0)
    return [m for sc, m in scored if sc == best]


@dataclass
class Deletion:
    outcome: str = ""            # deleted | everything | nothing_matched | too_broad | that
    deleted_ids: list[int] = field(default_factory=list)
    suppressed_idxs: list[int] = field(default_factory=list)
    gone: list[Memory] = field(default_factory=list)       # what was deleted (text kept in memory only)
    ask: list[Memory] = field(default_factory=list)        # candidates the user must confirm


def apply(store: Store, conversation_id: str, messages: list[dict[str, str]], req: Request | None = None,
          used: list[Memory] | None = None) -> Deletion:
    """Execute the deletion request in messages[-1]. Code only: same input, same result; idempotent.

    - everything: every memory, every conversation already learned from, and earlier messages of this chat.
    - topic: memories sharing a content word with the request are deleted, if 1..MAX_DIRECT match; earlier
      messages of this chat on the topic are never learned from. 0 matches or too many: nothing deleted, ask.
    - that ("forget that"): the user's previous message is never learned from; saved memories that match it,
      and memories `used` for the previous reply that the reply mentions ("Since you live in Pune…"), are only
      listed for confirmation (the request does not name them).
    The request message itself is never a memory source.
    """
    req = req or parse_request(messages[-1]["content"])
    earlier = [(i, m["content"]) for i, m in enumerate(messages[:-1]) if m["role"] == "user"]
    d = Deletion()
    if req is None:
        return d
    if req.kind == "everything":
        d.outcome, d.deleted_ids = "everything", store.delete_all()
        d.suppressed_idxs = [i for i, _ in earlier]     # A1: not just past conversations, this one too
    elif req.kind == "that":
        d.outcome = "that"
        if earlier:
            d.suppressed_idxs = [earlier[-1][0]]
            d.ask = [m for m in store.list() if _overlap(m, earlier[-1][1])]
        reply = messages[-2]["content"] if len(messages) > 1 and messages[-2]["role"] == "assistant" else ""
        d.ask += [m for m in used or [] if _overlap(m, reply) and m not in d.ask]
    else:
        # ponytail: linear scan, 18 ms p95 at 3,000 memories (eval/latency.py); FTS prefilter if stores grow 10x
        hits = [m for m in store.list() if _overlap(m, req.obj)]
        best = _best_matches(hits, req.obj)
        d.suppressed_idxs = [i for i, c in earlier if _stems(c) & _stems(req.obj)]
        if not hits:
            d.outcome = "nothing_matched"
        elif len(best) > MAX_DIRECT:
            d.outcome, d.ask = "too_broad", hits
        else:   # the clearest match goes now; weaker matches ("Has a gig" after "forget my band") need a yes
            d.outcome, d.gone, d.ask = "deleted", best, [m for m in hits if m not in best]
            d.deleted_ids = store.delete([m.id for m in best])
    for i in d.suppressed_idxs:
        store.suppress(conversation_id, i)
    store.suppress(conversation_id, len(messages) - 1)
    return d


# Per-memory yes/no: qwen3:4b returned an empty list for "which ids are related" but judges items one by one
# (eval/deletion_eval.py, dev split; research/DELETION_RESOLUTION.md).
RELATED_SYSTEM = """The user asked to forget something and the memories under Deleted are gone. For EACH remaining memory decide: is it part of the same topic, so the user would expect it forgotten too? Same topic: an event, plan, milestone, tool or appointment of the deleted thing (a band's gig, a job's review, a project's launch, a trip's flight). Not same topic: another thing of the same kind (another city, another hobby), general preferences, facts that only share a word.
Return JSON only."""

RELATED_SCHEMA: dict[str, Any] = {
    "type": "object", "required": ["memories"],
    "properties": {"memories": {"type": "array", "items": {
        "type": "object", "required": ["id", "same_topic"],
        "properties": {"id": {"type": "integer"}, "same_topic": {"type": "boolean"}}}}}}
RELATED_TIMEOUT_S = 30


def related_candidates(store: Store, request: str, deleted: list[Memory], model: str) -> list[int]:
    """Same-topic memories to PROPOSE (never delete). Restrict-only guards in code."""
    remaining = {m.id: m for m in store.list()}
    if not deleted or not remaining:
        return []
    prompt = ("Request: " + request + "\nDeleted:\n" + "\n".join(f"  {m.text}" for m in deleted) +
              "\nRemaining:\n" + "\n".join(f"  id={m.id}: {m.text}" for m in remaining.values()))
    parsed, _ = llm.llm_json(RELATED_SYSTEM, prompt, RELATED_SCHEMA, model, timeout=RELATED_TIMEOUT_S)
    items = parsed.get("memories")
    same = [x.get("id") for x in items if isinstance(x, dict) and x.get("same_topic") is True] \
        if isinstance(items, list) else []
    ids = [i for i in dict.fromkeys(same) if i in remaining]   # only this user's live ids
    # A category request ("forget my health information") proposes only that category, never fitness facts.
    cats = [c for c, rx in TOPIC_RE.items() if rx.search(request)]
    return [i for i in ids if remaining[i].sensitivity in cats] if cats else ids


def suggest_related(conn: sqlite3.Connection, user_id: str, conversation_id: str, request: str,
                    deleted: list[Memory], model: str | None = None) -> list[int]:
    """Off the reply path, after a deletion: store same-topic proposals for the next turn of this chat.
    It can only add a proposal; it cannot delete, undo a deletion, or replace a question already pending.
    A model failure means no suggestion."""
    try:
        ids = related_candidates(Store(conn, user_id), request, deleted, model or llm.DEFAULT_MODEL)
    except llm.LLMError:
        return []
    return ids if Store(conn, user_id).propose_deletion(ids, conversation_id, asked=False, replace=False) else []


@dataclass
class TurnResult:
    deleted_ids: list[int] = field(default_factory=list)
    suppressed_idxs: list[int] = field(default_factory=list)
    proposed_ids: list[int] = field(default_factory=list)   # asked in this turn's reply
    deleted: list[Memory] = field(default_factory=list)     # pass to suggest_related after replying
    outcome: str = ""
    opted_out: bool = False
    retrieved: list[Memory] = field(default_factory=list)
    context: str = ""
    memory_ms: float = 0.0   # everything this function does, synchronously, on the reply path


def _ask(context: str, intro: str, mems: list[Memory]) -> str:
    return (context + "\n" if context else "") + intro + "\n" + "\n".join(f"- [m{m.id}] {m.text}" for m in mems)


def handle_user_turn(conn: sqlite3.Connection, user_id: str, conversation_id: str, messages: list[dict[str, str]],
                     *, now: str, mode: RetrievalMode = "two_tier", **_: Any) -> TurnResult:
    """`messages` = this conversation so far; the last one is the new user message. No model call."""
    t0 = time.perf_counter()
    store = Store(conn, user_id)
    text = messages[-1]["content"]
    res = TurnResult()
    pending, asked = store.pending_for(conversation_id)
    note = ""
    if pending and asked:   # the reply before this message asked about these; this message answers
        store.clear_pending()
        if CONFIRM_RE.search(text):
            res.deleted_ids = store.delete(pending)
            note = f"Tell the user these memories are now deleted: {', '.join(f'm{i}' for i in res.deleted_ids)}."
        elif DENY_RE.search(text):
            note = "Tell the user those memories were kept."
        follow = parse_request(text)   # "no, forget my podcast instead": the answer and a new, named request
        if note and (follow is None or follow.kind == "that"):
            res.context, res.memory_ms = note, (time.perf_counter() - t0) * 1000
            return res
        pending = []   # anything else cancels the question
    intent = detect_intent(text)
    if intent == "opt_out":
        store.suppress(conversation_id)
        res.opted_out = True
    req = parse_request(text) if intent != "view" else None
    ask_intro = ""
    if req:
        # "forget that" right after a reply may mean a memory that reply used: retrieval is deterministic,
        # so the previous turn's memories are recomputed rather than stored.
        used = store.retrieve(messages[-3]["content"], now, mode) if req.kind == "that" and len(messages) > 2 else []
        d = apply(store, conversation_id, messages, req, used)
        res.deleted_ids += d.deleted_ids
        res.suppressed_idxs, res.deleted, res.outcome = d.suppressed_idxs, d.gone, d.outcome
        if d.ask:
            store.propose_deletion([m.id for m in d.ask], conversation_id, asked=True)
            res.proposed_ids = [m.id for m in d.ask]
            ask_intro = {"too_broad": "The user's deletion request matches several memories, so nothing was deleted. "
                                      "List these and ask whether to delete all of them (yes/no):",
                         "deleted": "Tell the user what was deleted. Ask whether to also forget these related "
                                    "memories (yes/no):",
                         "that": "The user's last message will not be saved. Ask whether these saved memories, "
                                 "which that message or your last reply mentioned, should be deleted too (yes/no):"}[d.outcome]
            pending = []
    elif pending:   # a suggestion arrived after the last reply: ask now, the next message answers
        store.mark_asked()
        res.proposed_ids = pending
        ask_intro = "Earlier the user asked to forget something. Ask whether to also forget these related memories (yes/no):"
    if intent == "view":   # R3: "what do you remember about me?" -> show everything, with ids
        res.retrieved = store.list()
        res.context = "The user asked what you remember. List these memories with their ids and say they can delete any:\n" + \
            "\n".join(f"- [m{m.id}] {m.text}" for m in res.retrieved) if res.retrieved else \
            "The user asked what you remember. Nothing is stored about them."
    else:
        res.retrieved = store.retrieve(text, now, mode)
        res.context = format_context(res.retrieved)
        if res.outcome == "nothing_matched":
            res.context = (res.context + "\n" if res.context else "") + (
                "The user asked to forget something, but no saved memory matches it, so nothing was deleted. "
                "Ask which memory they mean (they can ask what you remember).")
    if res.proposed_ids:
        res.context = _ask(res.context, ask_intro, [m for m in store.list() if m.id in res.proposed_ids])
    if note:
        res.context = note + ("\n" + res.context if res.context else "")
    res.memory_ms = (time.perf_counter() - t0) * 1000
    return res

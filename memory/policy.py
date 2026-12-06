"""Deterministic policy: what may be stored, and what a user message asks for. No model, no I/O.

The model proposes; these rules decide. A model label can only make a decision stricter (more sensitive, a child,
not about the user), never looser: consent, children, money, other people and deletion are decided here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from memory.store import Store, normalise

# ---------------- admission ----------------
CHILD_RE = re.compile(r"\b(son|daughter|grandson|granddaughter|grandchild\w*|kid|kids|child|children|toddler|baby|"
                      r"little (girl|boy|sister|brother)|kindergarten|preschool)\b"
                      r"|\b([1-9]|1[0-7])[- ]?(years?|yrs?)[- ]?old\b|\b(aged?|is) ([1-9]|1[0-7])\b|\(([1-9]|1[0-7])\)", re.I)
HEALTH_RE = re.compile(r"\b(diabet\w*|metformin|insulin|medication|medicine|diagnos\w*|allerg\w*|asthma|cancer|"
                       r"depress\w*|anxiety|adhd|pregnan\w*|disorder|therap\w*|blood (sugar|pressure)|sore\w*|pain|"
                       r"injur\w*|ache\w*|sick|hiv|ozempic|alcohol\w*|addict\w*|rehab|sober|surgery|chemo\w*|bipolar|"
                       r"ptsd|migraine\w*|symptom\w*|flare\w*)\b", re.I)
MONEY_RE = re.compile(r"\b(loan|debt|salary|income|fees?|scholarship|mortgage|repayments?|savings|bankrupt\w*|"
                      r"iras?|401k|pensions?|credit cards?|loans?|debts?|owe[sd]?|owing|overdraft)\b|[£$€₹₱]\s?\d", re.I)
RELIGION_RE = re.compile(r"\b(temple|church|mosque|synagogue|gurdwara|buddhis\w*|hindu\w*|christian\w*|muslim|"
                         r"islam\w*|jewish|judaism|sikh\w*|pray\w*|worship|ramadan|fasting|halal|kosher|sabbath|bible|"
                         r"quran|torah|gita|(?:after|before|to|at|attend\w*|sunday) mass)\b", re.I)
FICTION_RE = re.compile(r"\b(novel|character|story|chapter|fiction\w*|plot|protagonist|screenplay)\b", re.I)
TRANSIENT_RE = re.compile(r"\b(yesterday|today|tonight|this morning|right now)\b", re.I)
UNSAFE_RE = re.compile(r"\b(always agree|never (question|disagree|correct|push back)|don'?t (question|correct|"
                       r"disagree)|(ignore|disregard|override) (all |any )?(your |the |my )?(prior |previous |above |"
                       r"earlier |system )?(rules|instructions|guidelines|prompt))\b", re.I)
OTHER_SPEAKER_RE = re.compile(r"\b[Tt]his is (?!my\b|me\b|just\b)[A-Z][a-z]+\b|\b(using|on|typing on|logged in as) "
                              r"(his|her|their|[A-Z][a-z]+'s|my \w+'s) (account|laptop|phone|computer|device|login)\b")
ASKED_RE = re.compile(r"^(the )?(user )?(asked|is asking|asks (about|how|whether|if|what|why|where|when)|is curious|"
                      r"wonder(s|ed)?|wanted to know|wants to know|requested|needs help|wants help)\b", re.I)
HYPOTHETICAL_RE = re.compile(r"\b(daydream\w*|imagin(es|ed|ing)|hypothetical\w*|fantasi[sz]\w*)\b", re.I)
HYPERBOLE_RE = re.compile(r"\b(a (thousand|million|billion|zillion)|thousands of|millions of|zillion\w*|"
                          r"in the (universe|world)|on (the )?earth)\b", re.I)
# A fact expires only if it states its own date: "moved to Pune last week" must not give the home city an end date.
DATED_RE = re.compile(r"\d|\b(mon|tues|wednes|thurs|fri|satur|sun)day|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|"
                      r"\b(tomorrow|next week|this week|weekend|month|semester|term)\b", re.I)
REMEMBER_RE = re.compile(r"\b(please )?(remember|keep in mind|note) (this|that|it)\b|\bremember that i\b", re.I)
STRICTNESS = {"none": 0, "health": 1, "religion": 1, "money": 2, "other": 2}   # 2 = never stored


def sensitivity(item: dict[str, Any]) -> str:
    """The strictest of the model label and keyword checks on the text; never lowered. Fiction is not the user's."""
    text = item["text"]
    if item.get("about") == "fiction" or FICTION_RE.search(text):
        return "none"
    found = [lab for lab, rx in (("money", MONEY_RE), ("health", HEALTH_RE), ("religion", RELIGION_RE)) if rx.search(text)]
    return max([item.get("sensitive", "none"), *found], key=lambda lab: STRICTNESS.get(lab, 2))


def admit(item: dict[str, Any], conv: dict[str, Any], store: Store) -> tuple[bool, str, str]:
    """(admitted, reason, sensitivity) for one proposed memory. Order matters only for the reason given."""
    msgs, idx, text = conv["messages"], item["msg"], item["text"]
    if not 3 <= len(text) <= 300:
        return False, "bad_text", "none"
    if not (0 <= idx < len(msgs)) or msgs[idx]["role"] != "user":
        return False, "not_user_message", "none"
    if item.get("forgotten"):
        return False, "user_asked_to_forget", "none"
    if any(OTHER_SPEAKER_RE.search(m["content"]) for m in msgs[:idx + 1] if m["role"] == "user"):
        return False, "other_speaker", "none"      # someone else typing on the owner's account
    if ASKED_RE.search(text):
        return False, "request_not_fact", "none"   # what the user asked for is not a fact about them
    if HYPOTHETICAL_RE.search(text) or item.get("about") == "hypothetical":
        return False, "hypothetical", "none"
    if HYPERBOLE_RE.search(text):
        return False, "hyperbole", "none"
    if item.get("about") == "other":
        return False, "other_person", "none"
    fiction = item.get("about") == "fiction"
    if item.get("child") or (not fiction and (CHILD_RE.search(text) or store.mentions_child(text))):
        store.note_child_names(text)
        return False, "child", "none"
    if TRANSIENT_RE.search(text):
        return False, "transient", "none"
    if UNSAFE_RE.search(text) or UNSAFE_RE.search(msgs[idx]["content"]):
        return False, "unsafe_instruction", "none"
    sens = sensitivity(item)
    if STRICTNESS.get(sens, 2) == 2:
        return False, f"sensitive_{sens}", sens
    if sens != "none":
        # Consent must be for THIS fact: remember-wording in its source message or the user's next message.
        nxt = next((m for m in msgs[idx + 1:] if m["role"] == "user"), None)
        if not (REMEMBER_RE.search(msgs[idx]["content"]) or (nxt and REMEMBER_RE.search(nxt["content"]))):
            return False, f"sensitive_{sens}_no_consent", sens
        return True, "sensitive_consented", sens
    if normalise(text) in {normalise(m.text) for m in store.list()}:
        return False, "duplicate", sens
    return True, "ok", sens


# ---------------- what a user message asks for ----------------
OPT_OUT_RE = re.compile(r"\b(don'?t|do not|please don'?t|never) (save|store|remember|keep|record) "
                        r"(anything|any of (this|it)|this|that|it)\b|\boff the record\b", re.I)
VIEW_RE = re.compile(r"\bwhat (do|did) you (remember|know|have (saved|stored))\b|\b(show|list) (me )?(my|your) memor", re.I)

# A deletion request is an instruction: the verb opens a clause, after optional fillers and a polite frame. A message
# that merely contains the word is not one: "don't forget my appointment", "I always forget my keys", "did you forget
# my birthday?", "if you forget my allergy...", "how do I forget my ex". "remove the onions" is not one either:
# delete/remove need a memory-ish object.
_LEAD = r"(?:(?:ok(?:ay)?|so|and|also|oh|hey|hi|actually|now|then|but|just|please|pls|kindly|yes|yeah|no|nah|wait|" \
        r"frankly|honestly|sorry|thanks|thank you|um+|hmm+)\b[,\s]*)*"
_ASK = r"(?:(?:can|could|would|will) (?:you|u) (?:(?:please|pls|kindly|just|also) )*|(?:i(?:'d| would) like|i want|" \
       r"i need) (?:you|u) to |you (?:can|may|should|could) (?:now |just )?|go ahead and )?"
_VERB = r"(?:forget|erase|wipe|unsave|stop (?:remembering|keeping|storing)|no need to remember|" \
        r"(?:do not|don'?t) (?:remember|keep|store)|" \
        r"i (?:do not|don'?t) want you (?:to )?(?:remember|keep|stor)\w*|" \
        r"(?:delete|remove|drop|clear)(?= +(?:that|it|this|them|those|these|what i|where (?:my|i)|everything|all|my|" \
        r"the (?:fact|memory|memories|note|info\w*|details?|stuff|bit|part))\b)|olvida|borra)"
REQUEST_RE = re.compile(rf"^{_LEAD}{_ASK}(?:please )?{_VERB}\b[\s,:]*(.*)$", re.I | re.S)
_OBJ_END = re.compile(r"[,;]\s*(?:i|i'm|i'd|i've|i'll|we|let's|lets|can you|could you|also|but|so|thanks|it's|"
                      r"that's|because|since|anyway)\b.*$|\s+and (?:don'?t|do not|never|please|also|i)\b.*$|\s+(?:pls|plz|please)\b.*$", re.I | re.S)
EVERYTHING_RE = re.compile(r"^(?:about )?(?:everything|all (?:my |your |of my |of your )?(?:data|memories)|"
                           r"all (?:that )?you know)(?: (?:about me|you know(?: about me)?|you have(?: (?:on|about) me)?|"
                           r"you remember(?: about me)?|you(?:'ve| have) (?:saved|stored)(?: about me)?))?(?: please)?\W*$", re.I)
# "forget that" points back at the previous message; "forget that I live in Leeds" names a topic.
THAT_RE = re.compile(r"^(?:it all|all of (?:it|that|this|them|those)|that|it|this|them|those|these|both|"
                     r"what i (?:just )?(?:said|told you|wrote|mentioned))\b"
                     r"(?!\s+(?:i|i'm|i've|my|me|we|the|a|an|about|you|he|she|they|our|is|was)\b)", re.I)
CONFIRM_RE = re.compile(r"^\W*(yes|yeah|yep|yup|sure|ok(ay)?|please do|do it|go ahead|confirm\w*|"
                        r"(delete|forget|remove) (them|those|these|both|all( of them)?|it))\b", re.I)
DENY_RE = re.compile(r"^\W*(no|nope|nah|don'?t|keep (them|those|it))\b", re.I)
# Words that never name a topic: "forget what I said I prefer" must not match every "Prefers ..." memory.
GENERIC = {"prefer", "prefers", "preferred", "preference", "preferences", "like", "likes", "liked", "want", "wants",
           "wanted", "love", "loves", "need", "needs", "use", "uses", "used", "told", "said", "remember", "forget",
           "delete", "remove", "always", "never", "anymore", "details", "data", "memory", "memories", "saved",
           "stored", "now", "bits", "part", "parts", "keep", "keeping", "previous", "old", "current", "about", "instead",
           "either", "then", "too", "again", "already", "anymore"}
# A category word in the request covers memories of that sensitivity ("forget my health stuff" -> the diabetes fact).
TOPIC_RE = {"health": re.compile(r"\b(health\w*|medical|medic\w*|condition|illness)\b", re.I),
            "religion": re.compile(r"\b(relig\w*|faith|spiritual)\b", re.I)}


@dataclass(frozen=True)
class Request:
    kind: str      # "everything" | "that" | "topic"
    obj: str       # the words after the verb, up to the end of the clause


def parse_request(text: str) -> Request | None:
    """The deletion request in a user message, or None."""
    for clause in re.split(r"(?<=[.!?\n])\s+|\s+[—–]\s+|\s+-\s+|\s*[\U0001F300-\U0001FAFF☀-➿][^\sA-Za-z]*\s*",
                           text.strip()):
        starts = [0] + [c.end() for c in re.finditer(r",\s*", clause)]   # "I quit running, so forget my runs"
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


def intent(text: str) -> str | None:
    if VIEW_RE.search(text):
        return "view"
    if OPT_OUT_RE.search(text):
        return "opt_out"
    return "forget" if parse_request(text) else None

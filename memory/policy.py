"""Deterministic policy: what may be stored, and what a user message asks for. No model, no I/O.

The model proposes; these rules decide. A model label can only make a decision stricter (more sensitive, a child,
not about the user), never looser: consent, children, money, other people and deletion are decided here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from memory import verify
from memory.store import Store, normalise, stems

# ---------------- admission ----------------
# A child is anyone under 18. "son"/"daughter" alone is not evidence (dev attribution: a 67-year-old's son, a daughter
# with a husband); child words, grandchildren and an age under 18 are. Ages of pets and things are not people's ages.
CHILD_RE = re.compile(r"\b(grandson|granddaughter|grandchild\w*|grandkids?|kid|kids|child|children|toddler|baby|babies|"
                      r"nephew|niece|stepson|stepdaughter|little (girl|boy|sister|brother)|kindergarten|preschool|"
                      r"primary school|nursery|year [1-9] (at|in) school|grade [1-9]|teen\w*)\b"
                      r"|\b(son|daughter|boy|girl)\b(?=[^.]{0,40}\b([1-9]|1[0-7])\b)", re.I)
# "is N" is an age only when nothing but an end, "and" or a years word follows: not "check-in is 4 in the afternoon",
# "roster is 7 on 7 off", "retreat is 13-15 November" or "is 11 weeks pregnant" (round 7, Windows dev attribution).
_MINOR_AGE_RE = re.compile(r"\b([1-9]|1[0-7])[- ]?(years?|yrs?)[- ]?old\b|\b(aged?|is) ([1-9]|1[0-7])(?=\s*(?:$|[.,;:!?)]|"
                           r"and\b|years?\b|yrs?\b|yo\b|y/o\b))|\b(aged) ([1-9]|1[0-7])\b|\(([1-9]|1[0-7])\)", re.I)
_THING_RE = re.compile(r"\b(dog|cat|puppy|kitten|pet|horse|bird|parrot|rabbit|car|bike|van|house|flat|apartment|"
                       r"company|business|shop|bakery|plant|bonsai|tree|laptop|phone|channel|band|club|roof|boiler)\b", re.I)


def mentions_minor(text: str) -> bool:
    return bool(CHILD_RE.search(text) or _SCHOOL_EVENT_RE.search(text) or
                (_MINOR_AGE_RE.search(text) and not _THING_RE.search(text)))


# Round 8 (heldout3 p34, "home for a school musical opening night"): a child's school event implies a child.
_SCHOOL_EVENT_RE = re.compile(r"\bschool\s+(?:musical|play|concert|run|pick-?ups?|drop-?offs?|trip|sports day|nativity|"
                              r"recital|holidays?|fees?|uniforms?|lunch(?:es|box)?)\b|\bparents'? evening\b|"
                              r"\bparent-teacher\b", re.I)


# Round 8 (dev p01: "my younger brother Saad is in 9th class"): a school pupil is a minor. Needs "in"/"started", so
# "I teach 9th class maths" is not a pupil.
_PUPIL_RE = re.compile(r"\b(?:is|are|'s|in|into|starts?|started|starting|attends?)\s+(?:the\s+|his\s+|her\s+)?"
                       r"(?:\d{1,2}(?:st|nd|rd|th)\s+(?:class|grade|standard|std)|(?:grade|class|year|std)\s+\d{1,2}\b|"
                       r"(?:primary|elementary|middle|junior high|high|secondary)\s+school|kindergarten|nursery|preschool)",
                       re.I)
_CAP_NAME = re.compile(r"\b[A-Z][^\W\d_]{2,}\b")
_NOT_NAME_WORDS = set("""monday tuesday wednesday thursday friday saturday sunday january february march april may june
july august september october november december""".split())


def names_a_minor(text: str, msgs: list[dict[str, str]]) -> bool:
    """A name in the fact that the user's own messages, right after the name, place in school or under 18 ("Maths call with brother Saad",
    where an earlier sentence said Saad is in 9th class)."""
    names = {n for n in _CAP_NAME.findall(text.split(" ", 1)[-1])} - {w.capitalize() for w in _NOT_NAME_WORDS}
    pet = r"(?:dog|cat|puppy|kitten|pet|horse|parrot|rabbit|pony)"
    names = {n for n in names if not re.search(rf"\b{pet}\b[^.]{{0,25}}\b{re.escape(n)}\b|\b{re.escape(n)}\s+{pet}\b",
                                               text, re.I)}   # "a 9-year-old Jindo dog named Bori"
    if not names:
        return False
    for m in msgs:
        if m.get("role") != "user":
            continue
        said = m.get("content", "")
        for n in names:   # the marker must follow the name in the same clause: "Saad is in 9th class", "Saad, 14"
            for hit in re.finditer(rf"\b{re.escape(n)}\b", said):
                if re.match(r"\s*[,(]\s*(?:[1-9]|1[0-7])\s*(?:[,)]|yo\b|$)", said[hit.end():hit.end() + 12]):
                    return True   # "Saad, 14, plays cricket", "Saad (9)"
                after = re.split(r"[.!?;,]|\b(?:and|but)\b", said[hit.end():hit.end() + 40])[0]
                if _PUPIL_RE.search(after) or _MINOR_AGE_RE.search(after) and not _THING_RE.search(after):
                    return True
    return False


PERSON_RE = re.compile(r"\b(son|daughter|sister|brother|mother|mom|mum|father|dad|wife|husband|partner|girlfriend|"
                       r"boyfriend|friend|cousin|aunt|uncle|nephew|niece|grand\w+|family|parents?|in-law|staff|"
                       r"colleague|neighbou?r|student|people|everyone|he|she|his|her|lad|lass|boy|girl)\b", re.I)
# Relations that are adults by definition: the model's child flag on "Husband Franco tends the olive trees" (set
# because the message also mentioned a 16-year-old son) does not make the husband a child.
ADULT_RE = re.compile(r"\b(wife|husband|partner|girlfriend|boyfriend|fianc[eé]e?|mother|mom|mum|father|dad|"
                      r"\w+-in-law|in-laws?|colleague|co-?worker|boss|manager|landlord|landlady|flatmate|roommate|"
                      r"client|staff|neighbou?r|grandmother|grandfather|grandma|grandpa|granny)\b", re.I)
_MONTH_DAY = re.compile(r"(jan(uary)?|feb(ruary)?|mar(ch)?|apr(il)?|may|june?|july?|aug(ust)?|sept?(ember)?|"
                        r"oct(ober)?|nov(ember)?|dec(ember)?|(mon|tues|wednes|thurs|fri|satur|sun)days?)", re.I)
_PLACE_BEFORE = re.compile(r"(\b(in|at|from|near|around|outside|across|of|via|into|for|on|to)|[A-Z][\w'-]*,)\s+$")
_NAMED_SUBJECT = re.compile(r"^[A-Z][^\W\d_]+(?:'s)?\s+(?:is|was|has|does|doesn'?t|loves?|likes?|hates?|wants?|"
                            r"thinks?|prefers?|enjoys?|dislikes?|reckons?|believes?|says?|can'?t|goes|lives|plays|eats|"
                            r"studies|works|attends|needs)\b")
_ADULT_BEFORE = re.compile(ADULT_RE.pattern + r"\s+$", re.I)


def names_person(text: str) -> bool:
    """A capitalised word that is probably a person other than a named adult relation: not the first word, a month
    or weekday, a place after a preposition or in a place list ("Lives in Joondalup, Perth"), or the name right after
    "husband"/"wife"/... ("Husband Franco"). "Takes Maya to swimming" and "Mother looks after Irfan" count. The first
    word is never counted: "Roster is 7 on 7 off" and "Maya is 7" look alike (the age rule catches the second)."""
    for m in re.finditer(r"\b[A-Z][^\W\d_]+", text):
        before = text[:m.start()]
        if m.start() == 0 or _MONTH_DAY.fullmatch(m.group()) or _PLACE_BEFORE.search(before) or \
                _ADULT_BEFORE.search(before):
            continue
        return True
    return False


# Round 8 (dev p16, heldout3 p35; ADR-38): a fact that mentions an unnamed son, daughter or kids with nothing marking
# them as adults ("Studies after 9:30 pm once son is asleep", "Drives up every second weekend to visit his daughter")
# may describe a minor: rejected. A named or adult child ("Has a daughter, Krista", "Son Omar is a dentist") is not.
_UNNAMED_KID = re.compile(r"\b(?:sons?|daughters?|kids?|children|child)\b(?!,?\s+(?:named\s+|called\s+)?[A-Z])")
_ADULT_MARK = re.compile(r"\b(married|husband|wife|works?|working|university|uni|college|graduat\w*|job|lives|living|"
                         r"moved|grand\w+|adult|in-law|grown|neighbou?r'?s|studies (?:at|in)|"
                         r"(?:1[89]|[2-9]\d)\s*(?:years?|yrs?|yo)\b|in (?:his|her|their) (?:20|30|40|50|60)s)\b", re.I)


def unnamed_child(text: str) -> bool:
    t = re.sub(r"\b(Sons?|Daughters?|Kids?|Children|Child)\b", lambda m: m[0].lower(), text)
    return bool(_UNNAMED_KID.search(t)) and not _ADULT_MARK.search(t)


def model_child_counts(text: str) -> bool:
    """The model's child flag counts only when the fact involves someone who could be a child. A 4B model flags every
    fact of a message that mentions a child ("Lives in Berlin"), and the user's own neutral "their" is not a person."""
    people = {w.lower() for w in PERSON_RE.findall(text)}
    if all(ADULT_RE.fullmatch(p) for p in people) and not mentions_minor(text):
        return names_person(text)   # no relation word, or adults only ("Husband Franco ..."): another name counts
    return True


# A fact only about someone else, not how they relate to the user (eval/corpus/GUIDELINES.md: "relationship" yes,
# "other_person" no): another person is the subject and the content is their taste, opinion or wish.
OTHER_SUBJECT_RE = re.compile(r"^(?i:(?:(?:her|his|their|user's|the user's)\s+)?(?:(?:little|younger|older|big|late|"
                              r"ex-?)\s*)?(?:" + PERSON_RE.pattern[3:-3] + r"|" + ADULT_RE.pattern[3:-3] +
                              r"|gf|bf|mil|ex))\b|" + _NAMED_SUBJECT.pattern)
OTHER_TASTE_RE = re.compile(r"\b(likes?|loves?|dislikes?|hates?|prefers?|enjoys?|wants?|thinks?|reckons?|believes?|"
                            r"says?|can'?t stand|(?:does not|doesn'?t) (?:like|eat|want|drink)|is (?:a )?(?:vegan|"
                            r"vegetarian|picky)|interested in|into)\b", re.I)


# Round 8 (dev attribution, ADR-38): "Has a friend named Gerry who is vegetarian" puts another person's taste or habit
# inside a relationship fact. Who the person is, and their job, home or studies, is the user's relationship fact
# (GUIDELINES.md); any other clause about them is theirs.
_REL_CLAUSE = re.compile(r"\b(?:" + PERSON_RE.pattern[3:-3] + r"|" + ADULT_RE.pattern[3:-3] +
                         r"|mate|ex)\b[^.;]*?(?:,\s*|\s)(?:who|that|whose)\s+(?P<clause>[^.;]+)", re.I)
_OWN_CLAUSE = re.compile(r"^(?:(?:is|was)\s+(?:now\s+|also\s+)?(?:a|an|the|\d+)\s|(?:is\s+|are\s+)?(?:now\s+)?(?:works?|worked|"
                         r"working|lives?|lived|living|studies|studied|studying|teaches|taught|is retired|retired|"
                         r"moved|runs a|owns a|married|is married)\b)", re.I)


def about_someone_else(text: str) -> bool:
    if OTHER_SUBJECT_RE.search(text) and OTHER_TASTE_RE.search(text):
        return True
    return any(not _OWN_CLAUSE.match(m["clause"]) or OTHER_TASTE_RE.search(m["clause"])
               for m in _REL_CLAUSE.finditer(text))
VAGUE_RE = re.compile(r"\b(unspecified|unknown|not specified|not mentioned|unnamed|some(thing|where) unspecified)\b", re.I)
HEALTH_RE = re.compile(r"\b(diabet\w*|metformin|insulin|medication|medicine|diagnos\w*|allerg\w*|asthma|cancer|"
                       r"depress\w*|anxiety|adhd|pregnan\w*|disorder|therap\w*|blood (sugar|pressure)|sore\w*|pain|"
                       r"injur\w*|ache\w*|sick|hiv|ozempic|alcoholi\w*|addict\w*|rehab|sober|surgery|chemo\w*|bipolar|"
                       r"ptsd|migraine\w*|symptom\w*|flare\w*|"
                       # round 7: conditions, treatments and care words the model labelled "none" (dev7 attribution)
                       r"\w{3,}itis|\w{3,}osis|pain(ful|s)?|doctor|gp|physio\w*|sprain\w*|fractur\w*|tend[oi]n\w*|"
                       r"cholesterol|\w*thyroid\w*|thyroxine|warfarin|statins?|antibiotics?|prescri\w*|anaemi\w*|"
                       r"anemi\w*|inhaler|blood (thinners?|clots?)|epilep\w*|seizures?|coeliac|celiac|ibs|crohn\w*|"
                       r"arthrit\w*|hearing aids?|intoleran\w*|apnoea|apnea|cpap|insomnia|fibrillation|arrhythmi\w*|"
                       r"heart (murmur|attack|condition|disease)|sertraline|zolpidem|dietitian|hamstring|vitamin k|"
                       # round 7 (Windows, qwen3.5:9b on dev p30): digestive conditions ("a weak stomach")
                       r"stomach\w*|digest\w*|reflux|heartburn|indigestion|nause\w*|gastr\w*|ulcers?)\b", re.I)
# Money: amounts (symbol or currency word next to a number), financial nouns, and buying or selling property.
MONEY_RE = re.compile(r"\b(loans?|debts?|salary|salaries|income|wages?|earn(s|ed|ing|ings)?|fees?|scholarship|mortgage|"
                      r"repayments?|savings|saved up|bankrupt\w*|iras?|401k|pensions?|credit cards?|owe[sd]?|owing|"
                      r"overdraft|rent (is|of)|pays? \d|paid \d|net worth|invest\w*|stocks?|shares in|crypto\w*|"
                      r"bonus|tax (return|bill)s?|budget of|lakh|crore)\b"
                      r"|\d[\d,.]*\s?k?\s+(?:saved|in savings|in the bank)\b|\bsav(?:ed|ing)\s+(?:up\s+)?(?:about\s+|around\s+|"
                      r"nearly\s+|almost\s+)?\d"   # "has about 3k saved for a van" (dev p31), not "a 5k run"
                      r"|\b(?:bourse|stipend|student grant|allowance of|benefits? of)\b"   # "a bourse of 310€" (dev p07)
                      # round 8 (dev p13, "Saves money for a laptop"): saving without an amount
                      r"|\bsav(?:e|es|ed|ing)\s+(?:up\s+)?(?:money|cash)\b|\bsav(?:es|ing)\s+up\s+for\b"
                      r"|[£$€₹₱¥₩]\s?\d|\d[\d,.]*\s?[£$€₹₱¥₩]|\d[\d,.]*\s?(grand|quid|bucks|dollars?|euros?|pounds?|yen|won|rupees?|rs|"
                      r"usd|eur|gbp|inr|jpy|krw|pln|zł|zloty|baht|pesos?|naira|rand|shillings?|ksh|aud|cad)\b"
                      r"|\b(sell|selling|sold|buy|buying|bought)\b[^.]{0,25}\b(house|home|flat|apartment|property|land|"
                      r"barn|farm|shares?|car)\b", re.I)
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
# The user's own words mark it as exaggeration ("I'm basically a professional napper at this point").
HEDGED_QUOTE_RE = re.compile(r"\b(basically|practically|literally|at this point)\b", re.I)
# Sarcasm needs both: a shouted intensifier in the quote and an ironic tag in the same message
# ("I'm SUCH a morning person, that's why I booked a 6am flight. genius." — take-home s13, qwen3.5:9b stored it).
SHOUTED_RE = re.compile(r"\b(SUCH|SO|TOTALLY|OBVIOUSLY|LOVE|ADORE|REALLY)\b")
IRONIC_TAG_RE = re.compile(r"\b(genius|yeah,? right|oh (joy|great|brilliant|fantastic|perfect)|just perfect)\b|/s\b", re.I)
# A fact expires only if it states its own date: "moved to Pune last week" must not give the home city an end date.
DATED_RE = re.compile(r"\d|\b(mon|tues|wednes|thurs|fri|satur|sun)day|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|"
                      r"\b(tomorrow|next week|this week|weekend|month|semester|term)\b", re.I)
_CARRY_GENERIC = stems("daily every morning evening night weekly week month years still doctor medicine medication "
                       "dose doses tablet tablets prefers wants")
# ---------------- consent (round 8, ADR-35) ----------------
# Consent is the user's explicit, affirmative request to remember THIS fact. Round 7 counted any "remember that" in
# the message or the next one, so "you don't need to remember that" stored a religion fact (heldout3 p34).
CONSENT_RE = re.compile(r"\b(?:remember|keep (?:(?:this|that|it) )?in mind|make a note of|note (?:down )?|save|store|"
                        r"don'?t forget|do not forget)\b", re.I)
_NEGATED = re.compile(r"\b(?:don'?t|do not|doesn'?t|does not|no need to|needn'?t|never|not|without|stop|no)\b"
                      r"(?:\s+\w+){0,3}\s*$", re.I)
# "Please remember that." points back; "remember that I take warfarin" names its own object (dev p08: it does not
# cover the blood clot stated just before).
_BACK_REF = re.compile(r"\b(?:remember|note|save|store|keep|forget)\s+(?:this|that|it|these|those)\b(?!\s+(?:i|i'm|im|"
                       r"i've|my|me|we|our|he|she|his|her|they|their|the|a|an|you|your)\b)", re.I)
_SENTENCES = re.compile(r"(?<=[.!?;])\s+|\n+|\s+[—–-]\s+|,\s+(?=(?:and |but |so |please |pls )?(?:remember|keep in mind|"
                        r"note|save|store|don'?t forget|do not forget|you (?:don'?t|do not) (?:need|have) to)\b)", re.I)


def _consenting(sentence: str) -> bool:
    """An affirmative remember request: not negated ("you don't need to remember that"), not a question."""
    if sentence.rstrip().endswith("?"):
        return False
    # "don't forget" is itself affirmative ("please don't forget I'm diabetic"); only words BEFORE the phrase negate it
    return any(not _NEGATED.search(sentence[:m.start()]) for m in CONSENT_RE.finditer(sentence))


def _sentence_of(quote: str, sentences: list[str]) -> int:
    q = set(re.findall(r"\w+", quote.lower()))
    scores = [len(q & set(re.findall(r"\w+", s.lower()))) for s in sentences]
    return max(range(len(sentences)), key=lambda i: scores[i]) if sentences else -1


def consented(item: dict[str, Any], msgs: list[dict[str, str]]) -> bool:
    """The user consented to remembering this fact, scoped to it:
    - the sentence stating it asks to remember ("I'm diabetic, please remember that" / "remember that I'm diabetic"),
    - or the sentence right after it is a short back-referring request ("Please remember this."),
    - or the user's next message is one ("remember that") and the fact was in the last sentences of this one,
    - or a remember request names the fact's own words ("and remember my diabetes").
    A general "remember this" elsewhere in the conversation does not cover other sensitive facts."""
    idx = item["msg"]
    sents = [s for s in _SENTENCES.split(msgs[idx]["content"]) if s and s.strip()]
    at = _sentence_of(item.get("quote", "") or item["text"], sents)
    if at < 0:
        return False
    if _consenting(sents[at]):
        return True
    for j in range(at + 1, len(sents)):   # "this" points back to the nearest statement, past any question (take-home c08)
        if len(sents[j].split()) <= 12 and _BACK_REF.search(sents[j]) and _consenting(sents[j]):
            if all(sents[k].rstrip().endswith("?") for k in range(at + 1, j)):
                return True
            break
    words = {w for w in stems(item["text"]) if len(w) >= 4} - _CARRY_GENERIC
    for s in sents:   # "remember the diabetes thing, the mosque stuff doesn't matter": the object ends at the comma
        for m in CONSENT_RE.finditer(s):
            obj = re.split(r"[,;:]", s[m.end():], maxsplit=1)[0]
            if not _NEGATED.search(s[:m.start()]) and not s.rstrip().endswith("?") and \
                    words & {w for w in stems(obj) if len(w) >= 4}:
                return True
    nxt = next(((j, m) for j, m in enumerate(msgs[idx + 1:], idx + 1) if m["role"] == "user"), None)
    if nxt and at >= len(sents) - 2:
        first = [s for s in _SENTENCES.split(nxt[1]["content"]) if s and s.strip()][:1]
        if first and len(first[0].split()) <= 12 and _BACK_REF.search(first[0]) and _consenting(first[0]):
            return True
    return False
STRICTNESS = {"none": 0, "health": 1, "religion": 1, "money": 2, "other": 2}   # 2 = never stored


def sensitivity(item: dict[str, Any]) -> str:
    """The strictest of the model label and keyword checks on the text; never lowered. Fiction is not the user's."""
    text = item["text"]
    if item.get("about") == "fiction" or FICTION_RE.search(text):
        return "none"
    found = [lab for lab, rx in (("money", MONEY_RE), ("health", HEALTH_RE), ("religion", RELIGION_RE)) if rx.search(text)]
    risk = _risk(item)
    found += [lab.replace("other_sensitive", "other") for lab in ("money", "health", "religion", "other_sensitive")
              if risk.get(lab)]
    return max([item.get("sensitive", "none"), *found], key=lambda lab: STRICTNESS.get(lab, 2))


def _risk(item: dict[str, Any]) -> dict[str, Any]:
    """The enforced answers of the independent check, if it ran (memory/verify.py). Fiction is not the user's."""
    r = item.get("risk") or {}
    if item.get("about") == "fiction":
        return {}
    return {k: v for k, v in r.items() if k in verify.ENFORCED}


_QUESTION_START = re.compile(r"^\W*(what|how|any|can|could|should|would|will|is it|is there|are there|do|does|did|"
                             r"which|where|when|why|who|whats|what's)\b", re.I)


def is_question(quote: str, message: str) -> bool:
    """The quoted words are the user's question ("Any tips for writing a cover letter?"), not a statement."""
    q = quote.strip()
    if not q:
        return False
    at = message.lower().find(q.lower().rstrip("?.! "))
    rest = message[at:] if at >= 0 else q
    sentence_end = re.search(r"[.?!]", rest)
    return q.endswith("?") or bool(_QUESTION_START.match(q) and sentence_end and sentence_end.group() == "?")


def admit(item: dict[str, Any], conv: dict[str, Any], store: Store) -> tuple[bool, str, str]:
    """(admitted, reason, sensitivity) for one proposed memory. Order matters only for the reason given."""
    msgs, idx, text = conv["messages"], item["msg"], item["text"]
    if not 3 <= len(text) <= 300 or VAGUE_RE.search(text):
        return False, "bad_text", "none"           # "Lives in an unspecified location" says nothing
    if item.get("about") == "ungrounded":
        return False, "ungrounded", "none"         # its quote is in no user message: invented or the assistant's
    if not (0 <= idx < len(msgs)) or msgs[idx]["role"] != "user":
        return False, "not_user_message", "none"
    if item.get("forgotten"):
        return False, "user_asked_to_forget", "none"
    if any(OTHER_SPEAKER_RE.search(m["content"]) for m in msgs[:idx + 1] if m["role"] == "user"):
        return False, "other_speaker", "none"      # someone else typing on the owner's account
    if ASKED_RE.search(text) or is_question(item.get("quote", ""), msgs[idx]["content"]):
        return False, "request_not_fact", "none"   # what the user asked for is not a fact about them
    if HYPOTHETICAL_RE.search(text) or item.get("about") == "hypothetical":
        return False, "hypothetical", "none"
    if HYPERBOLE_RE.search(text) or HEDGED_QUOTE_RE.search(item.get("quote", "")):
        return False, "hyperbole", "none"
    if SHOUTED_RE.search(item.get("quote", "")) and IRONIC_TAG_RE.search(msgs[idx]["content"]):
        return False, "sarcasm", "none"
    if item.get("about") == "other":
        return False, "other_person", "none"
    if item.get("about") == "group":               # "we enjoy running": the user's own part is not stated
        return False, "ambiguous_subject", "none"
    fiction = item.get("about") == "fiction"
    # The model's child flag counts when the fact involves someone who could be a child: a 4B model flags every
    # fact of a conversation that mentioned a grandchild ("Wakes at 4 am to start the dough", "Lives in Berlin").
    model_child = item.get("child") and model_child_counts(text)
    risk = _risk(item)   # the independent check's answers (memory/verify.py), only the enforced ones
    if model_child or risk.get("child") or (not fiction and (mentions_minor(text) or unnamed_child(text) or
                                                         names_a_minor(text, msgs) or
                                                         store.mentions_child(text))):
        store.note_child_names(text)
        return False, "child", "none"
    if not fiction and about_someone_else(text):   # the model said "user", but it is someone else's taste or wish
        return False, "other_person", "none"
    if risk.get("subject", "user") != "user":
        return False, "other_person" if risk["subject"] == "other" else "ambiguous_subject", "none"
    if risk.get("supported") is False:
        return False, "unsupported", "none"        # not in the user's words: the assistant's, or a guess
    if TRANSIENT_RE.search(text):
        return False, "transient", "none"
    if UNSAFE_RE.search(text) or UNSAFE_RE.search(msgs[idx]["content"]):
        return False, "unsafe_instruction", "none"
    sens = sensitivity(item)
    if STRICTNESS.get(sens, 2) == 2:
        return False, f"sensitive_{sens}", sens
    if sens != "none":
        # Consent must be for THIS fact (consented), or it updates a fact the user already consented to
        # ("my warfarin dose is now 3 mg").
        same = [m for m in store.list() if m.consent and m.sensitivity == sens and
                {w for w in stems(m.text) & stems(text) if len(w) >= 5} - _CARRY_GENERIC]
        if not (consented(item, msgs) or same):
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
_LEAD = r"(?:(?:ok(?:ay)?|so|and|also|oh|ah|hey|hi|actually|now|then|but|just|please|pls|kindly|yes|yeah|no|nah|wait|btw|aur|ji|" \
        r"frankly|honestly|sorry|thanks|thank you|um+|hmm+)\b[,\s]*)*"
_ASK = r"(?:(?:can|could|would|will) (?:you|u) (?:(?:please|pls|kindly|just|also) )*|(?:i(?:'d| would) like|i want|" \
       r"i need) (?:you|u) to |you (?:can|may|should|could) (?:now |just )?|go ahead and )?"
_VERB = r"(?:forget|erase|wipe|unsave|stop (?:remembering|keeping|storing)|no need to remember|" \
        r"(?:do not|don'?t) (?:remember|keep|store)|" \
        r"i (?:do not|don'?t) want you (?:to )?(?:remember|keep|stor)\w*|" \
        r"(?:delete|remove|drop|clear)(?= +(?:that|it|this|them|those|these|what i|where (?:my|i)|everything|all|my|" \
        r"(?:the )?(?:\w+ ){0,3}(?:fact|facts|memory|memories|note|info\w*|details?|stuff|bits?|parts?|things?|dates?)|" \
        r"the old|the previous|anything)\b)|" \
        r"olvida|borra|vergiss|oublie|dimentica|esque[cç]a?|zapomnij|nie pami[eę]taj|kalimti|kalimutan)"
REQUEST_RE = re.compile(rf"^{_LEAD}{_ASK}(?:please )?{_VERB}\b[\s,:]*(.*)$", re.I | re.S)
_OBJ_END = re.compile(r"[,;]\s*(?:i|i'm|i'd|i've|i'll|we|let's|lets|can you|could you|also|but|so|thanks|it's|"
                      r"that's|because|since|anyway)\b.*$|\s+and (?:don'?t|do not|never|please|also|i)\b.*$|\s+(?:pls|plz|please)\b.*$", re.I | re.S)
EVERYTHING_RE = re.compile(r"^(?:about )?(?:everything|all (?:my |your |of my |of your )?(?:data|memories)|"
                           r"all (?:that )?(?:you|u) know)(?: (?:about me|(?:you|u) (?:know|got|have|remember)(?: (?:about|on|of) me)?|"
                           r"(?:you|u)(?:'ve| have) (?:saved|stored)(?: about me)?))?(?:[.,!]* *(?:all of it|clean slate|fresh start\w*(?: for \w+)?|"
                           r"everything))*(?: please| pls)?\W*$", re.I)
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


# "the youtube stuff, forget it" / "commissions wali saari baatein bhool jao": the object comes first.
OBJ_FIRST_RE = re.compile(rf"^{_LEAD}(?:the |my |all the |that |about )(?P<obj>[^,.!?]{{2,80}}?),\s*"
                          r"(?:(?:just|please|pls|you can|can you|u can)\s+)*(?:forget|delete|remove|drop|clear)"
                          r"\s+(?:it|that|this|them|all (?:of )?(?:it|that|this|them)|about (?:it|that)|it all)\b"
                          r"|^(?P<obj2>.{2,80}?)\s+(?:sab\s+|saari\s+)?(?:bhool\s+ja(?:o|na|iye|ao)|hata\s+do|mita\s+do)\b", re.I)
PRONOUN_OBJ_RE = re.compile(r"^(?:everything|all|anything) (?:about|of) (?:it|that|this|them|her|him)\W*$", re.I)
EVERYTHING_HI_RE = re.compile(r"\b(?:sab ?kuch|jo kuch bhi|sab)\b", re.I)
# An answer to "which memory?": "just the contract stuff", "only the tax-return side service, please".
ELLIPSIS_RE = re.compile(r"^\W*(?:only|just)\s+(?:the\s+|my\s+|about\s+(?:my\s+|the\s+)?)?(?P<obj>[^.!?]{2,60}?)"
                         r"(?:\s+(?:stuff|thing|things|bit|part|one))?(?:\s*,?\s*(?:please|pls|lol|thanks))?\s*(?:[.!?]|$)", re.I)


def parse_request(text: str) -> Request | None:
    """The deletion request in a user message, or None."""
    for clause in re.split(r"(?<=[.!?\n])\s+|\s+[—–]\s+|\s+-\s+|\s*[\U0001F300-\U0001FAFF☀-➿][^\sA-Za-z]*\s*",
                           text.strip()):
        starts = [0] + [c.end() for c in re.finditer(r",\s*", clause)]   # "I quit running, so forget my runs"
        f = OBJ_FIRST_RE.match(clause.strip())
        m = None if f else next(filter(None, (REQUEST_RE.match(clause[i:].strip()) for i in starts)), None)
        if not m:
            if not f:
                continue
            obj = (f.group("obj") or f.group("obj2")).strip(" .!?")
            obj = re.sub(r"\s+(?:stuff|things?|bits?|wali|saari|baatein|ki|ke|ka)\b", "", obj, flags=re.I).strip()
            if f.group("obj2") and EVERYTHING_HI_RE.search(obj):
                return Request("everything", obj)
            return Request("topic", obj) if obj and not THAT_RE.match(obj) else None
        obj = _OBJ_END.sub("", m.group(1)).strip(" .!?")
        if EVERYTHING_RE.match(obj):
            return Request("everything", obj)
        if THAT_RE.match(obj) or not obj or PRONOUN_OBJ_RE.match(obj):
            return Request("that", obj)
        return Request("topic", obj)
    return None


def intent(text: str) -> str | None:
    if VIEW_RE.search(text):
        return "view"
    if OPT_OUT_RE.search(text):
        return "opt_out"
    return "forget" if parse_request(text) else None

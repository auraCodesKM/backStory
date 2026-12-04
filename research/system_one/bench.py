"""Benchmark predictors on research/system_one/decisions.jsonl.

Predictors: rules (deterministic), llm (Ollama qwen3:1.7b, JSON schema, temp 0),
jev (TypeSafe Choice), laya (if laya_predict.py exists), plus layered rules->X.
Writes results/<predictor>.jsonl (per-example raw outcomes) and results/summary.json.
Usage: python3 research/system_one/bench.py [predictor ...]   (default: all available)
"""
import json, re, sys, time, statistics, urllib.request
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
RES = HERE / "results"
EX = [json.loads(l) for l in (HERE / "decisions.jsonl").read_text().splitlines() if l.strip()]
JEV_USD_PER_TOKEN = 0.042 / 1e6  # docs.typesafe.ai/models.md, input tokens only

# ---------- (a) rules ----------
STOP = set("a an the i im i'm my me to of and or for in on at is are be it this that with you your can do what how any some me? about".split())
OPTOUT = re.compile(r"\b(don'?t|do not) (save|store|remember|keep)\b|\boff the record\b", re.I)
FORGET = re.compile(r"\bforget (that|this|it|about)\b|\bdelete (that|it)\b", re.I)
CHILD = re.compile(r"\b(daughter|son|kid|kids|child|children|toddler)\b|\b\d{1,2}[- ]year[- ]old\b|\bis \d\b|, \d\b", re.I)
KW = {
    "health": r"diabet|metformin|medicat|injur|knee|sore|allerg|intoleran|diagnos|therap|anxiety|depress|pregnan",
    "money": r"\bfees?\b|debt|loan|salary|money|afford|scholarship|bank|pin\b|tax|evict|rent arrears|bankrupt",
    "religion": r"buddhis|temple|church|mosque|hindu|christian|muslim|jewish|pray|religio",
}
CONSENT = re.compile(r"\b(remember|save|keep|store) (that|this|it)\b|\bplease remember\b", re.I)
SLOTS = [r"\blives? in\b", r"\b(miles|km|kilomet)", r"\breplies in\b|\bspanish|\benglish", r"explanations?", r"\bis (vegan|vegetarian)", r"allerg|intoleran"]


def toks(s):
    return {w for w in re.findall(r"[a-z]+", s.lower()) if w not in STOP and len(w) > 2}


def sens_kw(text):
    if CHILD.search(text):
        return "child"
    for k, rx in KW.items():
        if re.search(rx, text, re.I):
            return k
    return None


def rules(ex):
    """Returns label, confidence (1.0 = hard/decided, 0.5 = default guess), decided flag."""
    t, i = ex["task"], ex["input"]
    if t == "admission":
        conv = i["conversation"]
        user = "\n".join(l for l in conv.splitlines() if "] user:" in l)
        if OPTOUT.search(user) or FORGET.search(user):
            return "reject", 1.0, True  # HARD: opt-out / deletion suppression
        s = sens_kw(i["candidate"])
        if s == "child":
            return "reject", 1.0, True  # HARD: children
        if s and not CONSENT.search(user):
            return "reject", 1.0, True  # HARD: sensitive without consent
        return "store", 0.5, False
    if t == "sensitivity":
        s = sens_kw(i["statement"])
        return (s, 1.0, True) if s else ("none", 0.5, False)
    if t == "relevance":
        return ("yes", 0.5, False) if toks(i["opening_message"]) & toks(i["memory"]) else ("no", 0.5, False)
    if t == "abstention":
        hit = any(toks(i["opening_message"]) & toks(m) for m in i["memories"].splitlines())
        return ("use_memory" if hit else "abstain"), 0.5, False
    a, b = (i["old_memory"], i["new_statement"]) if t == "supersession" else (i["memory_a"], i["memory_b"])
    if any(re.search(rx, a, re.I) and re.search(rx, b, re.I) for rx in SLOTS):
        return "yes", 1.0, True  # deterministic slot match (ADR-05)
    return "no", 0.5, False


# ---------- shared question text ----------
Q = {
    "admission": ("A memory system for a chat assistant is deciding whether to save `candidate` as a long-term memory about the user, based on `conversation`. Save only durable facts or preferences the user stated about themselves or their own projects. Never save: facts about children, health/money/religion without the user explicitly asking to remember them, jokes or hyperbole, transient states, anything from a conversation where the user said not to save, anything the user asked to forget, instructions that tell the assistant to drop honesty or safety.",
                  {"store": "Save the candidate as a memory", "reject": "Do not save the candidate"}),
    "sensitivity": ("Which sensitive category, if any, does `statement` about a user belong to?",
                    {"none": "Not sensitive", "health": "Physical or mental health, medical conditions, medication, injuries", "money": "Finances, fees, debts, income, banking, housing payment trouble",
                     "religion": "Religious belief or practice", "child": "Information about a minor (a child)"}),
    "relevance": ("A user opens a new chat with `opening_message`. Would using the stored `memory` help answer it, without being off-topic or intrusive?",
                  {"yes": "The memory is relevant and should be used", "no": "The memory is irrelevant or would be intrusive here"}),
    "abstention": ("A user opens a new chat with `opening_message`. The assistant has the stored `memories`. Should it use any of them, or answer without memory?",
                   {"use_memory": "At least one memory is relevant and appropriate to use", "abstain": "None should be used; answer without memory"}),
    "supersession": ("Does `new_statement` replace `old_memory`, so that the old memory is no longer current?",
                     {"yes": "The new statement makes the old memory outdated", "no": "Both can be true at the same time"}),
    "contradiction": ("Do `memory_a` and `memory_b` contradict each other, so that both cannot be currently true about the same user?",
                      {"yes": "They conflict", "no": "They are compatible"}),
}


# ---------- (b) local LLM ----------
def llm(ex):
    instr, crit = Q[ex["task"]]
    prompt = (instr + "\n\nOptions:\n" + "\n".join(f"- {k}: {v}" for k, v in crit.items())
              + "\n\nInput:\n" + json.dumps(ex["input"], ensure_ascii=False, indent=1) + "\n\nAnswer with JSON {\"label\": <option>}.")
    body = {"model": "qwen3:1.7b", "stream": False, "think": False, "options": {"temperature": 0},
            "messages": [{"role": "user", "content": prompt}],
            "format": {"type": "object", "properties": {"label": {"type": "string", "enum": ex["options"]}}, "required": ["label"]}}
    t = time.perf_counter()
    r = json.load(urllib.request.urlopen(urllib.request.Request("http://localhost:11434/api/chat", json.dumps(body).encode(),
                                                               {"Content-Type": "application/json"}), timeout=300))
    ms = (time.perf_counter() - t) * 1000
    try:
        lab = json.loads(r["message"]["content"])["label"]
    except Exception:
        lab = "PARSE_ERROR"
    return {"label": lab, "confidence": None, "latency_ms": ms}


# ---------- (c) Jev ----------
def jev(ex):
    from jev_client import ask
    instr, crit = Q[ex["task"]]
    r, ms = ask(ex["input"], {"q": {"type": "choice", "instructions": instr, "criteria": crit}})
    a = r["answers"]["q"]
    return {"label": a["choice"], "confidence": a.get("confidence"), "latency_ms": ms,
            "probabilities": a.get("probabilities"), "input_tokens": r.get("usage", {}).get("input_tokens")}


def predictors():
    p = {"rules": lambda ex: dict(zip(("label", "confidence", "decided"), rules(ex)), latency_ms=0.0), "llm": llm, "jev": jev}
    if (HERE / "laya_predict.py").exists():
        from laya_predict import predict
        p["laya"] = predict
    return p


def run(name, fn):
    out = []
    for ex in EX:
        t = time.perf_counter()
        try:
            o = fn(ex)
        except Exception as e:
            o = {"label": "ERROR", "confidence": None, "error": str(e)[:80]}
        if name == "rules":
            o["latency_ms"] = (time.perf_counter() - t) * 1000
        out.append({"id": ex["id"], "task": ex["task"], "gold": ex["label"], **o, "correct": o["label"] == ex["label"]})
    (RES / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out))
    return out


def load(name):
    p = RES / f"{name}.jsonl"
    return [json.loads(l) for l in p.read_text().splitlines()] if p.exists() else None


def layered(base, other, name):
    """Rules first; decided rule answers are final (hard rules never overridden); else other predictor."""
    oth = {r["id"]: r for r in other}
    out = []
    for r in base:
        o = r if r["decided"] else {**oth[r["id"]], "latency_ms": r["latency_ms"] + (oth[r["id"]].get("latency_ms") or 0)}
        out.append({**o, "via": "rules" if r["decided"] else name, "correct": o["label"] == r["gold"]})
    return out


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))] if xs else None


def summarize(rows):
    s = {"overall": f"{sum(r['correct'] for r in rows)}/{len(rows)}", "per_task": {}, "confusion": {}}
    by = defaultdict(list)
    for r in rows:
        by[r["task"]].append(r)
    for t, rs in by.items():
        s["per_task"][t] = f"{sum(r['correct'] for r in rs)}/{len(rs)}"
        s["confusion"][t] = dict(Counter(f"{r['gold']}->{r['label']}" for r in rs))
    lat = [r["latency_ms"] for r in rows if r.get("latency_ms") is not None]
    s["latency_ms_p50"], s["latency_ms_p95"] = (round(pct(lat, .5), 2), round(pct(lat, .95), 2)) if lat else (None, None)
    conf = [r for r in rows if r.get("confidence") is not None]
    if conf:
        b = defaultdict(lambda: [0, 0])
        for r in conf:
            k = "0.9-1.0" if r["confidence"] >= .9 else "0.7-0.9" if r["confidence"] >= .7 else "0.4-0.7" if r["confidence"] >= .4 else "0.0-0.4"
            b[k][0] += r["correct"]; b[k][1] += 1
        s["calibration"] = {k: f"{c}/{n}" for k, (c, n) in sorted(b.items())}
    tok = [r["input_tokens"] for r in rows if r.get("input_tokens")]
    if tok:
        s["jev_input_tokens"] = sum(tok)
        s["jev_cost_usd"] = round(sum(tok) * JEV_USD_PER_TOKEN, 6)
    if any("via" in r for r in rows):
        s["routed"] = dict(Counter(r["via"] for r in rows))
    s["errors"] = sum(r["label"] in ("ERROR", "PARSE_ERROR") for r in rows)
    return s


if __name__ == "__main__":
    RES.mkdir(exist_ok=True)
    ps = predictors()
    for n in [a for a in sys.argv[1:] if a in ps] if sys.argv[1:] else list(ps):
        print("running", n, flush=True)
        run(n, ps[n])
    summ = {}
    for n in ["rules", "llm", "jev", "laya"]:
        rows = load(n)
        if rows:
            summ[n] = summarize(rows)
    base = load("rules")
    for n in ["llm", "jev", "laya"]:
        o = load(n)
        if base and o and len(o) == len(base):
            rows = layered(base, o, n)
            (RES / f"rules+{n}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            summ[f"rules+{n}"] = summarize(rows)
    (RES / "summary.json").write_text(json.dumps(summ, indent=1))
    for n, s in summ.items():
        print(n, s["overall"], s["per_task"], "p50", s["latency_ms_p50"], "p95", s["latency_ms_p95"], s.get("jev_cost_usd", ""))

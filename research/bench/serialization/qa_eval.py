"""DESIGNED downstream test: does the injected format change answer accuracy of a local model?

Usage: VENV/bin/python research/bench/serialization/qa_eval.py MODEL [N_RECORDS=20]
Needs a model already pulled in Ollama (http://localhost:11434). Does NOT pull models.
Questions are generated from the records, so expected answers are exact (no judge needed):
  - lookup:   "What is the <field> of memory <id>?"         -> exact field value
  - reverse:  "Which memory id says: <text>?"                -> id
  - count:    "How many memories have category <c>?"         -> integer
Each (format, question) is asked once with temperature 0. Output: qa_<model>.json.
"""
import json, pathlib, random, sys, urllib.request, collections
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from bench import records, FORMATS

HERE = pathlib.Path(__file__).parent


def ask(model, block, q):
    body = {"model": model, "stream": False, "options": {"temperature": 0, "num_predict": 32},
            "messages": [{"role": "system", "content": "Answer from the memory block only. Reply with the answer value only, no words.\n\nMEMORY BLOCK:\n" + block},
                         {"role": "user", "content": q}]}
    req = urllib.request.Request("http://localhost:11434/api/chat", json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=120).read())["message"]["content"].strip()


def questions(recs, k=12, seed=0):
    rnd = random.Random(seed)
    qs = []
    for r in rnd.sample(recs, k):
        f = rnd.choice(["category", "valid_from", "confidence"])
        qs.append((f"What is the {f} of memory {r['id']}?", str(r[f])))
        qs.append((f"Which memory id says: \"{r['text']}\"?", r["id"]))
    cats = collections.Counter(r["category"] for r in recs)
    for c in rnd.sample(sorted(cats), 3):
        qs.append((f"How many memories have category {c}?", str(cats[c])))
    return qs


if __name__ == "__main__":
    model, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 20
    recs = records()[:n]
    qs = questions(recs, k=min(12, n))
    out = {}
    for name, (dump, _) in FORMATS.items():
        block = dump(recs)
        rows = [(q, exp, ask(model, block, q)) for q, exp in qs]
        acc = sum(got.strip().strip('."\'` ').lower() == exp.lower() for _, exp, got in rows) / len(rows)  # exact match
        out[name] = {"accuracy": acc, "rows": rows}
        print(f"{name:13s} acc={acc:.2f} ({len(rows)} q)")
    (HERE / f"qa_{model.replace(':', '_').replace('/', '_')}.json").write_text(json.dumps(out, indent=1))

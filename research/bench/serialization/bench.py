"""Serialization A/B for injected memory blocks: token counts + serialize/parse time.

Run (needs the scratch venv: tiktoken tokenizers huggingface_hub toon-format; node + @toon-format/toon in TOON_JS):
  VENV/bin/python research/bench/serialization/bench.py
Writes results.json + results.md next to this file. Records come from eval/gold.json (identical across formats).
"""
import json, os, pathlib, re, statistics, subprocess, sys, timeit, random, hashlib, platform

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[2]
TOON_JS = os.environ.get("TOON_JS", "/private/tmp/claude-501/s/267163906715/scratchpad/toonjs")
SIZES = [5, 20, 100]

import tiktoken, toon_format
from tokenizers import Tokenizer
from huggingface_hub import hf_hub_download


def records():
    gold = json.loads((ROOT / "eval/gold.json").read_text())
    convs = [json.loads(l) for p in ("provided/take home/conversations.jsonl", "eval/synthetic.jsonl")
             for l in (ROOT / p).read_text().splitlines() if l.strip()]
    date = {c["conversation_id"]: c["started_at"][:10] for c in convs}
    out = []
    for it in gold["items"]:
        ev = it["events"] + (next(iter(it["policy"]["variants"].values())) if "policy" in it else [])
        vf = it["valid_from"] or date[ev[0][1]]
        conf = round(0.6 + (int(hashlib.md5(it["id"].encode()).hexdigest(), 16) % 36) / 100, 2)  # deterministic 0.60-0.95
        out.append({"id": it["id"], "text": it["text"], "category": it["category"], "valid_from": vf, "confidence": conf})
    while len(out) < max(SIZES):  # ponytail: pad 89 gold items to 100 by re-using texts with new ids
        r = dict(out[len(out) - 89]); r["id"] = f"x.m{len(out):03d}"; out.append(r)
    return out


BULLET = re.compile(r"^- \[(?P<id>[^\]]+)\] (?P<text>.*) \(category: (?P<category>[^;]+); since: (?P<valid_from>[^;]+); confidence: (?P<confidence>[0-9.]+)\)$")

def bullets_dump(recs):
    return "\n".join(f"- [{r['id']}] {r['text']} (category: {r['category']}; since: {r['valid_from']}; confidence: {r['confidence']})" for r in recs)

def bullets_load(s):
    out = []
    for line in s.splitlines():
        d = BULLET.match(line).groupdict(); d["confidence"] = float(d["confidence"]); out.append(d)
    return out


FORMATS = {  # name -> (dump(list)->str, load(str)->list)
    "json_pretty": (lambda r: json.dumps({"memories": r}, indent=2, ensure_ascii=False), lambda s: json.loads(s)["memories"]),
    "json_compact": (lambda r: json.dumps({"memories": r}, separators=(",", ":"), ensure_ascii=False), lambda s: json.loads(s)["memories"]),
    "toon": (lambda r: toon_format.encode({"memories": r}), lambda s: toon_format.decode(s)["memories"]),
    "bullets": (bullets_dump, bullets_load),
}


def tokenizers():
    t = {"o200k_base": tiktoken.get_encoding("o200k_base"), "cl100k_base": tiktoken.get_encoding("cl100k_base")}
    hf = {"qwen3 (Qwen/Qwen3-0.6B)": "Qwen/Qwen3-0.6B",
          "gemma3 (unsloth/gemma-3-1b-it mirror)": "unsloth/gemma-3-1b-it"}  # google/gemma-3-* is gated (403)
    out = {k: (lambda s, e=v: len(e.encode(s))) for k, v in t.items()}
    for k, rid in hf.items():
        tok = Tokenizer.from_file(hf_hub_download(rid, "tokenizer.json"))
        out[k] = lambda s, tok=tok: len(tok.encode(s, add_special_tokens=False).ids)
    return out


def node_toon(recs):
    js = f"""
const {{encode, decode}} = require('@toon-format/toon');
const data = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const s = encode(data); const N = 300;
let t = process.hrtime.bigint(); for (let i = 0; i < N; i++) encode(data); const enc = Number(process.hrtime.bigint() - t) / N / 1e3;
t = process.hrtime.bigint(); for (let i = 0; i < N; i++) decode(s); const dec = Number(process.hrtime.bigint() - t) / N / 1e3;
t = process.hrtime.bigint(); for (let i = 0; i < N; i++) JSON.stringify(data); const jenc = Number(process.hrtime.bigint() - t) / N / 1e3;
const js = JSON.stringify(data);
t = process.hrtime.bigint(); for (let i = 0; i < N; i++) JSON.parse(js); const jdec = Number(process.hrtime.bigint() - t) / N / 1e3;
console.log(JSON.stringify({{text: s, roundtrip: JSON.stringify(decode(s)) === JSON.stringify(data), enc_us: enc, dec_us: dec, json_enc_us: jenc, json_dec_us: jdec}}));
"""
    r = subprocess.run(["node", "-e", js], input=json.dumps({"memories": recs}), capture_output=True, text=True, cwd=TOON_JS, check=True)
    return json.loads(r.stdout)


def us(fn, n=300):
    return statistics.median(timeit.repeat(fn, number=n, repeat=5)) / n * 1e6


def main():
    recs_all = records()
    toks = tokenizers()
    res = {"env": {"python": platform.python_version(), "machine": platform.machine(), "toon_format_py": "1.2.0",
                   "toon_js": json.loads(pathlib.Path(TOON_JS, "node_modules/@toon-format/toon/package.json").read_text())["version"],
                   "node": subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()}, "rows": [], "samples": {}}
    for n in SIZES:
        recs = recs_all[:n]
        nt = node_toon(recs)
        for name, (dump, load) in FORMATS.items():
            s = dump(recs)
            assert load(s) == recs, f"round-trip failed: {name} n={n}"
            if name == "toon":
                assert s == nt["text"], "python toon-format output != @toon-format/toon output"
            row = {"n": n, "format": name, "chars": len(s), **{k: f(s) for k, f in toks.items()},
                   "py_dump_us": us(lambda: dump(recs)), "py_load_us": us(lambda: load(s))}
            if name == "toon":
                row |= {"js_dump_us": nt["enc_us"], "js_load_us": nt["dec_us"]}
            if name == "json_compact":
                row |= {"js_dump_us": nt["json_enc_us"], "js_load_us": nt["json_dec_us"]}
            res["rows"].append(row)
            if n == 5:
                res["samples"][name] = s
    # Ablation (NOT identical information): only {id, text}, the fields the answering model needs.
    res["ablation_id_text_only"] = []
    for n in SIZES:
        mini = [{"id": r["id"], "text": r["text"]} for r in recs_all[:n]]
        for name, s in {"json_compact": FORMATS["json_compact"][0](mini), "toon": toon_format.encode({"memories": mini}),
                        "bullets": "\n".join(f"- [{r['id']}] {r['text']}" for r in mini),
                        "bullets_no_id": "\n".join(f"- {r['text']}" for r in mini)}.items():
            res["ablation_id_text_only"].append({"n": n, "format": name, **{k: f(s) for k, f in toks.items()}})
    (HERE / "results.json").write_text(json.dumps(res, indent=1, ensure_ascii=False))
    tk = list(toks)
    ab = ["", "Ablation, fields {id, text} only (not identical information to the main table):", "",
          "| n | format | " + " | ".join(tk) + " |", "|" + "---|" * (2 + len(tk))]
    ab += [f"| {r['n']} | {r['format']} | " + " | ".join(str(r[k]) for k in tk) + " |" for r in res["ablation_id_text_only"]]
    lines = ["| n | format | chars | " + " | ".join(tk) + " | vs json_compact (o200k) | py dump us | py load us | js dump us | js load us |",
             "|" + "---|" * (9 + len(tk) - 1)]
    for r in res["rows"]:
        base = next(x for x in res["rows"] if x["n"] == r["n"] and x["format"] == "json_compact")["o200k_base"]
        f = lambda k: f"{r[k]:.1f}" if k in r else "-"
        lines.append(f"| {r['n']} | {r['format']} | {r['chars']} | " + " | ".join(str(r[k]) for k in tk)
                     + f" | {100 * (r['o200k_base'] / base - 1):+.1f}% | {f('py_dump_us')} | {f('py_load_us')} | {f('js_dump_us')} | {f('js_load_us')} |")
    lines += ab
    (HERE / "results.md").write_text("\n".join(lines) + "\n\nenv: " + json.dumps(res["env"]) + "\n")
    print("\n".join(lines)); print(res["env"])


if __name__ == "__main__":
    main()
